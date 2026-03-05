import re
from typing import List, Dict
import os
from openai import OpenAI
from loguru import logger


class XianyuReplyBot:
    def __init__(self, client=None, account_id="default", prompts_dir=None, default_prompts_dir="prompts"):
        """Initialize the reply bot.

        Args:
            client: OpenAI client instance (shared across accounts).
                    If None, creates one from env vars (backward compat).
            account_id: Unique account identifier for logging.
            prompts_dir: Account-specific prompts directory (optional override).
            default_prompts_dir: Default prompts directory for fallback.
        """
        self.account_id = account_id
        # Use injected client or create one from env vars (backward compat)
        if client is not None:
            self.client = client
        else:
            self.client = OpenAI(
                api_key=os.getenv("API_KEY"),
                base_url=os.getenv("MODEL_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            )
        self.prompts_dir = prompts_dir
        self.default_prompts_dir = default_prompts_dir
        self._init_system_prompts(prompts_dir, default_prompts_dir)
        self._init_agents()
        self.router = IntentRouter(self.agents['classify'])
        self.last_intent = None  # 记录最后一次意图


    def _init_agents(self):
        """初始化各领域Agent"""
        self.agents = {
            'classify': ClassifyAgent(self.client, self.classify_prompt, self._safe_filter, self.account_id),
            'price': PriceAgent(self.client, self.price_prompt, self._safe_filter, self.account_id),
            'tech': TechAgent(self.client, self.tech_prompt, self._safe_filter, self.account_id),
            'default': DefaultAgent(self.client, self.default_prompt, self._safe_filter, self.account_id),
        }

    def _init_system_prompts(self, prompts_dir=None, default_prompts_dir="prompts"):
        """初始化各Agent专用提示词，支持账号级别覆盖。

        Loading priority (highest to lowest):
        1. {prompts_dir}/{name}.txt (account-specific, if prompts_dir is set)
        2. {default_prompts_dir}/hongmacode/{name}.txt (existing priority path)
        3. {default_prompts_dir}/{name}.txt (default shared)
        4. {default_prompts_dir}/{name}_example.txt (example fallback)
        """
        def load_prompt_content(name: str) -> str:
            """尝试按优先级加载提示词文件"""
            # 1. Account-specific override
            if prompts_dir:
                account_path = os.path.join(prompts_dir, f"{name}.txt")
                if os.path.exists(account_path):
                    with open(account_path, "r", encoding="utf-8") as f:
                        content = f.read()
                        logger.debug(f"[{self.account_id}] 已加载账号专属 {name} 提示词: {account_path}")
                        return content

            # 2. hongmacode subdirectory
            hongmacode_path = os.path.join(default_prompts_dir, "hongmacode", f"{name}.txt")
            if os.path.exists(hongmacode_path):
                with open(hongmacode_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    logger.debug(f"[{self.account_id}] 已加载 {name} 提示词: {hongmacode_path}")
                    return content

            # 3. Default directory
            default_path = os.path.join(default_prompts_dir, f"{name}.txt")
            if os.path.exists(default_path):
                with open(default_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    logger.debug(f"[{self.account_id}] 已加载 {name} 提示词: {default_path}")
                    return content

            # 4. Example fallback
            example_path = os.path.join(default_prompts_dir, f"{name}_example.txt")
            with open(example_path, "r", encoding="utf-8") as f:
                content = f.read()
                logger.debug(f"[{self.account_id}] 已加载 {name} 示例提示词: {example_path}")
                return content

        try:
            self.classify_prompt = load_prompt_content("classify_prompt")
            self.price_prompt = load_prompt_content("price_prompt")
            self.tech_prompt = load_prompt_content("tech_prompt")
            self.default_prompt = load_prompt_content("default_prompt")
            logger.info(f"[{self.account_id}] 成功加载所有提示词")
        except Exception as e:
            logger.error(f"[{self.account_id}] 加载提示词时出错: {e}")
            raise

    def _safe_filter(self, text: str) -> str:
        """安全过滤模块"""
        blocked_phrases = ["微信", "QQ", "支付宝", "银行卡", "线下"]
        return "[安全提醒]请通过平台沟通" if any(p in text for p in blocked_phrases) else text

    def format_history(self, context: List[Dict]) -> str:
        """格式化对话历史，返回完整的对话记录"""
        # 过滤掉系统消息，只保留用户和助手的对话
        user_assistant_msgs = [msg for msg in context if msg['role'] in ['user', 'assistant']]
        return "\n".join([f"{msg['role']}: {msg['content']}" for msg in user_assistant_msgs])

    def generate_reply(self, user_msg: str, item_desc: str, context: List[Dict]) -> str:
        """生成回复主流程"""
        formatted_context = self.format_history(context)

        # 1. 路由决策
        detected_intent = self.router.detect(user_msg, item_desc, formatted_context)

        # 2. 获取对应Agent
        internal_intents = {'classify'}  # 定义不对外开放的Agent

        if detected_intent == 'no_reply':
            # 无需回复的情况
            logger.info(f'[{self.account_id}] 意图识别完成: no_reply - 无需回复')
            self.last_intent = 'no_reply'
            return "-"  # 返回特殊标记，表示无需回复
        elif detected_intent in self.agents and detected_intent not in internal_intents:
            agent = self.agents[detected_intent]
            logger.info(f'[{self.account_id}] 意图识别完成: {detected_intent}')
            self.last_intent = detected_intent  # 保存当前意图
        else:
            agent = self.agents['default']
            logger.info(f'[{self.account_id}] 意图识别完成: default')
            self.last_intent = 'default'  # 保存当前意图

        # 3. 获取议价次数
        bargain_count = self._extract_bargain_count(context)
        logger.info(f'[{self.account_id}] 议价次数: {bargain_count}')

        # 4. 生成回复
        return agent.generate(
            user_msg=user_msg,
            item_desc=item_desc,
            context=formatted_context,
            bargain_count=bargain_count
        )

    def _extract_bargain_count(self, context: List[Dict]) -> int:
        """从上下文中提取议价次数信息。

        Args:
            context: 对话历史

        Returns:
            int: 议价次数，如果没有找到则返回0
        """
        # 查找系统消息中的议价次数信息
        for msg in context:
            if msg['role'] == 'system' and '议价次数' in msg['content']:
                try:
                    # 提取议价次数
                    match = re.search(r'议价次数[:：]\s*(\d+)', msg['content'])
                    if match:
                        return int(match.group(1))
                except Exception:
                    pass
        return 0

    def reload_prompts(self):
        """重新加载所有提示词"""
        logger.info(f"[{self.account_id}] 正在重新加载提示词...")
        self._init_system_prompts(self.prompts_dir, self.default_prompts_dir)
        self._init_agents()
        logger.info(f"[{self.account_id}] 提示词重新加载完成")


class IntentRouter:
    """意图路由决策器"""

    def __init__(self, classify_agent):
        self.rules = {
            'tech': {  # 技术类优先判定
                'keywords': ['参数', '规格', '型号', '连接', '对比'],
                'patterns': [
                    r'和.+比'
                ]
            },
            'price': {
                'keywords': ['便宜', '价', '砍价', '少点'],
                'patterns': [r'\d+元', r'能少\d+']
            }
        }
        self.classify_agent = classify_agent

    def detect(self, user_msg: str, item_desc, context) -> str:
        """三级路由策略（技术优先）"""
        text_clean = re.sub(r'[^\w\u4e00-\u9fa5]', '', user_msg)

        # 1. 技术类关键词优先检查
        if any(kw in text_clean for kw in self.rules['tech']['keywords']):
            return 'tech'

        # 2. 技术类正则优先检查
        for pattern in self.rules['tech']['patterns']:
            if re.search(pattern, text_clean):
                return 'tech'

        # 3. 价格类检查
        for intent in ['price']:
            if any(kw in text_clean for kw in self.rules[intent]['keywords']):
                return intent

            for pattern in self.rules[intent]['patterns']:
                if re.search(pattern, text_clean):
                    return intent

        # 4. 大模型兜底
        return self.classify_agent.generate(
            user_msg=user_msg,
            item_desc=item_desc,
            context=context
        )


class BaseAgent:
    """Agent基类"""

    def __init__(self, client, system_prompt, safety_filter, account_id="default"):
        """Initialize base agent.

        Args:
            client: OpenAI client instance.
            system_prompt: System prompt text for this agent.
            safety_filter: Callable for filtering unsafe content.
            account_id: Account identifier for logging.
        """
        self.client = client
        self.system_prompt = system_prompt
        self.safety_filter = safety_filter
        self.account_id = account_id

    def generate(self, user_msg: str, item_desc: str, context: str, bargain_count: int = 0) -> str:
        """生成回复模板方法"""
        messages = self._build_messages(user_msg, item_desc, context)
        response = self._call_llm(messages)
        return self.safety_filter(response)

    def _build_messages(self, user_msg: str, item_desc: str, context: str) -> List[Dict]:
        """构建消息链"""
        return [
            {"role": "system", "content": f"【商品信息】{item_desc}\n【你与客户对话历史】{context}\n{self.system_prompt}"},
            {"role": "user", "content": user_msg}
        ]

    def _call_llm(self, messages: List[Dict], temperature: float = 0.2) -> str:
        """调用大模型"""
        response = self.client.chat.completions.create(
            model=os.getenv("MODEL_NAME", "qwen-max"),
            messages=messages,
            temperature=temperature,
            max_tokens=500,
            top_p=0.8
        )
        return response.choices[0].message.content


class PriceAgent(BaseAgent):
    """议价处理Agent"""

    def generate(self, user_msg: str, item_desc: str, context: str, bargain_count: int=0) -> str:
        """重写生成逻辑"""
        dynamic_temp = self._calc_temperature(bargain_count)
        messages = self._build_messages(user_msg, item_desc, context)
        messages[0]['content'] += f"\n▲当前议价轮次：{bargain_count}"

        response = self.client.chat.completions.create(
            model=os.getenv("MODEL_NAME", "qwen-max"),
            messages=messages,
            temperature=dynamic_temp,
            max_tokens=500,
            top_p=0.8
        )
        return self.safety_filter(response.choices[0].message.content)

    def _calc_temperature(self, bargain_count: int) -> float:
        """动态温度策略"""
        return min(0.1 + bargain_count * 0.15, 0.9)


class TechAgent(BaseAgent):
    """技术咨询Agent"""
    def generate(self, user_msg: str, item_desc: str, context: str, bargain_count: int=0) -> str:
        """重写生成逻辑"""
        messages = self._build_messages(user_msg, item_desc, context)

        response = self.client.chat.completions.create(
            model=os.getenv("MODEL_NAME", "qwen-max"),
            messages=messages,
            temperature=0.2,
            max_tokens=500,
            top_p=0.8,
            extra_body={
                "enable_search": True,
            }
        )

        return self.safety_filter(response.choices[0].message.content)


class ClassifyAgent(BaseAgent):
    """意图识别Agent"""

    def generate(self, **args) -> str:
        response = super().generate(**args)
        return response


class DefaultAgent(BaseAgent):
    """默认处理Agent"""

    def _call_llm(self, messages: List[Dict], *args) -> str:
        """限制默认回复长度"""
        response = super()._call_llm(messages, temperature=0.7)
        return response
