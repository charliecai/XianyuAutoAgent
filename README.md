# 🚀 Xianyu AutoAgent - 智能闲鱼客服机器人系统

[![Python Version](https://img.shields.io/badge/python-3.8%2B-blue)](https://www.python.org/) [![LLM Powered](https://img.shields.io/badge/LLM-powered-FF6F61)](https://platform.openai.com/)

专为闲鱼平台打造的AI值守解决方案，实现闲鱼平台7×24小时自动化值守，支持多专家协同决策、智能议价和上下文感知对话。 


## 🌟 核心特性

### 智能对话引擎
| 功能模块   | 技术实现            | 关键特性                                                     |
| ---------- | ------------------- | ------------------------------------------------------------ |
| 上下文感知 | 会话历史存储        | 轻量级对话记忆管理，完整对话历史作为LLM上下文输入            |
| 专家路由   | LLM prompt+规则路由 | 基于提示工程的意图识别 → 专家Agent动态分发，支持议价/技术/客服多场景切换 |
| 多账号支持 | 异步并发架构        | 支持多个闲鱼账号同时运行，独立数据库、��立配置、独立故障隔离 |

### 业务功能矩阵
| 模块     | 已实现                        | 规划中                       |
| -------- | ----------------------------- | ---------------------------- |
| 核心引擎 | ✅ LLM自动回复<br>✅ 上下文管理<br>✅ 多账号并发 | 🔄 情感分析增强               |
| 议价系统 | ✅ 阶梯降价策略                | 🔄 市场比价功能               |
| 技术支持 | ✅ 网络搜索整合                | 🔄 RAG知识库增强              |
| 运维监控 | ✅ 基础日志<br>✅ 健康检查API    | 🔄 钉钉集成<br>🔄  Web管理界面 |

## 🎨效果图
<div align="center">
  <img src="./images/demo1.png" width="600" alt="客服">
  <br>
  <em>图1: 客服随叫随到</em>
</div>


<div align="center">
  <img src="./images/demo2.png" width="600" alt="议价专家">
  <br>
  <em>图2: 阶梯式议价</em>
</div>

<div align="center">
  <img src="./images/demo3.png" width="600" alt="技术专家"> 
  <br>
  <em>图3: 技术专家上场</em>
</div>

<div align="center">
  <img src="./images/log.png" width="600" alt="后台log"> 
  <br>
  <em>图4: 后台log</em>
</div>


## 🚴 快速开始

小白请直接查看[保姆级教学文档](https://my.feishu.cn/wiki/JtkBwkI9GiokZikVdyNceEfZncE)

### 环境要求
- Python 3.8+

### 安装步骤

#### 1. 克隆仓库
```bash
git clone https://github.com/shaxiu/XianyuAutoAgent.git
cd XianyuAutoAgent
```

#### 2. 安装依赖
```bash
pip install -r requirements.txt
```

#### 3. 配置环境变量

创建 `.env` 文件（或重命名 `.env.example`）：

```bash
# LLM Configuration
API_KEY=your_api_key_here
MODEL_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
MODEL_NAME=qwen-max

# Vision Model Configuration
VISION_MODEL_ENABLED=true
VISION_MODEL_NAME=Qwen/Qwen3-VL-30B-A3B-Instruct
VISION_MODEL_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
VISION_API_KEY=your_vision_api_key_here

# Account Cookies (多账号支持)
SHOP1_COOKIES=your_shop1_cookies_here
# SHOP2_COOKIES=your_shop2_cookies_here

# Logging
LOG_LEVEL=DEBUG
```

**获取 COOKIES：** 在闲鱼网页端 F12 打开控制台 → Network → Fetch/XHR → 点击请求 → 复制 cookies

#### 4. 配置账号（多账号支持）

创建 `accounts.yaml` 文件（或重命名 `accounts.yaml.example`）：

```yaml
# 全局默认配置
defaults:
  api_key: "${API_KEY}"
  model_base_url: "${MODEL_BASE_URL}"
  model_name: "qwen-max"
  heartbeat_interval: 15
  token_refresh_interval: 3600
  message_expire_time: 300
  manual_mode_timeout: 3600
  toggle_keywords: "。"
  simulate_human_typing: false

# 健康检查服务
health_check:
  enabled: true
  port: 8080

# 账号列表
accounts:
  - id: "shop1"                      # 账号唯一标识
    name: "我的店铺"                   # 显示名称
    cookies_str: "${SHOP1_COOKIES}"   # 引用 .env 中的变量
    enabled: true
    # 可选：账号专属提示词目录
    # prompts_dir: "prompts/shop1"

  # 添加更多账号
  # - id: "shop2"
  #   name: "第二个店铺"
  #   cookies_str: "${SHOP2_COOKIES}"
  #   enabled: true
```

#### 5. 创建提示词文件

在 `prompts/` 目录下创建以下文件（或重命名 `*_example.txt`）：
- `classify_prompt.txt` - 意图分类提示词
- `price_prompt.txt` - 价格专家提示词
- `tech_prompt.txt` - 技术专家提示词
- `default_prompt.txt` - 默认回复提示词

**账号专属提示词：** 可在 `prompts/shop1/` 等目录创建同名文件覆盖默认提示词

### 使用方法

#### 启动服务
```bash
python main.py
```

#### 健康检查
```bash
# 检查服务是否健康（至少一个账号在线）
curl http://localhost:8080/health

# 查看所有账号状态
curl http://localhost:8080/status
```

### 多账号特性

- ✅ **独立运行** - 每个账号独立 WebSocket 连接、数据库、配置
- ✅ **故障隔离** - 单个账号故障不影响其他账号
- ✅ **共享资源** - 所有账号共享 OpenAI Client，节省资源
- ✅ **灵活配置** - 支持全局默认配置 + 账号级覆盖
- ✅ **健康监控** - HTTP API 实时监控所有账号状态

## 🤝 参与贡献

欢迎通过 Issue 提交建议或 PR 贡献代码，请遵循 [贡献指南](https://contributing.md/)



## 🛡 注意事项

⚠️ 注意：**本项目仅供学习与交流，如有侵权联系作者删除。**

鉴于项目的特殊性，开发团队可能在任何时间**停止更新**或**删除项目**。

如需学习交流，请联系：[coderxiu@qq.com](https://mailto:coderxiu@qq.com/)

## 📱 交流群
欢迎加入项目交流群，交流技术、分享经验、互助学习。
<div align="center">
  <table>
    <tr>
      <td align="center"><strong>交流群14（已满200）</strong></td>
      <td align="center"><strong>交流群15（推荐加入）</strong></td>
    </tr>
    <tr>
      <td><img src="./images/wx_group14-3.png" width="300px" alt="交流群14"></td>
      <td><img src="./images/wx_group15.jpg" width="300px" alt="交流群15"></td>
    </tr>
  </table>
</div>

## 💼 寻找机会

### <a href="https://github.com/shaxiu">@Shaxiu</a>
**🔍寻求方向**：**AI产品经理**  
**📫 联系：** **email**:coderxiu@qq.com；**wx:** coderxiu

### <a href="https://github.com/cv-cat">@CVcat</a>
**🔍寻求方向**：**研发工程师**（python、java、逆向、爬虫）  
**📫 联系：** **email:** 992822653@qq.com；**wx:** CVZC15751076989
## ☕ 请喝咖啡
您的☕和⭐将助力项目持续更新：

<div align="center">
  <img src="./images/wechat_pay.jpg" width="400px" alt="微信赞赏码"> 
  <img src="./images/alipay.jpg" width="400px" alt="支付宝收款码">
</div>


## 📈 Star 趋势
<a href="https://www.star-history.com/#shaxiu/XianyuAutoAgent&Date">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=shaxiu/XianyuAutoAgent&type=Date&theme=dark" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=shaxiu/XianyuAutoAgent&type=Date" />
   <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=shaxiu/XianyuAutoAgent&type=Date" />
 </picture>
</a>


