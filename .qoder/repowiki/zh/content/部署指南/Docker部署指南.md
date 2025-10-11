# Docker部署指南

<cite>
**本文档引用文件**  
- [Dockerfile](file://Dockerfile)
- [main.py](file://main.py)
- [XianyuAgent.py](file://XianyuAgent.py)
- [context_manager.py](file://context_manager.py)
- [requirements.txt](file://requirements.txt)
- [prompts/classify_prompt_example.txt](file://prompts/classify_prompt_example.txt)
- [prompts/default_prompt_example.txt](file://prompts/default_prompt_example.txt)
- [prompts/price_prompt_example.txt](file://prompts/price_prompt_example.txt)
- [prompts/tech_prompt_example.txt](file://prompts/tech_prompt_example.txt)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [多阶段构建详解](#多阶段构建详解)
5. [Docker指令解析](#docker指令解析)
6. [构建与运行](#构建与运行)
7. [环境变量配置](#环境变量配置)
8. [生产环境最佳实践](#生产环境最佳实践)
9. [故障排查](#故障排查)
10. [结论](#结论)

## 简介
本指南详细说明如何使用Docker部署闲鱼AI客服机器人系统。文档深入解析Dockerfile的多阶段构建过程，解释每条指令的作用，并提供完整的构建、运行和配置方法。通过容器化部署，确保应用在不同环境中的一致性，简化部署流程。

## 项目结构
项目采用模块化设计，主要包含以下目录和文件：

```
.
├── prompts/               # 提示词模板文件
│   ├── classify_prompt_example.txt
│   ├── default_prompt_example.txt
│   ├── price_prompt_example.txt
│   └── tech_prompt_example.txt
├── utils/                 # 工具函数
│   └── xianyu_utils.py
├── Dockerfile             # Docker构建文件
├── README.md              # 项目说明
├── XianyuAgent.py         # AI回复核心逻辑
├── XianyuApis.py          # 闲鱼API接口
├── context_manager.py     # 上下文管理器
├── main.py                # 主程序入口
└── requirements.txt       # Python依赖
```

**Diagram sources**
- [Dockerfile](file://Dockerfile)
- [main.py](file://main.py)

## 核心组件
系统由多个核心组件构成，协同完成闲鱼平台的自动化客服功能。

### AI回复引擎
`XianyuAgent.py` 实现了基于大语言模型的智能回复系统，包含意图识别、价格谈判、技术咨询等多个专家Agent。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L1-L288)

### 上下文管理器
`context_manager.py` 负责管理对话历史和商品信息，使用SQLite数据库进行持久化存储。

**Section sources**
- [context_manager.py](file://context_manager.py#L1-L309)

### 主程序入口
`main.py` 是系统的主要入口，负责WebSocket连接、消息处理和心跳维护。

**Section sources**
- [main.py](file://main.py#L1-L628)

## 多阶段构建详解
Dockerfile采用多阶段构建策略，分为构建阶段（builder）和最终阶段，以优化镜像大小和安全性。

### 构建阶段（builder）
```dockerfile
FROM python:3.10-alpine AS builder

WORKDIR /app

# 只安装构建所需的依赖
RUN apk add --no-cache --virtual .build-deps \
    gcc \
    musl-dev \
    libffi-dev \
    build-base

# 创建虚拟环境并安装依赖
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# 复制依赖文件并安装
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
```

构建阶段的主要任务是安装编译依赖并创建Python虚拟环境。使用`--virtual .build-deps`标记的包在最终镜像中不会保留，确保构建环境的纯净。

**Diagram sources**
- [Dockerfile](file://Dockerfile#L1-L20)

### 最终阶段
```dockerfile
FROM python:3.10-alpine

# 添加元数据标签
LABEL maintainer="coderxiu<coderxiu@qq.com>"
LABEL description="闲鱼AI客服机器人"
LABEL version="2.0"

# 设置时区和编码
ENV TZ=Asia/Shanghai \
    PYTHONIOENCODING=utf-8 \
    LANG=C.UTF-8 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# 只安装运行时必要的包
RUN apk add --no-cache \
    tzdata \
    && ln -snf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime \
    && echo Asia/Shanghai > /etc/timezone \
    # 清理apk缓存
    && rm -rf /var/cache/apk/*
```

最终阶段从构建阶段复制虚拟环境，只安装运行时必需的包，创建轻量化的生产镜像。

**Diagram sources**
- [Dockerfile](file://Dockerfile#L22-L50)

## Docker指令解析
本节详细解释Dockerfile中的每条关键指令。

### 基础镜像选择
`python:3.10-alpine` 使用Alpine Linux作为基础镜像，具有体积小、安全性高的特点，适合生产环境部署。

### 环境变量设置
```dockerfile
ENV TZ=Asia/Shanghai \
    PYTHONIOENCODING=utf-8 \
    LANG=C.UTF-8 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
```
这些环境变量确保了正确的时区、字符编码和Python运行时行为。

### 依赖复制与安装
```dockerfile
COPY --from=builder /opt/venv /opt/venv
```
从构建阶段复制已安装依赖的虚拟环境到最终镜像，避免重复安装。

### 提示词文件处理
```dockerfile
COPY prompts/classify_prompt_example.txt prompts/classify_prompt.txt
COPY prompts/price_prompt_example.txt prompts/price_prompt.txt
COPY prompts/tech_prompt_example.txt prompts/tech_prompt.txt
COPY prompts/default_prompt_example.txt prompts/default_prompt.txt
```
复制示例提示词文件并重命名为正式文件名，供AI系统加载使用。

### 容器启动命令
```dockerfile
CMD ["python", "main.py"]
```
定义容器启动时执行的命令，运行主程序。

**Section sources**
- [Dockerfile](file://Dockerfile#L1-L64)

## 构建与运行
提供完整的Docker构建和运行命令。

### 构建镜像
```bash
docker build -t xianyu-auto-agent .
```

### 运行容器
```bash
docker run -e COOKIES_STR=your_cookies xianyu-auto-agent
```

### 带日志卷的运行
```bash
docker run -e COOKIES_STR=your_cookies \
  -v ./logs:/app/logs \
  xianyu-auto-agent
```

**Section sources**
- [Dockerfile](file://Dockerfile)
- [README.md](file://README.md#L1-L163)

## 环境变量配置
通过Docker环境变量传递系统配置。

### 必需配置
- `COOKIES_STR`: 闲鱼网页端获取的Cookie
- `API_KEY`: 大模型平台的API密钥
- `MODEL_BASE_URL`: 模型服务地址
- `MODEL_NAME`: 模型名称

### 可选配置
- `TOGGLE_KEYWORDS`: 人工接管切换关键词
- `LOG_LEVEL`: 日志级别
- `HEARTBEAT_INTERVAL`: 心跳间隔

**Section sources**
- [main.py](file://main.py#L45-L53)
- [XianyuAgent.py](file://XianyuAgent.py#L8-L17)

## 生产环境最佳实践
为确保系统稳定运行，推荐以下生产环境实践。

### 使用Docker Compose
```yaml
version: '3'
services:
  xianyu-agent:
    build: .
    environment:
      - COOKIES_STR=${COOKIES_STR}
      - API_KEY=${API_KEY}
    volumes:
      - ./data:/app/data
      - ./logs:/app/logs
    restart: unless-stopped
```

### 挂载外部配置
将数据库和日志目录挂载到宿主机，防止容器重启后数据丢失。

### 健康检查
```dockerfile
HEALTHCHECK --interval=30s --timeout=3s --start-period=60s --retries=3 \
  CMD curl -f http://localhost:8080/health || exit 1
```

**Section sources**
- [Dockerfile](file://Dockerfile)
- [main.py](file://main.py)

## 故障排查
常见问题及解决方案。

### 构建失败
检查`requirements.txt`中的包是否兼容Alpine Linux，某些包可能需要额外的编译依赖。

### 容器启动后立即退出
- 检查必需的环境变量是否设置
- 查看容器日志：`docker logs container_name`
- 确认Cookie有效性

### WebSocket连接问题
- 检查网络连接
- 验证Cookie是否过期
- 查看API调用频率限制

**Section sources**
- [main.py](file://main.py#L509-L605)
- [XianyuApis.py](file://XianyuApis.py#L1-L267)

## 结论
通过Docker多阶段构建，成功创建了轻量化的闲鱼AI客服机器人镜像。该部署方案具有环境一致性、易于扩展和维护的优点，适合生产环境使用。结合Docker Compose和外部卷挂载，可进一步提升系统的稳定性和可靠性。