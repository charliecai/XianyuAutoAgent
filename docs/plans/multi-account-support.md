# 多账号支持设计文档

> 日期: 2026-03-03
> 状态: 已确认，待实施

## 1. 需求概述

支持多个独立闲鱼账号同时运行客服机器人，每个账号有独立的 Cookie 和身份，互不影响。

### 核心需求

- 多个独立闲鱼账号并发运行
- YAML 集中配置 + `.env` 环境变量引用（敏感信息不进 YAML）
- 提示词默认共用，支持账号级可选覆盖
- 每个账号独立数据库，完全隔离
- 独立容错 + 日志告警，一个账号异常不影响其他
- 健康检查 HTTP 接口（标准库实现，零外部依赖）
- 全局共享一个 OpenAI Client

### 不做的事（YAGNI）

- 不做运行时动态加载账号
- 不做 Web UI Dashboard
- 不做跨账号数据共享
- 不做向后兼容 `.env` 单账号模式

## 2. 架构方案

**方案 A：多实例并发**（已选定）

为每个账号创建完整独立的 `XianyuLive` + `XianyuReplyBot` + `ChatContextManager` 实例，用 `asyncio.gather()` 并发运行，共享一个全局 OpenAI Client。

```
┌──────────────────────────────────────────────────────┐
│                  main.py (入口)                       │
│  1. load_dotenv()                                    │
│  2. 加载 accounts.yaml → 解析 ${ENV_VAR}             │
│  3. 创建全局 OpenAI Client                            │
│  4. 为每个 enabled 账号创建独立实例                     │
│  5. asyncio.gather(health_server, *account_tasks)    │
└──────────────┬────────────────────┬──────────────────┘
               │                    │
    ┌──────────▼──────┐  ┌─────────▼───────────┐
    │  Health Server  │  │  Account Tasks       │
    │  :8080          │  │                      │
    │  GET /health    │  │  ┌────────────────┐  │
    │  GET /status    │  │  │ run_account     │  │
    └─────────────────┘  │  │  (shop1)        │  │
                         │  │  ├ XianyuLive    │  │
                         │  │  ├ XianyuApis    │  │
                         │  │  ├ ReplyBot ─────┼──┼─→ 共享 OpenAI Client
                         │  │  └ CtxManager    │  │
                         │  └────────────────┘  │
                         │  ┌────────────────┐  │
                         │  │ run_account     │  │
                         │  │  (shop2)        │  │
                         │  └────────────────┘  │
                         └──────────────────────┘
```

## 3. 配置设计

### 3.1 accounts.yaml

```yaml
# 全局默认配置（所有账号共享，可被账号级覆盖）
defaults:
  model_base_url: "${MODEL_BASE_URL}"
  model_name: "deepseek-ai/DeepSeek-V3.1-Terminus"
  api_key: "${API_KEY}"
  heartbeat_interval: 15
  token_refresh_interval: 3600
  message_expire_time: 1800
  manual_mode_timeout: 3600
  toggle_keywords: "。"
  simulate_human_typing: true

# 健康检查
health_check:
  enabled: true
  port: 8080

# 账号列表
accounts:
  - id: "shop1"                      # 唯一标识，用于日志和数据目录
    name: "电子产品店"                 # 显示名称
    cookies_str: "${SHOP1_COOKIES}"   # 引用 .env 环境变量
    enabled: true
    # 可选覆盖：
    # prompts_dir: "prompts/shop1"

  - id: "shop2"
    name: "服装店"
    cookies_str: "${SHOP2_COOKIES}"
    enabled: true
    prompts_dir: "prompts/shop2"      # 该店使用独立提示词
```

### 3.2 .env 文件

```bash
# LLM 配置
API_KEY=sk-xxx
MODEL_BASE_URL=https://api.siliconflow.cn/v1

# 各账号 Cookie（敏感信息留在 .env）
SHOP1_COOKIES=_m_h5_tk_enc=xxx; unb=111; ...
SHOP2_COOKIES=_m_h5_tk_enc=yyy; unb=222; ...
```

### 3.3 环境变量解析

YAML 中使用 `${VAR_NAME}` 语法引用环境变量：

```python
import re, os

def resolve_env_vars(value):
    """将 ${VAR_NAME} 替换为环境变量值，未定义则报错"""
    if not isinstance(value, str):
        return value
    def replacer(match):
        var_name = match.group(1)
        env_val = os.getenv(var_name)
        if env_val is None:
            raise ValueError(f"环境变量 {var_name} 未定义")
        return env_val
    return re.sub(r'\$\{(\w+)\}', replacer, value)
```

