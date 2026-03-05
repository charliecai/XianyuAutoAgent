import base64
import json
import asyncio
import time
import os
import websockets
from loguru import logger
from dotenv import load_dotenv, set_key
from XianyuApis import XianyuApis
import sys
import random


from utils.xianyu_utils import generate_mid, generate_uuid, trans_cookies, generate_device_id, decrypt
from XianyuAgent import XianyuReplyBot
from context_manager import ChatContextManager
from openai import OpenAI


class XianyuLive:
    def __init__(self, account_config, bot, status_registry=None):
        """初始化 XianyuLive 实例。

        Args:
            account_config: AccountConfig 数据类实例，包含账号的所有配置。
            bot: XianyuReplyBot 实例，用于生成自动回复。
            status_registry: 可选的 AccountStatusRegistry 实例，用于上报连接状态。
        """
        # 账号基本信息
        self.account_id = account_config.id
        self.account_name = account_config.name
        self.bot = bot
        self.status_registry = status_registry

        # Cookies 和 API 客户端
        self.cookies_str = account_config.cookies_str
        self.xianyu = XianyuApis(
            cookies=None,
            account_id=self.account_id,
            cookie_env_key=account_config.cookie_env_key,
        )
        self.base_url = 'wss://wss-goofish.dingtalk.com/'
        self.cookies = trans_cookies(self.cookies_str)
        self.xianyu.session.cookies.update(self.cookies)
        self.myid = self.cookies['unb']
        self.device_id = generate_device_id(self.myid)

        # 数据库（按账号隔离）
        self.context_manager = ChatContextManager(
            max_history=account_config.max_history,
            db_path=f"data/{self.account_id}/chat_history.db",
        )

        # 心跳相关配置
        self.heartbeat_interval = account_config.heartbeat_interval
        self.heartbeat_timeout = account_config.heartbeat_timeout
        self.last_heartbeat_time = 0
        self.last_heartbeat_response = 0
        self.heartbeat_task = None
        self.ws = None

        # Token刷新相关配置
        self.token_refresh_interval = account_config.token_refresh_interval
        self.token_retry_interval = account_config.token_retry_interval
        self.last_token_refresh_time = 0
        self.current_token = None
        self.token_refresh_task = None
        self.connection_restart_flag = False  # 连接重启标志

        # 人工接管相关配置
        self.manual_mode_conversations = set()
        self.manual_mode_timeout = account_config.manual_mode_timeout
        self.manual_mode_timestamps = {}

        # 消息过期时间配置（转换为毫秒用于内部计算）
        self.message_expire_time = account_config.message_expire_time * 1000

        # 人工接管关键词
        self.toggle_keywords = account_config.toggle_keywords

        # 模拟人工输入配置
        self.simulate_human_typing = account_config.simulate_human_typing

        # 商品信息刷新相关配置
        self.refresh_interval = account_config.refresh_interval
        self.last_refresh_time = 0
        self.item_refresh_task = None

        # 消息合并相关配置
        self.message_merge_delay = account_config.message_merge_delay
        self.chat_locks = {}  # 每个chat_id的处理锁 {chat_id: asyncio.Lock}
        self.pending_messages = {}  # 每个chat_id的待处理消息队列
        self.typing_status = {}  # 每个chat_id的用户输入状态 {chat_id: bool}

        # 视觉模型配置
        self.vision_model_enabled = account_config.vision_model_enabled
        self.vision_model_name = account_config.vision_model_name
        self.vision_model_base_url = account_config.vision_model_base_url
        self.vision_api_key = account_config.vision_api_key or account_config.api_key
        self.vision_max_tokens = account_config.vision_max_tokens
        self.vision_temperature = account_config.vision_temperature

    async def refresh_token(self):
        """刷新token"""
        try:
            logger.info(f"[{self.account_id}] 开始刷新token...")

            # 获取新token（如果Cookie失效，get_token会直接退出程序）
            token_result = self.xianyu.get_token(self.device_id)
            if 'data' in token_result and 'accessToken' in token_result['data']:
                new_token = token_result['data']['accessToken']
                self.current_token = new_token
                self.last_token_refresh_time = time.time()
                logger.info(f"[{self.account_id}] Token刷新成功")
                return new_token
            else:
                logger.error(f"[{self.account_id}] Token刷新失败: {token_result}")
                return None

        except Exception as e:
            logger.error(f"[{self.account_id}] Token刷新异常: {str(e)}")
            return None

    async def token_refresh_loop(self):
        """Token刷新循环"""
        while True:
            try:
                current_time = time.time()
                
                # 检查是否需要刷新token
                if current_time - self.last_token_refresh_time >= self.token_refresh_interval:
                    logger.info(f"[{self.account_id}] Token即将过期，准备刷新...")

                    new_token = await self.refresh_token()
                    if new_token:
                        logger.info(f"[{self.account_id}] Token刷新成功，准备重新建立连接...")
                        # 设置连接重启标志
                        self.connection_restart_flag = True
                        # 关闭当前WebSocket连接，触发重连
                        if self.ws:
                            await self.ws.close()
                        break
                    else:
                        logger.error(f"[{self.account_id}] Token刷新失败，将在{self.token_retry_interval // 60}分钟后重试")
                        await asyncio.sleep(self.token_retry_interval)  # 使用配置的重试间隔
                        continue
                
                # 每分钟检查一次
                await asyncio.sleep(60)
                
            except Exception as e:
                logger.error(f"[{self.account_id}] Token刷新循环出错: {e}")
                await asyncio.sleep(60)

    async def refresh_all_items(self):
        """
        刷新所有商品信息

        遍历数据库中的所有商品ID，逐个调用API获取最新信息并更新数据库
        """
        try:
            # 获取所有商品ID
            item_ids = self.context_manager.get_all_item_ids()

            if not item_ids:
                logger.info(f"[{self.account_id}] 数据库中没有商品信息，跳过刷新")
                return

            logger.info(f"[{self.account_id}] 开始刷新商品信息，共 {len(item_ids)} 个商品")
            success_count = 0
            fail_count = 0

            for item_id in item_ids:
                try:
                    # 调用API获取最新商品信息
                    api_result = self.xianyu.get_item_info(item_id)

                    if 'data' in api_result and 'itemDO' in api_result['data']:
                        item_info = api_result['data']['itemDO']
                        # 更新数据库中的商品信息
                        self.context_manager.save_item_info(item_id, item_info)
                        success_count += 1
                        logger.debug(f"[{self.account_id}] 商品 {item_id} 信息刷新成功")
                    else:
                        fail_count += 1
                        logger.warning(f"[{self.account_id}] 商品 {item_id} 信息刷新失败: {api_result}")

                    # 添加延迟，避免API请求过快被限流
                    await asyncio.sleep(0.5)

                except Exception as e:
                    fail_count += 1
                    logger.error(f"[{self.account_id}] 刷新商品 {item_id} 信息时发生错误: {e}")
                    continue

            logger.info(f"[{self.account_id}] 商品信息刷新完成，成功: {success_count}，失败: {fail_count}")

        except Exception as e:
            logger.error(f"[{self.account_id}] 刷新所有商品信息时发生错误: {e}")

    async def item_refresh_loop(self):
        """
        商品信息定时刷新循环
        """
        while True:
            try:
                current_time = time.time()

                # 检查是否需要刷新商品信息
                if current_time - self.last_refresh_time >= self.refresh_interval:
                    logger.info(f"[{self.account_id}] 开始定时刷新商品信息...")
                    await self.refresh_all_items()
                    self.last_refresh_time = time.time()
                    logger.info(f"[{self.account_id}] 下次刷新时间: {self.refresh_interval / 3600:.1f} 小时后")

                # 每分钟检查一次
                await asyncio.sleep(60)

            except Exception as e:
                logger.error(f"[{self.account_id}] 商品刷新循环出错: {e}")
                await asyncio.sleep(60)

    async def analyze_image(self, image_url: str, item_desc: str, user_message: str) -> str:
        """
        Use vision model to analyze image content comprehensively

        Args:
            image_url: Image URL
            item_desc: Product description (as context)
            user_message: User's text message (might be "[图片]" or with description)

        Returns:
            Complete description of image content (no word limit)
        """
        try:
            vision_client = OpenAI(
                api_key=self.vision_api_key,
                base_url=self.vision_model_base_url
            )

            system_prompt = f"""你是闲鱼客服助手的图片分析模块。当前商品：{item_desc}

请**完整、详细**地描述这张图片的内容，特别注意：
1. 如果是报错截图：完整记录所有错误信息、提示文字、按钮文字、错误代码
2. 如果是产品照片：描述产品状态、瑕疵、细节、标签、包装、配件等
3. 如果是聊天记录：记录所有对话内容和时间信息
4. 如果包含文字内容：完整提取所有可见文字（不要遗漏）
5. 如果是其他类型：详细描述图片中的所有元素

描述格式：
- 图片类型：[报错截图/产品照片/聊天记录/文档/其他]
- 详细内容：[不限字数，完整描述所有可见信息，包括所有文字、图标、UI元素等]
- 关键信息：[提取最重要的信息点]

注意：请务必完整提取图片中的所有文字信息，不要省略任何内容。"""

            logger.debug(f"[{self.account_id}] 开始调用视觉模型分析图片: {image_url}")

            response = vision_client.chat.completions.create(
                model=self.vision_model_name,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {"url": image_url}
                            },
                            {
                                "type": "text",
                                "text": system_prompt
                            }
                        ]
                    }
                ],
                max_tokens=self.vision_max_tokens,
                temperature=self.vision_temperature
            )

            image_description = response.choices[0].message.content
            logger.debug(f"[{self.account_id}] 视觉模型分析完成，描述长度: {len(image_description)} 字符")
            return image_description

        except Exception as e:
            logger.error(f"[{self.account_id}] 视觉模型调用失败: {e}")
            raise

    async def send_msg(self, ws, cid, toid, text):
        text = {
            "contentType": 1,
            "text": {
                "text": text
            }
        }
        text_base64 = str(base64.b64encode(json.dumps(text).encode('utf-8')), 'utf-8')
        msg = {
            "lwp": "/r/MessageSend/sendByReceiverScope",
            "headers": {
                "mid": generate_mid()
            },
            "body": [
                {
                    "uuid": generate_uuid(),
                    "cid": f"{cid}@goofish",
                    "conversationType": 1,
                    "content": {
                        "contentType": 101,
                        "custom": {
                            "type": 1,
                            "data": text_base64
                        }
                    },
                    "redPointPolicy": 0,
                    "extension": {
                        "extJson": "{}"
                    },
                    "ctx": {
                        "appVersion": "1.0",
                        "platform": "web"
                    },
                    "mtags": {},
                    "msgReadStatusSetting": 1
                },
                {
                    "actualReceivers": [
                        f"{toid}@goofish",
                        f"{self.myid}@goofish"
                    ]
                }
            ]
        }
        await ws.send(json.dumps(msg))

    async def init(self, ws):
        # 如果没有token或者token过期，获取新token
        if not self.current_token or (time.time() - self.last_token_refresh_time) >= self.token_refresh_interval:
            logger.info(f"[{self.account_id}] 获取初始token...")
            await self.refresh_token()
        
        if not self.current_token:
            logger.error(f"[{self.account_id}] 无法获取有效token，初始化失败")
            raise Exception("Token获取失败")
            
        msg = {
            "lwp": "/reg",
            "headers": {
                "cache-header": "app-key token ua wv",
                "app-key": "444e9908a51d1cb236a27862abc769c9",
                "token": self.current_token,
                "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36 DingTalk(2.1.5) OS(Windows/10) Browser(Chrome/133.0.0.0) DingWeb/2.1.5 IMPaaS DingWeb/2.1.5",
                "dt": "j",
                "wv": "im:3,au:3,sy:6",
                "sync": "0,0;0;0;",
                "did": self.device_id,
                "mid": generate_mid()
            }
        }
        await ws.send(json.dumps(msg))
        # 等待一段时间，确保连接注册完成
        await asyncio.sleep(1)
        msg = {"lwp": "/r/SyncStatus/ackDiff", "headers": {"mid": "5701741704675979 0"}, "body": [
            {"pipeline": "sync", "tooLong2Tag": "PNM,1", "channel": "sync", "topic": "sync", "highPts": 0,
             "pts": int(time.time() * 1000) * 1000, "seq": 0, "timestamp": int(time.time() * 1000)}]}
        await ws.send(json.dumps(msg))
        logger.info(f'[{self.account_id}] 连接注册完成')

    def is_chat_message(self, message):
        """判断是否为用户聊天消息"""
        try:
            return (
                isinstance(message, dict) 
                and "1" in message 
                and isinstance(message["1"], dict)  # 确保是字典类型
                and "10" in message["1"]
                and isinstance(message["1"]["10"], dict)  # 确保是字典类型
                and "reminderContent" in message["1"]["10"]
            )
        except Exception:
            return False

    def is_sync_package(self, message_data):
        """判断是否为同步包消息"""
        try:
            return (
                isinstance(message_data, dict)
                and "body" in message_data
                and "syncPushPackage" in message_data["body"]
                and "data" in message_data["body"]["syncPushPackage"]
                and len(message_data["body"]["syncPushPackage"]["data"]) > 0
            )
        except Exception:
            return False

    def is_typing_status(self, message):
        """
        Check if message is a typing status indicator and track it

        Args:
            message: Decrypted message data

        Returns:
            bool: True if this is a typing status message
        """
        try:
            if (isinstance(message, dict)
                and "1" in message
                and isinstance(message["1"], list)
                and len(message["1"]) > 0
                and isinstance(message["1"][0], dict)
                and "1" in message["1"][0]
                and isinstance(message["1"][0]["1"], str)
                and "@goofish" in message["1"][0]["1"]):

                # Extract chat_id and mark as typing
                chat_id = message["1"][0]["1"].split('@')[0]
                self.typing_status[chat_id] = True
                logger.debug(f"[{self.account_id}] 会话 {chat_id} 用户正在输入")
                return True
        except Exception as e:
            logger.debug(f"[{self.account_id}] 检测输入状态失败: {e}")
        return False

    def is_system_message(self, message):
        """判断是否为系统消息"""
        try:
            return (
                isinstance(message, dict)
                and "3" in message
                and isinstance(message["3"], dict)
                and "needPush" in message["3"]
                and message["3"]["needPush"] == "false"
            )
        except Exception:
            return False
    
    def is_bracket_system_message(self, message):
        """检查是否为带中括号的系统消息"""
        try:
            if not message or not isinstance(message, str):
                return False
            
            clean_message = message.strip()
            # 检查是否以 [ 开头，以 ] 结尾
            if clean_message.startswith('[') and clean_message.endswith(']'):
                logger.debug(f"[{self.account_id}] 检测到系统消息: {clean_message}")
                return True
            return False
        except Exception as e:
            logger.error(f"[{self.account_id}] 检查系统消息失败: {e}")
            return False

    def check_toggle_keywords(self, message):
        """检查消息是否包含切换关键词"""
        message_stripped = message.strip()
        return message_stripped in self.toggle_keywords

    def is_manual_mode(self, chat_id):
        """检查特定会话是否处于人工接管模式"""
        if chat_id not in self.manual_mode_conversations:
            return False
        
        # 检查是否超时
        current_time = time.time()
        if chat_id in self.manual_mode_timestamps:
            if current_time - self.manual_mode_timestamps[chat_id] > self.manual_mode_timeout:
                # 超时，自动退出人工模式
                self.exit_manual_mode(chat_id)
                return False
        
        return True

    def enter_manual_mode(self, chat_id):
        """进入人工接管模式"""
        self.manual_mode_conversations.add(chat_id)
        self.manual_mode_timestamps[chat_id] = time.time()

    def exit_manual_mode(self, chat_id):
        """退出人工接管模式"""
        self.manual_mode_conversations.discard(chat_id)
        if chat_id in self.manual_mode_timestamps:
            del self.manual_mode_timestamps[chat_id]

    def toggle_manual_mode(self, chat_id):
        """切换人工接管模式"""
        if self.is_manual_mode(chat_id):
            self.exit_manual_mode(chat_id)
            return "auto"
        else:
            self.enter_manual_mode(chat_id)
            return "manual"
    
    def format_price(self, price):
        """
        处理逻辑：标准化价格（分转元）
        """
        try:
            return round(float(price) / 100, 2)
        except (ValueError, TypeError):
            # 遇到 None 或脏数据，默认返回 0
            return 0.0
    
    def build_item_description(self, item_info):
        """构建商品描述"""
        
        # 处理 SKU 列表
        clean_skus = []
        raw_sku_list = item_info.get('skuList', [])
        
        for sku in raw_sku_list:
            # 提取规格文本
            specs = [p['valueText'] for p in sku.get('propertyList', []) if p.get('valueText')]
            spec_text = " ".join(specs) if specs else "默认规格"
            
            clean_skus.append({
                "spec": spec_text,
                "price": self.format_price(sku.get('price', 0)),
                "stock": sku.get('quantity', 0)
            })

        # 获取价格
        valid_prices = [s['price'] for s in clean_skus if s['price'] > 0]
        
        if valid_prices:
            min_price = min(valid_prices)
            max_price = max(valid_prices)
            if min_price == max_price:
                price_display = f"¥{min_price}"
            else:
                price_display = f"¥{min_price} - ¥{max_price}" # 价格区间
        else:
            # 如果没有SKU价格，回退使用商品主价格
            main_price = round(float(item_info.get('soldPrice', 0)), 2)
            price_display = f"¥{main_price}"

        summary = {
            "title": item_info.get('title', ''),
            "desc": item_info.get('desc', ''),
            "price_range": price_display,
            "total_stock": item_info.get('quantity', 0),
            "sku_details": clean_skus
        }

        return json.dumps(summary, ensure_ascii=False)

    def get_chat_lock(self, chat_id):
        """
        Get or create an asyncio lock for a specific chat_id

        Args:
            chat_id: Chat conversation ID

        Returns:
            asyncio.Lock: Lock object for the chat
        """
        if chat_id not in self.chat_locks:
            self.chat_locks[chat_id] = asyncio.Lock()
        return self.chat_locks[chat_id]

    async def schedule_message_processing(self, chat_id, message_data, websocket):
        """
        Schedule message processing with intelligent delay and merging

        This method immediately persists the user message to the database (防止连接断开丢失),
        then schedules a delayed processing task. If new messages arrive within the delay
        period, the timer is reset.

        Args:
            chat_id: Chat conversation ID
            message_data: Raw message data (includes all parsed info)
            websocket: WebSocket connection
        """
        current_time = time.time()

        # Initialize pending messages queue if not exists
        if chat_id not in self.pending_messages:
            self.pending_messages[chat_id] = {
                'messages': [],
                'last_activity': current_time,
                'task': None
            }

        # Add message to queue
        self.pending_messages[chat_id]['messages'].append(message_data)
        self.pending_messages[chat_id]['last_activity'] = current_time

        # Cancel previous delayed task if exists
        if self.pending_messages[chat_id]['task']:
            self.pending_messages[chat_id]['task'].cancel()
            logger.debug(f"[{self.account_id}] 会话 {chat_id} 收到新消息，重置延迟计时器")

        # Create new delayed processing task
        task = asyncio.create_task(
            self.delayed_message_processor(chat_id, websocket)
        )
        self.pending_messages[chat_id]['task'] = task

    async def delayed_message_processor(self, chat_id, websocket):
        """
        Delayed message processor that waits for user to finish typing

        This method continuously checks:
        1. Whether the configured delay time has passed since last activity
        2. Whether the user is still typing

        Only when both conditions are met (delay passed AND not typing) will it
        trigger message processing.

        Args:
            chat_id: Chat conversation ID
            websocket: WebSocket connection
        """
        try:
            while True:
                # Wait for configured delay time
                await asyncio.sleep(self.message_merge_delay)

                # Check if there's new activity
                current_time = time.time()
                last_activity = self.pending_messages[chat_id]['last_activity']

                # If user is still typing, continue waiting
                if self.typing_status.get(chat_id, False):
                    logger.debug(f"[{self.account_id}] 会话 {chat_id} 用户正在输入，继续等待...")
                    # Reset typing status to detect next typing event
                    self.typing_status[chat_id] = False
                    continue

                # If enough time has passed since last activity, start processing
                if (current_time - last_activity) >= self.message_merge_delay:
                    logger.info(f"[{self.account_id}] 会话 {chat_id} 延迟时间到期，开始处理消息")
                    break

        except asyncio.CancelledError:
            # Task was cancelled (new message arrived)
            logger.debug(f"[{self.account_id}] 会话 {chat_id} 延迟任务被取消（有新消息到达）")
            return

        # Use lock to ensure serial processing per chat_id
        async with self.get_chat_lock(chat_id):
            await self.process_merged_messages(chat_id, websocket)

    async def process_merged_messages(self, chat_id, websocket):
        """
        Process merged messages in the queue

        This method processes all pending messages for a chat_id. Currently,
        it uses the last message in the queue for processing (since user messages
        are already persisted to DB individually).

        Args:
            chat_id: Chat conversation ID
            websocket: WebSocket connection
        """
        if chat_id not in self.pending_messages:
            return

        messages = self.pending_messages[chat_id]['messages']
        if not messages:
            return

        logger.info(f"[{self.account_id}] 开始处理会话 {chat_id} 的 {len(messages)} 条合并消息")

        try:
            # Process the last message (most recent)
            # Note: All user messages are already persisted in handle_message_original()
            last_message_data = messages[-1]

            # Call original message handling logic
            await self.handle_message_original(last_message_data, websocket)

        finally:
            # Cleanup queue
            self.pending_messages.pop(chat_id, None)
            # Clear typing status
            self.typing_status.pop(chat_id, None)
            logger.debug(f"[{self.account_id}] 会话 {chat_id} 消息处理完成，清理队列")

    async def handle_message(self, message_data, websocket):
        """
        Message handling entry point (NEW: supports message merging)

        This is the new entry point that implements intelligent message merging.
        It performs basic filtering and then schedules messages for delayed processing.

        Args:
            message_data: Raw WebSocket message data
            websocket: WebSocket connection
        """
        # logger.debug(f"message_data: {message_data}")

        try:
            # Send ACK response
            try:
                message = message_data
                ack = {
                    "code": 200,
                    "headers": {
                        "mid": message["headers"]["mid"] if "mid" in message["headers"] else generate_mid(),
                        "sid": message["headers"]["sid"] if "sid" in message["headers"] else '',
                    }
                }
                if 'app-key' in message["headers"]:
                    ack["headers"]["app-key"] = message["headers"]["app-key"]
                if 'ua' in message["headers"]:
                    ack["headers"]["ua"] = message["headers"]["ua"]
                if 'dt' in message["headers"]:
                    ack["headers"]["dt"] = message["headers"]["dt"]
                await websocket.send(json.dumps(ack))
            except Exception as e:
                pass

            # Filter: check if sync package
            if not self.is_sync_package(message_data):
                return

            # Decrypt message
            sync_data = message_data["body"]["syncPushPackage"]["data"][0]
            if "data" not in sync_data:
                logger.debug(f"[{self.account_id}] 同步包中无data字段")
                return

            try:
                data = sync_data["data"]
                try:
                    data = base64.b64decode(data).decode("utf-8")
                    data = json.loads(data)
                    return
                except Exception as e:
                    decrypted_data = decrypt(data)
                    message = json.loads(decrypted_data)
                    logger.debug(f"[{self.account_id}] 解密数据：{message}")
            except Exception as e:
                logger.error(f"[{self.account_id}] 消息解密失败: {e}")
                return

            # Filter: system order messages
            try:
                if message['3']['redReminder'] in ['等待买家付款', '交易关闭', '等待卖家发货']:
                    user_id = message['1'].split('@')[0]
                    user_url = f'https://www.goofish.com/personal?userId={user_id}'
                    logger.info(f'[{self.account_id}] {message["3"]["redReminder"]}: {user_url}')
                    return
            except:
                pass

            # Filter: typing status (tracked automatically in is_typing_status)
            if self.is_typing_status(message):
                return

            # Filter: non-chat messages
            if not self.is_chat_message(message):
                logger.debug(f"[{self.account_id}] 其他非聊天消息")
                return

            # Extract chat_id for scheduling
            try:
                chat_id = message["1"]["2"].split('@')[0]
            except Exception as e:
                logger.error(f"[{self.account_id}] 无法提取chat_id: {e}")
                return

            # Schedule message processing with delay and merging
            await self.schedule_message_processing(chat_id, message_data, websocket)

        except Exception as e:
            logger.error(f"[{self.account_id}] 消息调度失败: {str(e)}")
            logger.debug(f"[{self.account_id}] 原始消息: {message_data}")

    async def handle_message_original(self, message_data, websocket):
        """处理所有类型的消息（原始完整逻辑）"""
        # logger.debug(f"message_data: {message_data}")

        try:

            try:
                message = message_data
                ack = {
                    "code": 200,
                    "headers": {
                        "mid": message["headers"]["mid"] if "mid" in message["headers"] else generate_mid(),
                        "sid": message["headers"]["sid"] if "sid" in message["headers"] else '',
                    }
                }
                if 'app-key' in message["headers"]:
                    ack["headers"]["app-key"] = message["headers"]["app-key"]
                if 'ua' in message["headers"]:
                    ack["headers"]["ua"] = message["headers"]["ua"]
                if 'dt' in message["headers"]:
                    ack["headers"]["dt"] = message["headers"]["dt"]
                await websocket.send(json.dumps(ack))
            except Exception as e:
                pass

            # 如果不是同步包消息，直接返回
            if not self.is_sync_package(message_data):
                return

            # 获取并解密数据
            sync_data = message_data["body"]["syncPushPackage"]["data"][0]
            
            # 检查是否有必要的字段
            if "data" not in sync_data:
                logger.debug(f"[{self.account_id}] 同步包中无data字段")
                return

            # 解密数据
            try:
                data = sync_data["data"]
                try:
                    data = base64.b64decode(data).decode("utf-8")
                    data = json.loads(data)
                    # logger.info(f"无需解密 message: {data}")
                    return
                except Exception as e:
                    # logger.info(f'加密数据: {data}')
                    decrypted_data = decrypt(data)
                    message = json.loads(decrypted_data)
                    logger.debug(f"[{self.account_id}] 解密数据：{message}", )
            except Exception as e:
                logger.error(f"[{self.account_id}] 消息解密失败: {e}")
                return

            try:
                # 判断是否为订单消息,需要自行编写付款后的逻辑
                if message['3']['redReminder'] == '等待买家付款':
                    user_id = message['1'].split('@')[0]
                    user_url = f'https://www.goofish.com/personal?userId={user_id}'
                    logger.info(f'[{self.account_id}] 等待买家 {user_url} 付款')
                    return
                elif message['3']['redReminder'] == '交易关闭':
                    user_id = message['1'].split('@')[0]
                    user_url = f'https://www.goofish.com/personal?userId={user_id}'
                    logger.info(f'[{self.account_id}] 买家 {user_url} 交易关闭')
                    return
                elif message['3']['redReminder'] == '等待卖家发货':
                    user_id = message['1'].split('@')[0]
                    user_url = f'https://www.goofish.com/personal?userId={user_id}'
                    logger.info(f'[{self.account_id}] 交易成功 {user_url} 等待卖家发货')
                    return

            except:
                pass

            # 判断消息类型
            if self.is_typing_status(message):
                logger.debug(f"[{self.account_id}] 用户正在输入")
                return
            elif not self.is_chat_message(message):
                logger.debug(f"[{self.account_id}] 其他非聊天消息")
                logger.debug(f"[{self.account_id}] 原始消息: {message}")
                return

            # 处理聊天消息
            create_time = int(message["1"]["5"])
            send_user_name = message["1"]["10"]["reminderTitle"]
            send_user_id = message["1"]["10"]["senderUserId"]
            send_message = message["1"]["10"]["reminderContent"]
            send_image = None  # 初始化图片变量
            
            # 检查是否为图片消息
            if send_message == "[图片]":
                try:
                    # 从消息中解析图片链接
                    image_data_str = message["1"]["6"]["3"]["5"]
                    image_data = json.loads(image_data_str)

                    # 提取图片URL
                    if "image" in image_data and "pics" in image_data["image"] and len(image_data["image"]["pics"]) > 0:
                        send_image = image_data["image"]["pics"][0]["url"]
                        logger.info(f"[{self.account_id}] 解析到图片URL: {send_image}")
                    else:
                        logger.warning(f"[{self.account_id}] 图片消息中未找到有效的图片URL")
                except (KeyError, json.JSONDecodeError) as e:
                    logger.error(f"[{self.account_id}] 解析图片消息失败: {e}")
                except Exception as e:
                    logger.error(f"[{self.account_id}] 处理图片消息时发生错误: {e}")
            
            # 时效性验证（过滤5分钟前消息）
            if (time.time() * 1000 - create_time) > self.message_expire_time:
                logger.debug(f"[{self.account_id}] 过期消息丢弃")
                return
                
            # 获取商品ID和会话ID
            url_info = message["1"]["10"]["reminderUrl"]
            item_id = url_info.split("itemId=")[1].split("&")[0] if "itemId=" in url_info else None
            chat_id = message["1"]["2"].split('@')[0]
            
            if not item_id:
                logger.warning(f"[{self.account_id}] 无法获取商品ID")
                return

            # 检查是否为卖家（自己）发送的控制命令
            if send_user_id == self.myid:
                logger.debug(f"[{self.account_id}] 检测到卖家消息，检查是否为控制命令")
                
                # 检查切换命令
                if self.check_toggle_keywords(send_message):
                    mode = self.toggle_manual_mode(chat_id)
                    if mode == "manual":
                        logger.info(f"[{self.account_id}] 🔴 已接管会话 {chat_id} (商品: {item_id})")
                    else:
                        logger.info(f"[{self.account_id}] 🟢 已恢复会话 {chat_id} 的自动回复 (商品: {item_id})")
                    return
                
                # 记录卖家人工回复
                self.context_manager.add_message_by_chat(chat_id, self.myid, item_id, "assistant", send_message)
                logger.info(f"[{self.account_id}] 卖家人工回复 (会话: {chat_id}, 商品: {item_id}): {send_message}")
                return
            
            logger.info(f"[{self.account_id}] 用户: {send_user_name} (ID: {send_user_id}), 商品: {item_id}, 会话: {chat_id}, 消息: {send_message}")


            # 如果当前会话处于人工接管模式，不进行自动回复
            if self.is_manual_mode(chat_id):
                logger.info(f"[{self.account_id}] 🔴 会话 {chat_id} 处于人工接管模式，跳过自动回复")
                # 添加用户消息到上下文
                self.context_manager.add_message_by_chat(chat_id, send_user_id, item_id, "user", send_message)
                return
            # 检查是否为带中括号的系统消息
            if self.is_bracket_system_message(send_message):
                logger.info(f"[{self.account_id}] 检测到系统消息：'{send_message}'，跳过自动回复")
                return
            if self.is_system_message(message):
                logger.debug(f"[{self.account_id}] 系统消息，跳过处理")
                return
            # 从数据库中获取商品信息，如果不存在则从API获取并保存
            item_info = self.context_manager.get_item_info(item_id)
            if not item_info:
                logger.info(f"[{self.account_id}] 从API获取商品信息: {item_id}")
                api_result = self.xianyu.get_item_info(item_id)
                if 'data' in api_result and 'itemDO' in api_result['data']:
                    item_info = api_result['data']['itemDO']
                    # 保存商品信息到数据库
                    self.context_manager.save_item_info(item_id, item_info)
                else:
                    logger.warning(f"[{self.account_id}] 获取商品信息失败: {api_result}")
                    return
            else:
                logger.info(f"[{self.account_id}] 从数据库获取商品信息: {item_id}")

            item_description = f"当前商品的信息如下：{self.build_item_description(item_info)}"

            # 如果有图片，使用视觉模型分析图片内容
            if send_image and self.vision_model_enabled:
                try:
                    logger.info(f"[{self.account_id}] 检测到图片消息，开始调用视觉模型分析...")
                    image_description = await self.analyze_image(send_image, item_description, send_message)
                    # 构建包含图片描述的完整消息
                    send_message = f"[图片]\n图片链接: {send_image}\n图片内容分析:\n{image_description}"
                    logger.info(f"[{self.account_id}] 图片分析完成，描述长度: {len(image_description)} 字符")
                except Exception as e:
                    logger.error(f"[{self.account_id}] 图片分析失败: {e}")
                    # 降级处理：仅记录图片链接
                    send_message = f"[图片]\n图片链接: {send_image}\n(图片分析失败，请查看原图)"


            # 获取完整的对话上下文
            context = self.context_manager.get_context_by_chat(chat_id)
            # 生成回复
            bot_reply = self.bot.generate_reply(
                send_message,
                item_description,
                context=context
            )
            
            # 检查是否需要回复
            if bot_reply == "-":
                logger.info(f"[{self.account_id}] [无需回复] 用户 {send_user_name} 的消息被识别为无需回复类型")
                return
            
            # 添加用户消息到上下文
            self.context_manager.add_message_by_chat(chat_id, send_user_id, item_id, "user", send_message)
            
            # 检查是否为价格意图，如果是则增加议价次数
            if self.bot.last_intent == "price":
                self.context_manager.increment_bargain_count_by_chat(chat_id)
                bargain_count = self.context_manager.get_bargain_count_by_chat(chat_id)
                logger.info(f"[{self.account_id}] 用户 {send_user_name} 对商品 {item_id} 的议价次数: {bargain_count}")
            
            # 添加机器人回复到上下文
            self.context_manager.add_message_by_chat(chat_id, self.myid, item_id, "assistant", bot_reply)
            
            logger.info(f"[{self.account_id}] 机器人回复: {bot_reply}")
            
            # 模拟人工输入延迟
            if self.simulate_human_typing:
                # 基础延迟 0-1秒 + 每字 0.1-0.3秒
                base_delay = random.uniform(0, 1)
                typing_delay = len(bot_reply) * random.uniform(0.1, 0.3)
                total_delay = base_delay + typing_delay
                # 设置最大延迟上限，防止过长回复等待太久
                total_delay = min(total_delay, 10.0)

                logger.info(f"[{self.account_id}] 模拟人工输入，延迟发送 {total_delay:.2f} 秒...")
                await asyncio.sleep(total_delay)

            await self.send_msg(websocket, chat_id, send_user_id, bot_reply)
            
        except Exception as e:
            logger.error(f"[{self.account_id}] 处理消息时发生错误: {str(e)}")
            logger.debug(f"[{self.account_id}] 原始消息: {message_data}")

    async def send_heartbeat(self, ws):
        """发送心跳包并等待响应"""
        try:
            heartbeat_mid = generate_mid()
            heartbeat_msg = {
                "lwp": "/!",
                "headers": {
                    "mid": heartbeat_mid
                }
            }
            await ws.send(json.dumps(heartbeat_msg))
            self.last_heartbeat_time = time.time()
            logger.debug(f"[{self.account_id}] 心跳包已发送")
            return heartbeat_mid
        except Exception as e:
            logger.error(f"[{self.account_id}] 发送心跳包失败: {e}")
            raise

    async def heartbeat_loop(self, ws):
        """心跳维护循环"""
        while True:
            try:
                current_time = time.time()
                
                # 检查是否需要发送心跳
                if current_time - self.last_heartbeat_time >= self.heartbeat_interval:
                    await self.send_heartbeat(ws)
                
                # 检查上次心跳响应时间，如果超时则认为连接已断开
                if (current_time - self.last_heartbeat_response) > (self.heartbeat_interval + self.heartbeat_timeout):
                    logger.warning(f"[{self.account_id}] 心跳响应超时，可能连接已断开")
                    break
                
                await asyncio.sleep(1)
            except Exception as e:
                logger.error(f"[{self.account_id}] 心跳循环出错: {e}")
                break

    async def handle_heartbeat_response(self, message_data):
        """处理心跳响应"""
        try:
            if (
                isinstance(message_data, dict)
                and "headers" in message_data
                and "mid" in message_data["headers"]
                and "code" in message_data
                and message_data["code"] == 200
            ):
                self.last_heartbeat_response = time.time()
                logger.debug(f"[{self.account_id}] 收到心跳响应")
                return True
        except Exception as e:
            logger.error(f"[{self.account_id}] 处理心跳响应出错: {e}")
        return False

    async def main(self):
        while True:
            try:
                # 重置连接重启标志
                self.connection_restart_flag = False
                
                headers = {
                    "Cookie": self.cookies_str,
                    "Host": "wss-goofish.dingtalk.com",
                    "Connection": "Upgrade",
                    "Pragma": "no-cache",
                    "Cache-Control": "no-cache",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
                    "Origin": "https://www.goofish.com",
                    "Accept-Encoding": "gzip, deflate, br, zstd",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                }

                async with websockets.connect(self.base_url, extra_headers=headers) as websocket:
                    self.ws = websocket
                    await self.init(websocket)

                    # 更新状态为在线
                    if self.status_registry:
                        self.status_registry.update(self.account_id, "online", name=self.account_name)

                    # 初始化心跳时间
                    self.last_heartbeat_time = time.time()
                    self.last_heartbeat_response = time.time()

                    # 启动心跳任务
                    self.heartbeat_task = asyncio.create_task(self.heartbeat_loop(websocket))

                    # 启动token刷新任务
                    self.token_refresh_task = asyncio.create_task(self.token_refresh_loop())

                    # 启动时立即刷新一次商品信息
                    logger.info(f"[{self.account_id}] 启动时执行商品信息刷新...")
                    await self.refresh_all_items()
                    self.last_refresh_time = time.time()

                    # 启动商品信息定时刷新任务
                    self.item_refresh_task = asyncio.create_task(self.item_refresh_loop())

                    async for message in websocket:
                        try:
                            # 检查是否需要重启连接
                            if self.connection_restart_flag:
                                logger.info(f"[{self.account_id}] 检测到连接重启标志，准备重新建立连接...")
                                break
                                
                            message_data = json.loads(message)
                            
                            # 处理心跳响应
                            if await self.handle_heartbeat_response(message_data):
                                continue
                            
                            # 发送通用ACK响应
                            if "headers" in message_data and "mid" in message_data["headers"]:
                                ack = {
                                    "code": 200,
                                    "headers": {
                                        "mid": message_data["headers"]["mid"],
                                        "sid": message_data["headers"].get("sid", "")
                                    }
                                }
                                # 复制其他可能的header字段
                                for key in ["app-key", "ua", "dt"]:
                                    if key in message_data["headers"]:
                                        ack["headers"][key] = message_data["headers"][key]
                                await websocket.send(json.dumps(ack))
                            
                            # 处理其他消息
                            await self.handle_message(message_data, websocket)
                                
                        except json.JSONDecodeError:
                            logger.error(f"[{self.account_id}] 消息解析失败")
                        except Exception as e:
                            logger.error(f"[{self.account_id}] 处理消息时发生错误: {str(e)}")
                            logger.debug(f"[{self.account_id}] 原始消息: {message}")

            except websockets.exceptions.ConnectionClosed:
                logger.warning(f"[{self.account_id}] WebSocket连接已关闭")
                if self.status_registry:
                    self.status_registry.update(self.account_id, "reconnecting", name=self.account_name)

            except Exception as e:
                logger.error(f"[{self.account_id}] 连接发生错误: {e}")
                if self.status_registry:
                    self.status_registry.update(self.account_id, "reconnecting", name=self.account_name, error=str(e))
                
            finally:
                # 清理任务
                if self.heartbeat_task:
                    self.heartbeat_task.cancel()
                    try:
                        await self.heartbeat_task
                    except asyncio.CancelledError:
                        pass
                        
                if self.token_refresh_task:
                    self.token_refresh_task.cancel()
                    try:
                        await self.token_refresh_task
                    except asyncio.CancelledError:
                        pass

                if self.item_refresh_task:
                    self.item_refresh_task.cancel()
                    try:
                        await self.item_refresh_task
                    except asyncio.CancelledError:
                        pass

                # 新增：清理所有待处理的消息任务
                unprocessed_count = 0
                for chat_id, pending in list(self.pending_messages.items()):
                    if pending['messages']:
                        unprocessed_count += len(pending['messages'])
                        logger.warning(
                            f"[{self.account_id}] ⚠️ 连接断开，会话 {chat_id} 有 {len(pending['messages'])} 条消息未完成处理"
                        )

                    # 取消延迟任务
                    if pending['task']:
                        pending['task'].cancel()
                        try:
                            await pending['task']
                        except asyncio.CancelledError:
                            pass

                if unprocessed_count > 0:
                    logger.warning(
                        f"[{self.account_id}] ⚠️ 共有 {unprocessed_count} 条消息因连接断开未完成回复，"
                        f"消息已保存到数据库，重连后用户可重新发送"
                    )

                # 清空所有消息合并相关状态
                self.pending_messages.clear()
                self.chat_locks.clear()
                self.typing_status.clear()

                # 如果是主动重启，立即重连；否则等待5秒
                if self.connection_restart_flag:
                    logger.info(f"[{self.account_id}] 主动重启连接，立即重连...")
                else:
                    logger.info(f"[{self.account_id}] 等待5秒后重连...")
                    await asyncio.sleep(5)


