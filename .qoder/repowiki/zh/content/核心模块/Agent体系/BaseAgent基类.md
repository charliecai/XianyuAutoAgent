# BaseAgent基类

<cite>
**Referenced Files in This Document**   
- [XianyuAgent.py](file://XianyuAgent.py)
- [main.py](file://main.py)
- [prompts/classify_prompt.txt](file://prompts/classify_prompt.txt)
- [prompts/default_prompt.txt](file://prompts/default_prompt.txt)
- [prompts/price_prompt.txt](file://prompts/price_prompt.txt)
- [prompts/tech_prompt.txt](file://prompts/tech_prompt.txt)
</cite>

## Table of Contents
1. [核心职责与设计模式](#核心职责与设计模式)
2. [依赖注入与初始化](#依赖注入与初始化)
3. [模板方法模式实现](#模板方法模式实现)
4. [上下文构建机制](#上下文构建机制)
5. [大模型调用封装](#大模型调用封装)
6. [实例化与工厂模式集成](#实例化与工厂模式集成)
7. [常见问题排查指南](#常见问题排查指南)

## 核心职责与设计模式

BaseAgent基类作为闲鱼自动回复系统中所有Agent的抽象基类，承担着定义通用行为和共享逻辑的核心职责。它采用模板方法设计模式，为子类提供了一个固定的回复生成流程框架，同时允许子类在特定环节进行定制化扩展。该基类通过依赖注入的方式接收关键组件，实现了高内聚、低耦合的设计原则，确保了系统的可维护性和可扩展性。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)

## 依赖注入与初始化

BaseAgent的`__init__`方法通过依赖注入模式接收三个关键依赖：大模型客户端（client）、系统提示词（system_prompt）和安全过滤器（safety_filter）。这种设计将依赖关系的创建与使用分离，提高了代码的灵活性和可测试性。大模型客户端用于与OpenAI兼容的API进行通信；系统提示词定义了Agent的行为准则和角色设定；安全过滤器则用于拦截包含敏感信息的回复，确保沟通符合平台规范。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L194-L197)

## 模板方法模式实现

```mermaid
sequenceDiagram
participant User as "用户消息"
participant BaseAgent as "BaseAgent"
participant LLM as "大模型"
participant Filter as "安全过滤器"
User->>BaseAgent : generate(user_msg, item_desc, context)
BaseAgent->>BaseAgent : _build_messages()
BaseAgent->>LLM : _call_llm(messages)
LLM-->>BaseAgent : 原始回复
BaseAgent->>Filter : safety_filter(response)
Filter-->>BaseAgent : 安全回复
BaseAgent-->>User : 返回最终回复
Note over BaseAgent,Filter : 模板方法流程
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L199-L203)

`generate`方法是BaseAgent的核心模板方法，它定义了一个不可变的回复生成流程。该流程首先调用`_build_messages`方法构建完整的上下文消息链，然后通过`_call_llm`方法封装对大模型API的调用，最后将原始回复传递给`safety_filter`进行内容安全检查，输出最终的合规回复。子类可以通过重写`_build_messages`或`_call_llm`来改变流程的特定环节，而无需修改主流程。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L199-L203)

## 上下文构建机制

```mermaid
flowchart TD
Start([开始]) --> BuildSystem["构建系统消息"]
BuildSystem --> Format["格式化内容"]
Format --> Concat["拼接内容"]
Concat --> Return["返回消息列表"]
subgraph Format
A["商品信息: item_desc"] --> B["对话历史: context"]
B --> C["系统提示: system_prompt"]
end
Concat --> D["{role: 'system', content: '【商品信息】...'}"]
Concat --> E["{role: 'user', content: user_msg}"]
Return --> End([结束])
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L205-L210)

`_build_messages`方法负责将商品描述（item_desc）、格式化后的对话历史（context）和系统提示词（system_prompt）整合成一个有效的提示工程结构。它创建一个包含两条消息的列表：第一条是角色为"system"的系统消息，其内容由商品信息、对话历史和系统提示词三部分拼接而成，为大模型提供完整的上下文；第二条是角色为"user"的用户消息，直接包含用户的最新输入。这种结构确保了大模型在生成回复时能够充分理解当前的对话场景。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L205-L210)

## 大模型调用封装

`_call_llm`方法封装了对OpenAI兼容API的具体调用细节。它使用`self.client.chat.completions.create`方法发起请求，并配置了以下关键参数：`model`参数从环境变量`MODEL_NAME`中读取，默认值为"qwen-max"，指定了所使用的大模型；`temperature`参数默认为0.4，控制生成文本的随机性，较低的值使回复更确定和集中；`max_tokens`参数设置为500，限制了生成回复的最大长度，防止响应过长；`top_p`参数为0.8，采用核采样（nucleus sampling）策略，仅考虑累积概率达到80%的最高概率词汇。这些参数的合理配置保证了回复的质量和稳定性。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L212-L221)

## 实例化与工厂模式集成

```mermaid
classDiagram
class XianyuReplyBot {
+client OpenAI
+agents Dict[str, BaseAgent]
+router IntentRouter
+_init_agents() void
+_init_system_prompts() void
+generate_reply() str
}
class BaseAgent {
+client OpenAI
+system_prompt str
+safety_filter function
+generate() str
+_build_messages() List[Dict]
+_call_llm() str
}
class PriceAgent {
+generate() str
+_calc_temperature() float
}
class TechAgent {
+generate() str
}
class ClassifyAgent {
+generate() str
}
class DefaultAgent {
+_call_llm() str
}
XianyuReplyBot --> BaseAgent : "工厂创建"
BaseAgent <|-- PriceAgent
BaseAgent <|-- TechAgent
BaseAgent <|-- ClassifyAgent
BaseAgent <|-- DefaultAgent
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)
- [XianyuAgent.py](file://XianyuAgent.py#L50-L80)

BaseAgent的实例化过程与工厂模式紧密集成。在`XianyuReplyBot`的`_init_agents`方法中，通过一个字典工厂批量创建了不同领域的Agent实例，如`PriceAgent`、`TechAgent`等。每个实例化调用都传入了从文件加载的专用系统提示词（如`price_prompt.txt`）、共享的大模型客户端和安全过滤器。这种模式实现了Agent的集中化管理和动态配置，使得添加新的Agent类型变得简单而统一。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L50-L80)
- [main.py](file://main.py#L608-L626)

## 常见问题排查指南

1.  **系统提示词加载失败**：如果`_init_system_prompts`方法在加载`prompts/*.txt`文件时抛出异常，会导致`system_prompt`为空，进而引发`generate`方法中的空值异常。请确保`prompts`目录下存在对应名称的`.txt`文件，并检查文件路径和读取权限。
2.  **回复被截断**：当生成的回复内容超过`max_tokens=500`的限制时，回复会被截断。如果业务场景需要更长的回复，可以在子类中重写`_call_llm`方法，适当增加`max_tokens`的值，但需注意这可能会增加API调用成本和响应延迟。
3.  **安全过滤器误拦截**：安全过滤器会拦截包含"微信"、"QQ"等关键词的回复。如果合法的回复被误拦截，可以检查`_safe_filter`方法中的`blocked_phrases`列表，并根据实际需求进行调整。
4.  **大模型调用超时或失败**：检查环境变量`API_KEY`和`MODEL_BASE_URL`是否正确配置，确保网络可以访问指定的模型服务端点。