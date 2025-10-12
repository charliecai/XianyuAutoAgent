# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**Xianyu AutoAgent** is an AI-powered 7×24 customer service bot for Xianyu (闲鱼/Goofish) e-commerce platform. It uses a multi-agent architecture with LLM-based intent routing to handle price negotiations, technical inquiries, and general customer service automatically.

### Tech Stack
- Python 3.8+ with asyncio for WebSocket connections
- OpenAI-compatible LLM API (default: Qianwen/通义千问)
- SQLite for conversation history and item caching
- WebSocket client for real-time Xianyu message streaming

## Setup & Commands

### Installation
```bash
# Install dependencies
pip install -r requirements.txt

# Configure environment (copy and edit .env.example)
cp .env.example .env
# Required: API_KEY, COOKIES_STR, MODEL_BASE_URL, MODEL_NAME
# Optional: TOGGLE_KEYWORDS (default: "。")
```

### Running the Bot
```bash
# Start the bot (WebSocket listener + auto-reply loop)
python main.py

# Docker deployment
docker-compose up -d
```

### Cookie Management
- `COOKIES_STR`: Obtain from Xianyu web console (F12 → Network → Fetch/XHR → Copy cookies)
- The system automatically refreshes cookies and updates `.env` when needed
- If cookies expire completely, the bot will exit and require manual cookie update

## Architecture

### Core Components

1. **XianyuLive** (`main.py:18-612`) - Main orchestrator
   - Manages WebSocket connection to `wss://wss-goofish.dingtalk.com/`
   - Handles heartbeat (default: 15s interval, 5s timeout)
   - Auto-refreshes access tokens (default: 1h interval)
   - Implements manual mode toggle for human takeover

2. **XianyuReplyBot** (`XianyuAgent.py:8-137`) - Agent orchestrator
   - Loads prompt templates from `prompts/*.txt`
   - Routes messages to specialized agents via `IntentRouter`
   - Manages agent lifecycle and safety filtering

3. **ChatContextManager** (`context_manager.py:8-309`) - Persistence layer
   - SQLite tables: `messages`, `chat_bargain_counts`, `items`
   - Session-based conversation history (max 100 messages per chat)
   - Bargain count tracking per conversation

4. **XianyuApis** (`XianyuApis.py:11-267`) - API client
   - Handles token signature generation with MD5
   - Auto-retries with exponential backoff
   - Cookie deduplication and persistence

### Multi-Agent System

**Intent Routing Hierarchy** (`XianyuAgent.py:139-189`):
1. **Tech keywords** (highest priority): `['参数', '规格', '型号', '连接', '对比']` + regex patterns
2. **Price keywords**: `['便宜', '价', '砍价', '少点']` + price patterns
3. **LLM classification** (fallback): Uses `ClassifyAgent` for ambiguous intents

**Agent Types**:
- `ClassifyAgent`: Intent classification (internal only, not user-facing)
- `PriceAgent`: Dynamic temperature based on bargaining rounds (0.1 + count × 0.15, max 0.9)
- `TechAgent`: Enables LLM search capability via `extra_body={'enable_search': True}`
- `DefaultAgent`: General inquiries with higher temperature (0.7)

### Message Processing Flow

```
WebSocket Message → Decrypt → Intent Router → Agent Selection → LLM Call → Safety Filter → Send Reply
                                    ↓                                         ↓
                            Context Manager ←──────────────────────────────────
                            (Save history & bargain count)
```

## Development Guidelines

### Adding New Agents

1. Create prompt file in `prompts/your_agent_prompt.txt`
2. Add agent class inheriting from `BaseAgent` in `XianyuAgent.py`
3. Register in `_init_agents()` dictionary
4. Add routing logic in `IntentRouter.detect()` if needed

Example:
```python
class CustomAgent(BaseAgent):
    def generate(self, user_msg: str, item_desc: str, context: str, bargain_count: int=0) -> str:
        messages = self._build_messages(user_msg, item_desc, context)
        # Custom logic here
        return self.safety_filter(response.choices[0].message.content)
```

### Prompt Engineering

Prompts are loaded from `prompts/*.txt` at bot initialization. File structure:
- `classify_prompt.txt`: Intent classification instructions
- `price_prompt.txt`: Bargaining strategy and price negotiation guidelines
- `tech_prompt.txt`: Technical parameter explanation style
- `default_prompt.txt`: General customer service persona

To reload prompts without restarting: Call `bot.reload_prompts()` (requires code modification to expose this method).