加载顺序：`load_dotenv()` → 读取 YAML → 解析 `${...}` 引用

## 4. 文件目录结构

### 4.1 代码结构变化

```
XianyuAutoAgent/
├── accounts.yaml.example          # 新增：配置模板
├── accounts.yaml                  # 新增：实际配置（.gitignore）
├── account_config.py              # 新增：YAML 加载、环境变量解析、配置合并
├���─ health_server.py               # 新增：标准库 HTTP 健康检查
├── main.py                        # 修改：多账号启动逻辑
├── XianyuAgent.py                 # 修改：接受 client、account_id、prompts_dir 注入
├── XianyuApis.py                  # 修改：接受 cookies 参数
├── context_manager.py             # 修改：接受 db_path 参数
├── .env.example                   # 修改：增加多账号环境变量示例
├── data/
│   ├── shop1/
│   │   └── chat_history.db        # 账号1独立数据库
│   └── shop2/
│       └── chat_history.db        # 账号2独立数据库
├── prompts/                       # 默认提示词（共用）
│   ├── classify_prompt.txt
│   ├── price_prompt.txt
│   ├── tech_prompt.txt
│   └── default_prompt.txt
└── prompts/shop2/                 # 可选：shop2 专属提示词覆盖
    └── price_prompt.txt           # 只覆盖价格，其余回退默认
```

### 4.2 新增/修改文件清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `account_config.py` | **新增** | YAML 加载、`${ENV}` 解析、defaults 合并、配置校验 |
| `health_server.py` | **新增** | 标准库 asyncio HTTP server，`/health` + `/status` |
| `accounts.yaml.example` | **新增** | 配置模板，提交到 Git |
| `main.py` | **修改** | 多账号启动、独立容错循环、全局 Client |
| `XianyuAgent.py` | **修改** | `__init__` 接受 `client`、`account_id`、`prompts_dir` |
| `XianyuApis.py` | **修改** | `__init__` 接受 `cookies` 参数 |
| `context_manager.py` | **修改** | `__init__` 接受 `db_path` 参数 |
| `.env.example` | **修改** | 增加多账号环境变量示例 |

## 5. 核心改动设计

### 5.1 main.py — 启动入口

```python
# 多账号启动逻辑
config = load_accounts_config("accounts.yaml")

# 全局共享 OpenAI Client
client = OpenAI(
    api_key=config.defaults.api_key,
    base_url=config.defaults.model_base_url,
)

# 为每个账号创建任务
tasks = []
for account in config.accounts:
    if not account.enabled:
        continue
    bot = XianyuReplyBot(
        account_id=account.id,
        client=client,
        prompts_dir=account.prompts_dir,
    )
    live = XianyuLive(account, bot)
    tasks.append(run_account(account.id, live))

# 并发运行所有账号 + 健康检查
asyncio.run(asyncio.gather(
    start_health_server(config, account_status_registry),
    *tasks,
))
```

### 5.2 XianyuLive — 参数化

```python
class XianyuLive:
    def __init__(self, account_config, bot):
        self.account_id = account_config.id
        self.account_name = account_config.name
        self.cookies_str = account_config.cookies_str
        self.cookies = trans_cookies(self.cookies_str)
        self.myid = self.cookies['unb']

        # 独立实例
        self.xianyu = XianyuApis(self.cookies)
        self.context_manager = ChatContextManager(
            db_path=f"data/{self.account_id}/chat_history.db"
        )
        self.bot = bot

        # 从 account_config 读取配置（已合并 defaults）
        self.heartbeat_interval = account_config.heartbeat_interval
        self.token_refresh_interval = account_config.token_refresh_interval
        # ...
```

### 5.3 XianyuReplyBot — Client 注入

```python
class XianyuReplyBot:
    def __init__(self, account_id="default", client=None, prompts_dir=None):
        self.account_id = account_id
        self.client = client  # 外部注入，全局共享

        # 提示词加载优先级：
        # 1. {prompts_dir}/{name}.txt（账号专属，若 prompts_dir 不为 None）
        # 2. prompts/{name}.txt（默认共用）
        self._init_system_prompts(prompts_dir)
        self._init_agents()
        self.router = IntentRouter(self.agents['classify'])
```

### 5.4 ChatContextManager — 参数化 db_path

```python
class ChatContextManager:
    def __init__(self, db_path="data/chat_history.db"):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.db_path = db_path
        # 其余初始化不变
```

