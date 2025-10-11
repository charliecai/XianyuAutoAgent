# PriceAgent议价处理Agent

<cite>
**本文档引用文件**  
- [XianyuAgent.py](file://XianyuAgent.py)
- [context_manager.py](file://context_manager.py)
- [prompts/price_prompt_example.txt](file://prompts/price_prompt_example.txt)
</cite>

## 目录
1. [简介](#简介)
2. [核心功能分析](#核心功能分析)
3. [数据流分析](#数据流分析)
4. [动态温度策略](#动态温度策略)
5. [提示词配置指导](#提示词配置指导)
6. [性能优化建议](#性能优化建议)
7. [常见故障排查](#常见故障排查)
8. [结论](#结论)

## 简介
PriceAgent是闲鱼自动回复系统中的议价处理专用Agent，继承自BaseAgent基类。该Agent专门用于处理买家的价格协商请求，通过动态调整大模型生成参数来实现智能化议价策略。其核心设计理念是根据议价进程的深入程度，逐步提升回复的创造性和灵活性，从而在保持交易底线的同时提高成交率。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L224-L244)

## 核心功能分析

### 继承与重写机制
PriceAgent作为BaseAgent的子类，通过重写generate方法实现了针对议价场景的特殊处理逻辑。在父类提供的基础消息构建功能之上，PriceAgent增加了对议价轮次的感知能力。

```mermaid
classDiagram
class BaseAgent {
+client
+system_prompt
+safety_filter
+generate(user_msg, item_desc, context, bargain_count)
+_build_messages(user_msg, item_desc, context)
+_call_llm(messages, temperature)
}
class PriceAgent {
+generate(user_msg, item_desc, context, bargain_count)
+_calc_temperature(bargain_count)
}
PriceAgent --|> BaseAgent : 继承
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)
- [XianyuAgent.py](file://XianyuAgent.py#L224-L244)

### 议价轮次信息注入
PriceAgent的generate方法在构建消息链后，会向系统提示词动态注入'▲当前议价轮次：{bargain_count}'信息。这一设计使得大模型能够明确感知当前的议价进程，从而做出符合谈判阶段的合理回应。

```mermaid
sequenceDiagram
participant XianyuReplyBot
participant PriceAgent
participant LLM
XianyuReplyBot->>PriceAgent : generate(user_msg, item_desc, context, bargain_count)
PriceAgent->>PriceAgent : _build_messages()
PriceAgent->>PriceAgent : messages[0]['content'] += f"\\n▲当前议价轮次：{bargain_count}"
PriceAgent->>PriceAgent : _calc_temperature(bargain_count)
PriceAgent->>LLM : 调用大模型(temperature=dynamic_temp)
LLM-->>PriceAgent : 返回生成结果
PriceAgent-->>XianyuReplyBot : 返回安全过滤后的回复
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L227-L240)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L227-L240)

## 数据流分析

### 议价次数参数传递路径
bargain_count参数从ChatContextManager提取，经XianyuReplyBot传递到PriceAgent的完整数据流如下：

```mermaid
flowchart TD
A[ChatContextManager] --> |get_context_by_chat| B[XianyuReplyBot]
B --> |format_history| C[对话历史]
C --> |_extract_bargain_count| D[bargain_count]
D --> |generate_reply| E[PriceAgent.generate]
E --> |bargain_count参数| F[_calc_temperature]
subgraph "数据源"
A
end
subgraph "处理层"
B
E
end
subgraph "决策层"
F
end
```

**Diagram sources**
- [context_manager.py](file://context_manager.py#L211-L251)
- [XianyuAgent.py](file://XianyuAgent.py#L70-L106)
- [XianyuAgent.py](file://XianyuAgent.py#L108-L128)

### 上下文一致性维护
PriceAgent通过XianyuReplyBot中的_last_intent字段维持议价上下文的一致性。当系统识别到价格相关意图时，会将当前意图保存在last_intent中，确保后续连续的议价对话由PriceAgent处理，避免因意图漂移导致的回复不一致问题。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L70-L106)

## 动态温度策略

### _calc_temperature方法实现
PriceAgent实现了创新的动态温度调节策略，通过_calc_temperature方法根据议价轮次动态调整大模型的temperature参数：

```mermaid
flowchart TD
Start([开始]) --> Input["输入bargain_count"]
Input --> Calc["计算温度值 = 0.3 + bargain_count * 0.15"]
Calc --> Limit["应用上限限制min(..., 0.9)"]
Limit --> Output["输出动态温度"]
Output --> End([结束])
style Start fill:#f9f,stroke:#333
style End fill:#f9f,stroke:#333
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L242-L244)

### 设计理念分析
该动态温度策略体现了渐进式谈判的设计思想：
- **基础温度0.3**：保证初期回复的稳定性和专业性，避免过度让步
- **每轮增加0.15**：随着议价深入，逐步提高回复的创造性和灵活性
- **上限0.9**：防止温度过高导致回复过于随意或失去控制

这种设计使得Agent在谈判初期保持谨慎和专业，随着谈判的深入逐渐展现出更大的灵活性和创造性，模拟了真实销售人员的谈判策略演变过程。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L242-L244)

## 提示词配置指导

### price_prompt.txt配置要求
prompts目录下的price_prompt.txt提示词文件必须包含对议价轮次变量的支持，建议配置结构如下：

```mermaid
erDiagram
PRICE_PROMPT {
string 角色说明
string 核心策略
string 议价技巧
string 语言风格
string 注意事项
string 回答逻辑
string 语言风格要求
string 系统变量
}
PRICE_PROMPT ||--o{ SYSTEM_VARIABLE : 包含
SYSTEM_VARIABLE {
string ▲当前议价轮次
string ▲无需回答
}
```

**Diagram sources**
- [prompts/price_prompt_example.txt](file://prompts/price_prompt_example.txt)

关键配置要点：
1. 必须包含"▲当前议价轮次：{bargain_count}"变量声明
2. 提示词中应明确指导模型根据议价轮次调整策略
3. 需要定义不同议价阶段的应对策略
4. 应包含对系统自动消息的过滤规则

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L29-L57)
- [prompts/price_prompt_example.txt](file://prompts/price_prompt_example.txt)

## 性能优化建议

### 温度增长系数调整
根据实际业务场景的议价频率，建议对温度增长系数进行优化：
- **高频议价场景**：可将增长系数从0.15调整为0.10，避免过快达到温度上限
- **低频议价场景**：可将增长系数从0.15调整为0.20，加快策略演变速度
- **保守策略**：保持0.15系数，适用于高价值商品交易

### 缓存优化建议
考虑在XianyuReplyBot层面对频繁访问的提示词进行内存缓存，减少文件I/O操作，提高响应速度。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L29-L57)

## 常见故障排查

### 议价次数统计错误
常见故障场景：议价次数统计错误导致温度异常升高或降低。

排查方法：
1. 检查ChatContextManager的get_context_by_chat方法是否正确添加了议价次数系统消息
2. 验证_increment_bargain_count_by_chat方法是否在适当时机被调用
3. 通过日志debug '议价次数' system message的生成和提取过程

```mermaid
flowchart LR
A[用户发送议价消息] --> B[XianyuReplyBot.detect]
B --> C{是否价格意图?}
C --> |是| D[increment_bargain_count_by_chat]
C --> |否| E[不增加计数]
D --> F[get_context_by_chat添加system message]
F --> G[_extract_bargain_count提取计数]
G --> H[PriceAgent使用bargain_count]
```

**Diagram sources**
- [context_manager.py](file://context_manager.py#L253-L281)
- [XianyuAgent.py](file://XianyuAgent.py#L108-L128)

### 日志排查要点
- 检查"议价次数: {count}"系统消息是否正确生成
- 验证bargain_count参数在generate_reply中的传递过程
- 监控_calc_temperature方法的输入输出值

**Section sources**
- [context_manager.py](file://context_manager.py#L211-L251)
- [XianyuAgent.py](file://XianyuAgent.py#L108-L128)

## 结论
PriceAgent通过继承BaseAgent并重写generate方法，实现了针对议价场景的智能化处理。其核心创新在于动态温度策略和议价轮次感知机制，使得大模型能够根据谈判进程调整回复风格。从ChatContextManager到XianyuReplyBot再到PriceAgent的数据流设计合理，确保了议价上下文的一致性和完整性。通过合理的提示词配置和性能优化，该Agent能够在保持交易底线的同时提高成交率，是闲鱼自动回复系统中的关键组件。