### Context Management Best Practices

**Conversation Context Structure**:
```python
[
    {"role": "user", "content": "用户消息"},
    {"role": "assistant", "content": "机器人回复"},
    {"role": "system", "content": "议价次数: 3"}  # Auto-injected
]
```

**Key Methods**:
- `add_message_by_chat(chat_id, user_id, item_id, role, content)` - Log messages
- `get_context_by_chat(chat_id)` - Retrieve full conversation (max 100 messages)
- `increment_bargain_count_by_chat(chat_id)` - Track price negotiation attempts
- `save_item_info(item_id, item_data)` / `get_item_info(item_id)` - Cache product details

### Bargaining Logic

The system tracks bargaining attempts per conversation (`chat_id`):
1. When `IntentRouter` detects price intent, bot stores `last_intent = "price"`
2. Main loop checks `bot.last_intent == "price"` → calls `increment_bargain_count_by_chat()`
3. `PriceAgent` receives bargain count → adjusts temperature dynamically
4. Higher temperature = more creative/flexible price responses

### Manual Mode Toggle

Users/sellers can toggle between AI and manual mode by sending `TOGGLE_KEYWORDS` (default: "。"):
- **Manual Mode**: Bot stops auto-replying but logs all messages
- **Auto Mode**: Bot resumes automatic responses
- Timeout: Conversations auto-exit manual mode after 1 hour (configurable via `MANUAL_MODE_TIMEOUT`)

Check manual mode status: `main.py:248-261`

## Key Configuration

### Environment Variables
- `API_KEY`: LLM API key
- `COOKIES_STR`: Xianyu session cookies
- `MODEL_BASE_URL`: LLM endpoint (default: Qianwen)
- `MODEL_NAME`: Model identifier (default: `qwen-max`)
- `LOG_LEVEL`: Logging verbosity (default: `DEBUG`)
- `HEARTBEAT_INTERVAL`: WebSocket ping interval in seconds (default: `15`)
- `TOKEN_REFRESH_INTERVAL`: Token TTL in seconds (default: `3600`)
- `MESSAGE_EXPIRE_TIME`: Ignore messages older than N milliseconds (default: `300000` = 5min)
- `MANUAL_MODE_TIMEOUT`: Auto-exit manual mode after N seconds (default: `3600`)
- `TOGGLE_KEYWORDS`: Command to switch modes (default: `"。"`)

### Utility Functions (`utils/xianyu_utils.py`)
- `generate_sign(t, token, data)`: MD5 signature for API requests
- `decrypt(data)`: MessagePack decoder for encrypted WebSocket messages
- `generate_device_id(user_id)`: UUID-style device fingerprint
- `trans_cookies(cookies_str)`: Parse cookie string to dict

## Important Notes

### Message Handling Rules
1. **Expiration Filter**: Messages older than 5 minutes are ignored (`main.py:371`)
2. **Seller Messages**: Messages from seller (self) only trigger manual mode toggle or context logging
3. **System Messages**: Order status updates (payment pending, shipping) are logged but not replied to
4. **Typing Status**: User typing indicators are filtered out

### WebSocket Connection Management
- **Heartbeat**: Sends ping every 15s, expects response within 5s
- **Token Refresh**: Proactively refreshes token before 1h expiration
- **Auto-Reconnect**: 5s delay on disconnection, immediate on token refresh
- **Connection Restart Flag**: Set when token is refreshed to gracefully close and reopen connection

### Security & Safety
- **Safety Filter** (`XianyuAgent.py:60-63`): Blocks messages containing `['微信', 'QQ', '支付宝', '银行卡', '线下']`
- **Cookie Deduplication**: Automatically removes duplicate cookies to prevent API errors
- **Token Validation**: Checks for `SUCCESS::调用成功` in API responses

### Database Schema
- **messages**: `(id, user_id, item_id, role, content, timestamp, chat_id)`
- **chat_bargain_counts**: `(chat_id PRIMARY KEY, count, last_updated)`
- **items**: `(item_id PRIMARY KEY, data JSON, price, description, last_updated)`

## Testing Considerations

- **Mock WebSocket**: Use `websockets.connect()` with local server for integration tests
- **Agent Testing**: Test agents independently by calling `agent.generate()` with mock context
- **Intent Routing**: Add test cases for edge cases in keyword/regex matching
- **Context Persistence**: Verify SQLite operations with temporary databases
- **Cookie Expiration**: Simulate token refresh scenarios by manipulating timestamps
