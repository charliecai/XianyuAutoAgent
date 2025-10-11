# 自定义Agent开发

<cite>
**Referenced Files in This Document**   
- [XianyuAgent.py](file://XianyuAgent.py)
- [main.py](file://main.py)
- [context_manager.py](file://context_manager.py)
- [prompts/price_prompt_example.txt](file://prompts/price_prompt_example.txt)
- [prompts/tech_prompt_example.txt](file://prompts/tech_prompt_example.txt)
</cite>

## 目录
1. [引言](#引言)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构概述](#架构概述)
5. [详细组件分析](#详细组件分析)
6. [依赖分析](#依赖分析)
7. [性能考虑](#性能考虑)
8. [故障排除指南](#故障排除指南)
9. [结论](#结论)

## 引言

本文档旨在为开发者提供创建自定义Agent的完整指南。通过继承`BaseAgent`类，开发者可以创建针对特定业务场景的智能代理，如物流查询Agent或售后支持Agent。文档详细说明了`BaseAgent`提供的核心方法及其扩展方式，并提供了完整的代码示例和最佳实践。

## 项目结构

项目采用模块化设计，主要包含以下几个核心组件：

```mermaid
graph TB
subgraph "核心模块"
XianyuAgent["XianyuAgent.py<br>Agent基类与实现"]
main["main.py<br>主程序入口"]
context_manager["context_manager.py<br>上下文管理器"]
end
subgraph "配置与提示词"
prompts["prompts/<br>提示词模板"]
utils["utils/<br>工具函数"]
end
XianyuAgent --> main
context_manager --> main
prompts --> XianyuAgent
utils --> main
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py)
- [main.py](file://main.py)
- [context_manager.py](file://context_manager.py)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py)
- [main.py](file://main.py)
- [context_manager.py](file://context_manager.py)

## 核心组件

本项目的核心组件包括`BaseAgent`基类、`XianyuReplyBot`主控制器、`IntentRouter`意图路由器以及各种具体的Agent实现。这些组件共同构成了一个可扩展的智能回复系统。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py)
- [main.py](file://main.py)

## 架构概述

系统采用分层架构设计，通过意图识别路由到不同的专业Agent进行处理。整体架构如下：

```mermaid
graph TD
User[用户消息] --> Router[IntentRouter]
Router --> |技术咨询| TechAgent[TechAgent]
Router --> |价格协商| PriceAgent[PriceAgent]
Router --> |分类识别| ClassifyAgent[ClassifyAgent]
Router --> |默认处理| DefaultAgent[DefaultAgent]
BaseAgent[BaseAgent] --> TechAgent
BaseAgent --> PriceAgent
BaseAgent --> ClassifyAgent
BaseAgent --> DefaultAgent
ContextManager[ChatContextManager] --> XianyuReplyBot
XianyuReplyBot[XianyuReplyBot] --> Router
XianyuReplyBot --> Agents[Agents]
Agents --> BaseAgent
XianyuReplyBot --> ContextManager
main[main.py] --> XianyuReplyBot
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py)
- [main.py](file://main.py)
- [context_manager.py](file://context_manager.py)

## 详细组件分析

### BaseAgent基类分析

`BaseAgent`是所有Agent的基类，提供了核心功能的模板方法和可扩展的钩子方法。

```mermaid
classDiagram
class BaseAgent {
+client
+system_prompt
+safety_filter
+generate(user_msg, item_desc, context, bargain_count) str
+_build_messages(user_msg, item_desc, context) List[Dict]
+_call_llm(messages, temperature) str
}
class PriceAgent {
+generate(user_msg, item_desc, context, bargain_count) str
+_calc_temperature(bargain_count) float
}
class TechAgent {
+generate(user_msg, item_desc, context, bargain_count) str
}
class ClassifyAgent {
+generate(**args) str
}
class DefaultAgent {
+_call_llm(messages, *args) str
}
BaseAgent <|-- PriceAgent
BaseAgent <|-- TechAgent
BaseAgent <|-- ClassifyAgent
BaseAgent <|-- DefaultAgent
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)

### Agent创建与注册流程

创建新的业务Agent需要遵循以下步骤：

#### 1. 继承BaseAgent类

创建新的Agent类需要继承`BaseAgent`基类，并根据业务需求重写相应的方法。

```mermaid
flowchart TD
Start([开始]) --> InheritBase["继承BaseAgent类"]
InheritBase --> OverrideGenerate["重写generate方法<br>可选"]
OverrideGenerate --> OverrideBuildMessages["重写_build_messages方法<br>可选"]
OverrideBuildMessages --> OverrideCallLLM["重写_call_llm方法<br>可选"]
OverrideCallLLM --> ImplementLogic["实现业务逻辑"]
ImplementLogic --> AddTypeHints["添加类型提示"]
AddTypeHints --> HandleExceptions["添加异常处理"]
HandleExceptions --> AddLogging["添加日志记录"]
AddLogging --> End([完成])
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)

#### 2. 实现generate方法

`generate`方法是Agent的核心入口，负责生成最终的回复。以下是一个完整的实现示例：

```mermaid
sequenceDiagram
participant User as 用户
participant Bot as XianyuReplyBot
participant Agent as 自定义Agent
participant LLM as 大语言模型
User->>Bot : 发送消息
Bot->>Agent : 调用generate方法
Agent->>Agent : 调用_build_messages构建消息链
Agent->>Agent : 添加上下文参数
Agent->>LLM : 调用_call_llm发送请求
LLM-->>Agent : 返回模型响应
Agent->>Agent : 应用安全过滤
Agent-->>Bot : 返回最终回复
Bot-->>User : 发送回复
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)

### XianyuReplyBot与IntentRouter集成

新创建的Agent需要在`XianyuReplyBot`中注册，并在`IntentRouter`中添加相应的路由规则。

```mermaid
classDiagram
class XianyuReplyBot {
+client
+agents
+router
+_init_agents()
+_init_system_prompts()
+generate_reply(user_msg, item_desc, context) str
}
class IntentRouter {
+rules
+classify_agent
+detect(user_msg, item_desc, context) str
}
XianyuReplyBot --> IntentRouter
XianyuReplyBot --> BaseAgent
IntentRouter --> ClassifyAgent
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L7-L135)
- [XianyuAgent.py](file://XianyuAgent.py#L138-L188)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L7-L135)
- [XianyuAgent.py](file://XianyuAgent.py#L138-L188)

## 依赖分析

系统各组件之间的依赖关系如下：

```mermaid
graph TD
main[main.py] --> XianyuReplyBot[XianyuReplyBot]
XianyuReplyBot --> BaseAgent[BaseAgent]
XianyuReplyBot --> IntentRouter[IntentRouter]
BaseAgent --> OpenAI["OpenAI API"]
XianyuReplyBot --> context_manager[ChatContextManager]
main --> context_manager
PriceAgent[PriceAgent] --> BaseAgent
TechAgent[TechAgent] --> BaseAgent
ClassifyAgent[ClassifyAgent] --> BaseAgent
DefaultAgent[DefaultAgent] --> BaseAgent
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py)
- [main.py](file://main.py)
- [context_manager.py](file://context_manager.py)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py)
- [main.py](file://main.py)
- [context_manager.py](file://context_manager.py)

## 性能考虑

### 上下文管理优化

`ChatContextManager`通过SQLite数据库实现了高效的上下文持久化存储，支持按会话ID检索对话历史和议价次数统计。

```mermaid
flowchart TD
Start([开始]) --> CheckDB["检查数据库是否存在"]
CheckDB --> |不存在| CreateDB["创建数据库和表结构"]
CreateDB --> InitDB["初始化完成"]
CheckDB --> |存在| ConnectDB["连接现有数据库"]
ConnectDB --> CheckSchema["检查表结构完整性"]
CheckSchema --> |需要更新| UpdateSchema["更新表结构"]
UpdateSchema --> InitDB
CheckSchema --> |完整| InitDB
InitDB --> End([初始化完成])
```

**Diagram sources**
- [context_manager.py](file://context_manager.py)

**Section sources**
- [context_manager.py](file://context_manager.py)

### 议价次数集成

议价次数作为重要的上下文参数，通过`ChatContextManager`进行管理和传递：

```mermaid
sequenceDiagram
participant Context as ChatContextManager
participant Bot as XianyuReplyBot
participant Agent as PriceAgent
Bot->>Context : get_context_by_chat(chat_id)
Context-->>Bot : 返回对话历史<br>包含议价次数
Bot->>Agent : generate(..., bargain_count=n)
Agent->>Agent : 根据bargain_count调整策略
Agent-->>Bot : 返回回复
Bot->>Context : increment_bargain_count_by_chat(chat_id)
Context-->>Bot : 议价次数+1
```

**Diagram sources**
- [context_manager.py](file://context_manager.py)
- [XianyuAgent.py](file://XianyuAgent.py)

**Section sources**
- [context_manager.py](file://context_manager.py)
- [XianyuAgent.py](file://XianyuAgent.py)

## 故障排除指南

### 常见问题与解决方案

| 问题现象 | 可能原因 | 解决方案 |
|--------|--------|--------|
| Agent未被调用 | 意图路由规则不匹配 | 检查`IntentRouter`的关键词和正则表达式配置 |
| 提示词加载失败 | 文件路径错误或权限问题 | 确认`prompts/`目录存在且文件可读 |
| 数据库连接失败 | 数据库文件路径不可写 | 确保`data/`目录存在且有写权限 |
| 模型调用超时 | API密钥无效或网络问题 | 检查环境变量`API_KEY`和`MODEL_BASE_URL` |

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py)
- [context_manager.py](file://context_manager.py)

## 结论

通过继承`BaseAgent`类，开发者可以轻松创建针对特定业务场景的自定义Agent。系统提供了完善的基础设施，包括意图路由、上下文管理、安全过滤等功能，使得开发者可以专注于业务逻辑的实现。遵循本文档中的最佳实践，可以确保新创建的Agent与现有系统无缝集成，提供一致且高质量的用户体验。