### 5.5 XianyuApis — 参数化 cookies

```python
class XianyuApis:
    def __init__(self, cookies=None):
        self.session = requests.Session()
        if cookies:
            self.session.cookies.update(cookies)
```

### 5.6 日志增强

所有日志加 `[account_id]` 前缀：

```python
logger.info(f"[{self.account_id}] ✅ WebSocket连接成功")
logger.error(f"[{self.account_id}] 🔴 Cookie过期，尝试重新登录...")
logger.info(f"[{self.account_id}] 📦 收到用户消息: chat_id={chat_id}")
```

## 6. 容错与告警

### 6.1 独立运行循环

```python
async def run_account(account_id, live):
    """单个账号独立运行，异常不传播到其他账号"""
    retry_count = 0
    while True:
        try:
            await live.main()
            retry_count = 0
        except Exception as e:
            retry_count += 1
            delay = min(5 * retry_count, 60)  # 5s → 10s → ... → 60s
            logger.error(
                f"[{account_id}] 连接异常: {e}，"
                f"{delay}秒后重连 (第{retry_count}次)"
            )
            await asyncio.sleep(delay)
```

### 6.2 异常场景处理

| 场景 | 处理方式 |
|------|---------|
| Cookie 过期 | 日志告警，持续重试 |
| WebSocket 断开 | 自动重连，递增间隔（5s → 60s） |
| Token 获取失败 | 该账号暂停重试，其他账号不受影响 |
| LLM API 报错 | 按现有逻辑重试，不影响其他账号 |
| YAML 配置错误 | 启动时校验报错，不启动任何账号 |
| 环境变量缺失 | 启动时报错，明确提示哪个变量缺失 |

### 6.3 Cookie 更新机制

- 每个账号 Cookie 刷新后，更新对应的环境变量（如 `SHOP1_COOKIES`）并写回 `.env`
- `accounts.yaml` 本身不需要修改（引用的是环境变量）

## 7. 健康检查 HTTP 接口

使用标准库 `asyncio` 实现，零外部依赖。

### 7.1 接口定义

**`GET /health`** — 存活探针

```json
// 至少一个账号在线 → 200
// 全部离线 → 503
{"status": "healthy"}
```

**`GET /status`** — 各账号详细状态

```json
{
  "accounts": {
    "shop1": {
      "status": "online",
      "name": "电子产品店",
      "last_heartbeat": "2026-03-03T14:30:00",
      "retry_count": 0,
      "connected_since": "2026-03-03T10:00:00"
    },
    "shop2": {
      "status": "reconnecting",
      "name": "服装店",
      "last_heartbeat": "2026-03-03T14:25:00",
      "retry_count": 3,
      "error": "Cookie expired"
    }
  },
  "uptime": "4h30m"
}
```

### 7.2 配置

```yaml
health_check:
  enabled: true
  port: 8080
```

## 8. 提示词加载策略

加载优先级（从高到低）：

1. `{prompts_dir}/{name}.txt` — 账号专属目录（仅当 `prompts_dir` 配置时）
2. `prompts/hongmacode/{name}.txt` — 现有优先路径
3. `prompts/{name}.txt` — 默认共用

示例：shop2 配置了 `prompts_dir: "prompts/shop2"`
- `price_prompt.txt` 存在于 `prompts/shop2/` → 使用专属版本
- `tech_prompt.txt` 不存在于 `prompts/shop2/` → 回退到 `prompts/` 默认版本

## 9. 关键设计决策汇总

| 项目 | 决策 | 理由 |
|------|------|------|
| 架构方案 | 多实例并发（方案A） | 改动最小，asyncio 天然适合 |
| 配置方式 | `accounts.yaml` + `.env` 环境变量引用 | 结构化 + 敏感信息隔离 |
| OpenAI Client | 全局共享一个 | 节省资源 |
| Bot 实例 | 每个账号各一个 | `last_intent` 等状态需隔离 |
| 数据库 | `data/{account_id}/chat_history.db` | 完全隔离 |
| 提示词 | 默认共用 + 可选账号级覆盖 | 灵活且不冗余 |
| 容错 | 独立重连 + 递增间隔 + 日志告警 | 一个挂了不影响其他 |
| 健康检查 | 标准库 asyncio HTTP server | 零依赖 |
| 日志 | `[account_id]` 前缀 | 便于多账号日志区分 |
| 向后兼容 | 不需要 | 统一走 `accounts.yaml` |