async def run_account(account_id: str, live: 'XianyuLive', status_registry):
    """Run a single account with independent fault tolerance."""
    retry_count = 0
    while True:
        try:
            logger.info(f"[{account_id}] 启动账号...")
            if status_registry:
                status_registry.update(account_id, "connecting", name=live.account_name)
            await live.main()
            retry_count = 0
        except Exception as e:
            retry_count += 1
            delay = min(5 * retry_count, 60)
            logger.error(f"[{account_id}] 连接异常: {e}，{delay}秒后重连 (第{retry_count}次)")
            if status_registry:
                status_registry.update(
                    account_id, "reconnecting",
                    name=live.account_name,
                    retry_count=retry_count,
                    error=str(e),
                )
            await asyncio.sleep(delay)


async def async_main():
    """Multi-account async entry point."""
    from account_config import load_accounts_config
    from health_server import AccountStatusRegistry, start_health_server

    config = load_accounts_config("accounts.yaml")

    # Create shared OpenAI client
    client = OpenAI(
        api_key=config.defaults["api_key"],
        base_url=config.defaults.get("model_base_url", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    )

    # Create status registry
    status_registry = AccountStatusRegistry()

    # Create account tasks
    tasks = []
    for account in config.accounts:
        bot = XianyuReplyBot(
            client=client,
            account_id=account.id,
            prompts_dir=account.prompts_dir,
        )
        live = XianyuLive(account, bot, status_registry)
        tasks.append(run_account(account.id, live, status_registry))

    logger.info(f"准备启动 {len(tasks)} 个账号: {[a.id for a in config.accounts]}")

    # Start health server if enabled
    health_tasks = []
    if config.health_check and config.health_check.get("enabled", True):
        health_server = await start_health_server(config.health_check, status_registry)
        health_tasks.append(health_server.serve_forever())

    # Run all accounts concurrently
    await asyncio.gather(*health_tasks, *tasks)


if __name__ == '__main__':
    # Load .env for ${VAR} resolution in accounts.yaml
    if os.path.exists(".env"):
        load_dotenv()
        logger.info("已加载 .env 配置")

    # Configure logging
    log_level = os.getenv("LOG_LEVEL", "DEBUG").upper()
    logger.remove()
    logger.add(
        sys.stderr,
        level=log_level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>"
    )
    logger.info(f"日志级别设置为: {log_level}")

    asyncio.run(async_main())

