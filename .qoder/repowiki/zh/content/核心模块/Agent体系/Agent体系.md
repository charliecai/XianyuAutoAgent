# Agent体系

<cite>
**Referenced Files in This Document**   
- [XianyuAgent.py](file://XianyuAgent.py)
- [prompts/price_prompt_example.txt](file://prompts/price_prompt_example.txt)
- [prompts/tech_prompt_example.txt](file://prompts/tech_prompt_example.txt)
- [prompts/default_prompt_example.txt](file://prompts/default_prompt_example.txt)
- [prompts/classify_prompt_example.txt](file://prompts/classify_prompt_example.txt)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构概述](#架构概述)
5. [详细组件分析](#详细组件分析)
6. [依赖分析](#依赖分析)
7. [性能考虑](#性能考虑)
8. [故障排除指南](#故障排除指南)
9. [结论](#结论)

## 简介

本文档全面阐述了闲鱼自动化回复系统中的Agent体系设计。该体系以`BaseAgent`为基类，通过继承机制构建了多个专用Agent，包括`PriceAgent`（议价处理）、`TechAgent`（技术咨询）、`DefaultAgent`（默认处理）和`ClassifyAgent`（意图识别）。这些Agent通过工厂模式在`XianyuReplyBot`中被初始化和管理，实现了基于用户意图的智能路由和响应生成。体系的核心在于利用大模型API，结合商品信息、对话历史和特定的系统提示词，生成安全、合规且符合场景的回复。

## 项目结构

项目结构清晰地分离了核心逻辑、提示词配置和其他辅助组件。

```mermaid
graph TD
subgraph "核心模块"
XianyuAgent["XianyuAgent.py<br/>Agent体系核心"]
end
subgraph "配置"
Prompts["prompts/<br/>提示词文件"]
end
subgraph "辅助模块"
Utils["utils/<br/>工具函数"]
Context["context_manager.py<br/>上下文管理"]
end
subgraph "入口与配置"
Main["main.py<br/>程序入口"]
Docker["Dockerfile<br/>容器化配置"]
Requirements["requirements.txt<br/>依赖声明"]
Readme["README.md<br/>项目说明"]
end
XianyuAgent --> Prompts : "加载"
XianyuAgent --> Utils : "使用"
XianyuAgent --> Context : "使用"
Main --> XianyuAgent : "启动"
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py)
- [prompts/price_prompt_example.txt](file://prompts/price_prompt_example.txt)

## 核心组件

Agent体系的核心是`BaseAgent`基类及其四个子类。`BaseAgent`定义了所有Agent共有的初始化参数、公共接口和处理流程。子类通过重写`generate`或`_call_llm`方法来实现特定领域的逻辑。`XianyuReplyBot`作为协调者，负责初始化所有Agent、管理提示词、执行意图路由，并根据路由结果调用相应的Agent生成回复。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L287)

## 架构概述

整个系统采用分层和模块化设计，`XianyuReplyBot`作为顶层协调者，集成了意图路由、Agent工厂和安全过滤等功能。

```mermaid
graph TD
Client["用户消息"] --> XianyuReplyBot["XianyuReplyBot<br/>协调中心"]
subgraph "XianyuReplyBot"
XianyuReplyBot --> IntentRouter["IntentRouter<br/>意图路由"]
IntentRouter --> ClassifyAgent["ClassifyAgent<br/>大模型兜底分类"]
XianyuReplyBot --> Agents["Agent工厂<br/>{'classify', 'price', 'tech', 'default'}"]
Agents --> BaseAgent["BaseAgent<br/>基类"]
BaseAgent --> LLM["大模型API"]
XianyuReplyBot --> SafetyFilter["_safe_filter<br/>安全过滤"]
end
XianyuReplyBot --> Client["生成的回复"]
style BaseAgent fill:#f9f,stroke:#333
style ClassifyAgent fill:#f96,stroke:#333
style LLM fill:#bbf,stroke:#333,color:#fff
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L19-L188)
- [XianyuAgent.py](file://XianyuAgent.py#L191-L287)

## 详细组件分析

### BaseAgent 基类分析

`BaseAgent`是整个Agent体系的基石，采用模板方法模式定义了回复生成的通用流程。

#### 类图
```mermaid
classDiagram
class BaseAgent {
+client OpenAI
+system_prompt string
+safety_filter function
+generate(user_msg, item_desc, context, bargain_count) string
-_build_messages(user_msg, item_desc, context) List[Dict]
-_call_llm(messages, temperature) string
}
BaseAgent <|-- PriceAgent
BaseAgent <|-- TechAgent
BaseAgent <|-- DefaultAgent
BaseAgent <|-- ClassifyAgent
class PriceAgent {
+generate(user_msg, item_desc, context, bargain_count) string
-_calc_temperature(bargain_count) float
}
class TechAgent {
+generate(user_msg, item_desc, context, bargain_count) string
}
class DefaultAgent {
-_call_llm(messages, *args) string
}
class ClassifyAgent {
+generate(**args) string
}
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L287)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L212)

#### 核心方法说明
- **`__init__`**: 接收三个核心依赖：大模型客户端（`client`）用于发起API调用，系统提示词（`system_prompt`）定义Agent的行为准则和角色，安全过滤器（`safety_filter`）用于对生成的回复进行合规性检查。
- **`generate`**: 模板方法，定义了生成回复的固定流程：首先调用`_build_messages`构建上下文，然后调用`_call_llm`获取大模型回复，最后通过`safety_filter`进行安全过滤。
- **`_build_messages`**: 构建发送给大模型的消息链。它将商品信息（`item_desc`）、格式化后的对话历史（`context`）和系统提示词（`self.system_prompt`）拼接在一条系统消息中，再添加用户的最新消息，形成完整的上下文。
- **`_call_llm`**: 封装了对大模型API的调用。它使用`self.client`发起请求，配置了模型名称、消息列表、温度（默认0.4）、最大生成长度（500 tokens）和top_p等参数。

### PriceAgent 分析

`PriceAgent`专门处理与价格相关的议价场景，通过动态调整生成参数来实现更灵活的议价策略。

#### 生成流程序列图
```mermaid
sequenceDiagram
participant User as 用户
participant PriceAgent as PriceAgent
participant LLM as 大模型
User->>PriceAgent : generate(user_msg, item_desc, context, bargain_count)
activate PriceAgent
PriceAgent->>PriceAgent : _calc_temperature(bargain_count)
PriceAgent->>PriceAgent : _build_messages(user_msg, item_desc, context)
PriceAgent->>PriceAgent : 在系统消息中注入<br/>▲当前议价轮次：{bargain_count}
PriceAgent->>LLM : 调用API (temperature=动态值)
deactivate PriceAgent
activate LLM
LLM-->>PriceAgent : 返回生成的回复
deactivate LLM
activate PriceAgent
PriceAgent->>PriceAgent : safety_filter(回复)
PriceAgent-->>User : 返回过滤后的回复
deactivate PriceAgent
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L224-L244)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L224-L244)

#### 核心特性
- **重写`generate`方法**: 与基类不同，`PriceAgent`的`generate`方法不直接调用`_call_llm`，而是直接构造API调用，以便更精细地控制参数。
- **动态温度策略**: 通过`_calc_temperature`方法，根据议价轮次（`bargain_count`）动态计算`temperature`值。计算公式为 `min(0.3 + bargain_count * 0.15, 0.9)`，这意味着随着议价次数增加，回复的随机性和创造性会逐渐提高，模拟出“越砍越狠”的议价氛围。
- **上下文注入**: 在构建消息时，会将当前的议价轮次信息（`▲当前议价轮次：{bargain_count}`）追加到系统消息中，让大模型明确知晓当前的议价阶段。

### TechAgent 分析

`TechAgent`用于处理技术参数、产品规格等专业咨询，其核心能力是利用外部知识增强。

#### 生成流程序列图
```mermaid
sequenceDiagram
participant User as 用户
participant TechAgent as TechAgent
participant LLM as 大模型
participant Search as 搜索服务
User->>TechAgent : generate(user_msg, item_desc, context, bargain_count)
activate TechAgent
TechAgent->>TechAgent : _build_messages(user_msg, item_desc, context)
TechAgent->>LLM : 调用API (enable_search=True)
deactivate TechAgent
activate LLM
LLM->>Search : 启用搜索，查找相关信息
activate Search
Search-->>LLM : 返回搜索结果
deactivate Search
LLM-->>TechAgent : 返回生成的回复
deactivate LLM
activate TechAgent
TechAgent->>TechAgent : safety_filter(回复)
TechAgent-->>User : 返回过滤后的回复
deactivate TechAgent
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L247-L270)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L247-L270)

#### 核心特性
- **启用搜索功能**: 在调用大模型API时，通过`extra_body={"enable_search": True}`参数，指示大模型在生成回复前先进行网络搜索，从而获取最新的、更全面的技术信息来辅助回答。
- **重写`generate`方法**: 与`PriceAgent`类似，`TechAgent`也重写了`generate`方法以插入`extra_body`参数。代码中注释掉的`_fetch_tech_specs`方法表明，未来可以集成数据库查询来获取更精确的产品规格。

### DefaultAgent 分析

`DefaultAgent`作为兜底的默认处理Agent，旨在生成更具多样性的回复。

#### 核心特性
- **重写`_call_llm`方法**: `DefaultAgent`没有重写`generate`，而是选择重写`_call_llm`。它通过`super()._call_llm(messages, temperature=0.7)`调用父类方法，并将`temperature`从默认的0.4提高到0.7。更高的温度值意味着生成的回复将更具随机性和创造性，避免默认回复过于死板和重复。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L281-L287)

### ClassifyAgent 分析

`ClassifyAgent`是一个特殊用途的Agent，专用于意图识别。

#### 核心特性
- **直接调用父类**: 其`generate`方法的实现非常简洁，仅仅是调用`super().generate(**args)`并返回结果。这表明它完全依赖其系统提示词（`classify_prompt`）来完成意图分类任务，自身不添加任何额外逻辑。
- **工厂模式集成**: `ClassifyAgent`在`XianyuReplyBot`的`_init_agents`方法中被创建，并被注入到`IntentRouter`中，作为“大模型兜底”策略的执行者，当基于规则的匹配都失败时，由它来最终确定用户意图。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L273-L278)

## 依赖分析

Agent体系的依赖关系清晰且低耦合。

```mermaid
graph TD
XianyuReplyBot --> IntentRouter
XianyuReplyBot --> BaseAgent
IntentRouter --> ClassifyAgent
BaseAgent --> OpenAI
BaseAgent --> SafetyFilter
PriceAgent --> BaseAgent
TechAgent --> BaseAgent
DefaultAgent --> BaseAgent
ClassifyAgent --> BaseAgent
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py)

## 性能考虑

- **API调用开销**: 每次`generate`调用都会产生一次大模型API请求，这是主要的性能瓶颈。`max_tokens`设置为500，在保证回复长度的同时也控制了成本。
- **规则路由效率**: `IntentRouter`优先使用关键词和正则表达式进行快速匹配，只有在规则不匹配时才调用`ClassifyAgent`进行大模型分类，这种分层策略有效减少了昂贵的API调用次数。
- **提示词加载**: `_init_system_prompts`方法在初始化时一次性从文件加载所有提示词，避免了每次回复都读取文件的I/O开销。

## 故障排除指南

### 常见问题与解决方案

| 问题现象 | 可能原因 | 解决方案 |
| :--- | :--- | :--- |
| 回复内容偏离预期，或过于简单 | 系统提示词（prompt）内容不准确或不完整 | 检查`prompts/`目录下的对应`.txt`文件（如`price_prompt.txt`），确保提示词清晰地定义了Agent的角色、任务和输出格式要求。 |
| 议价Agent的回复没有体现议价轮次 | `bargain_count`参数未正确传递 | 确保对话历史（`context`）中包含由系统消息记录的“议价次数”信息，`XianyuReplyBot._extract_bargain_count`方法依赖此信息。 |
| 技术咨询Agent无法获取最新信息 | 搜索功能未启用或失败 | 检查`TechAgent.generate`方法中`extra_body={"enable_search": True}`参数是否生效，并确认大模型API支持该功能。 |
| 默认回复过于重复 | 生成温度（temperature）过低 | `DefaultAgent`已将温度设为0.7，若仍觉重复，可尝试在`_call_llm`中进一步提高该值，但需注意可能引入不连贯的回复。 |
| 提示词文件加载失败 | 文件路径错误或文件不存在 | 确认`prompts/`目录下存在正确的`.txt`文件（注意是`.txt`而非`.txt_example`），并检查`_init_system_prompts`方法中的文件路径拼接逻辑。 |

### 优化建议

- **调整`max_tokens`**: 如果发现回复过长或过短，可以在`_call_llm`方法中调整`max_tokens`参数。例如，对于简短的议价回复，可将其降低至200-300以节省成本和时间。
- **提示词迭代**: 定期根据实际回复效果优化`prompts/`目录下的提示词文件，这是提升Agent表现最直接有效的方式。
- **安全过滤器扩展**: `_safe_filter`目前仅基于关键词黑名单，可考虑引入更复杂的NLP模型进行语义层面的安全检测。

## 结论

本文档详细解析了基于`BaseAgent`的Agent体系。该设计通过继承和多态实现了功能的灵活扩展，同时通过模板方法模式保证了核心流程的一致性。`XianyuReplyBot`通过工厂模式优雅地管理了这些Agent，并结合规则路由与大模型兜底，实现了高效、智能的意图识别与回复生成。该体系结构清晰，易于维护和扩展，为构建复杂的自动化对话系统提供了坚实的基础。