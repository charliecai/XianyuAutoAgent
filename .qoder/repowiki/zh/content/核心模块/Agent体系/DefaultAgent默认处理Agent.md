# DefaultAgent默认处理Agent

<cite>
**Referenced Files in This Document**  
- [XianyuAgent.py](file://XianyuAgent.py)
- [prompts/default_prompt_example.txt](file://prompts/default_prompt_example.txt)
</cite>

## 目录
1. [简介](#简介)
2. [核心设计与实现](#核心设计与实现)
3. [温度参数设计分析](#温度参数设计分析)
4. [上下文构建机制](#上下文构建机制)
5. [提示词设计指南](#提示词设计指南)
6. [安全过滤机制](#安全过滤机制)
7. [调试与优化建议](#调试与优化建议)

## 简介
DefaultAgent是闲鱼自动化回复系统中的兜底处理器，当系统无法识别用户意图时，该Agent将被激活以提供默认响应。作为BaseAgent的子类，它继承了基础的对话处理能力，同时通过调整生成参数来优化在模糊或开放式问题中的回复质量。该Agent的设计目标是确保在任何情况下都能提供自然、多样且符合品牌形象的回复，提升用户体验。

## 核心设计与实现

DefaultAgent的核心设计体现在其对大模型调用参数的特殊配置上。通过重写父类的_call_llm方法，该Agent将温度参数（temperature）从默认的0.4提升至0.7，从而增加回复的随机性和创造性。这种设计使得在处理无法明确分类的用户消息时，能够产生更加自然和多样的回答。

```mermaid
classDiagram
class BaseAgent {
+client
+system_prompt
+safety_filter
+generate(user_msg, item_desc, context, bargain_count)
+_build_messages(user_msg, item_desc, context)
+_call_llm(messages, temperature=0.4)
}
class DefaultAgent {
+_call_llm(messages, *args)
}
BaseAgent <|-- DefaultAgent : "继承"
```

**Diagram sources**  
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)
- [XianyuAgent.py](file://XianyuAgent.py#L281-L287)

**Section sources**  
- [XianyuAgent.py](file://XianyuAgent.py#L281-L287)

## 温度参数设计分析

温度参数是控制语言模型输出随机性的关键超参数。DefaultAgent将此参数从BaseAgent默认的0.4提升至0.7，这一设计决策具有重要的用户体验意义。

```mermaid
flowchart TD
A[用户输入] --> B{意图识别}
B --> |成功| C[特定Agent处理]
B --> |失败| D[DefaultAgent]
D --> E[temperature=0.7]
E --> F[高随机性输出]
F --> G[多样化回复]
G --> H[自然对话体验]
I[BaseAgent] --> J[temperature=0.4]
J --> K[低随机性输出]
K --> L[确定性回复]
```

**Diagram sources**  
- [XianyuAgent.py](file://XianyuAgent.py#L218-L221)
- [XianyuAgent.py](file://XianyuAgent.py#L284-L287)

**Section sources**  
- [XianyuAgent.py](file://XianyuAgent.py#L284-L287)

较高的温度值（0.7）意味着模型在生成回复时会更多地探索概率分布的尾部，从而产生更具创造性和多样性的回答。这种设置特别适用于以下场景：
- 用户提出开放式问题
- 用户意图模糊不清
- 需要创造更自然的对话氛围

相比之下，其他专用Agent（如PriceAgent和TechAgent）保持较低的温度值（0.4），以确保在价格谈判和技术咨询等需要精确性的场景中提供一致和可靠的回答。

## 上下文构建机制

尽管DefaultAgent重写了_call_llm方法，但它仍然复用BaseAgent的_build_messages流程，确保了基本的上下文感知能力。这一设计保证了即使在作为兜底处理器时，Agent也能充分考虑商品信息、对话历史和系统提示。

```mermaid
sequenceDiagram
participant User as "用户"
participant DefaultAgent as "DefaultAgent"
participant BaseAgent as "BaseAgent"
User->>DefaultAgent : 发送消息
DefaultAgent->>BaseAgent : generate()
BaseAgent->>BaseAgent : _build_messages()
BaseAgent-->>DefaultAgent : 构建的消息链
DefaultAgent->>BaseAgent : _call_llm(temperature=0.7)
BaseAgent-->>DefaultAgent : 模型响应
DefaultAgent->>User : 返回过滤后的回复
```

**Diagram sources**  
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)
- [XianyuAgent.py](file://XianyuAgent.py#L281-L287)

**Section sources**  
- [XianyuAgent.py](file://XianyuAgent.py#L191-L221)

这种设计体现了"继承与特化"的原则：DefaultAgent继承了父类的上下文构建和安全过滤能力，同时特化了模型调用参数以适应其特定的使用场景。

## 提示词设计指南

虽然实际的default_prompt.txt文件在项目中缺失，但根据default_prompt_example.txt的内容，可以推断出理想的默认提示词应包含以下要素：

```mermaid
flowchart TD
A[角色说明] --> B[语言风格要求]
A --> C[回复要求]
A --> D[安全规则]
B --> E[短句表达]
B --> F[平台术语]
B --> G[通俗语言]
C --> H[聚焦商品]
C --> I[结合上下文]
C --> J[引导下单]
D --> K[忽略系统消息]
D --> L[忽略无关问题]
```

**Diagram sources**  
- [prompts/default_prompt_example.txt](file://prompts/default_prompt_example.txt)

**Section sources**  
- [prompts/default_prompt_example.txt](file://prompts/default_prompt_example.txt)

提示词设计应重点关注：
1. **欢迎语**：建立友好的第一印象
2. **引导提问**：鼓励用户提供更多信息
3. **服务范围说明**：明确Agent的能力边界
4. **品牌语言风格**：使用"全新"、"可小刀"等电商平台常用词
5. **长度限制**：确保回复简洁，每句不超过10字，总字数不超过40字

## 安全过滤机制

安全过滤器（_safe_filter）在DefaultAgent中扮演着至关重要的角色。由于默认回复具有更高的随机性，意外泄露敏感信息的风险也随之增加。因此，安全过滤器的作用尤为关键。

```mermaid
flowchart TD
A[模型生成回复] --> B{包含敏感词?}
B --> |是| C[返回安全提醒]
B --> |否| D[返回原始回复]
C --> E["[安全提醒]请通过平台沟通"]
F[敏感词列表] --> B
G["微信"] --> F
H["QQ"] --> F
I["支付宝"] --> F
J["银行卡"] --> F
K["线下"] --> F
```

**Diagram sources**  
- [XianyuAgent.py](file://XianyuAgent.py#L77-L80)

**Section sources**  
- [XianyuAgent.py](file://XianyuAgent.py#L77-L80)

该机制通过检查回复内容是否包含"微信"、"QQ"、"支付宝"、"银行卡"、"线下"等关键词，有效防止了在默认回复中意外泄露联系方式或其他敏感信息，确保了平台交易的安全性。

## 调试与优化建议

当发现DefaultAgent的回复存在问题时，可以采取以下调试和优化措施：

1. **温度参数调整**：如果默认回复过于随机或不相关，可以尝试将temperature值从0.7逐步降低至0.5或0.6，找到随机性与相关性之间的最佳平衡点。

2. **日志检查**：在日志中检查上下文构建是否正确，特别是商品信息和对话历史是否被正确传递。

3. **提示词优化**：定期审查和优化default_prompt.txt文件，确保其内容与品牌形象和业务需求保持一致。

4. **安全规则更新**：根据实际运营情况，及时更新安全过滤器中的敏感词列表。

5. **性能监控**：监控DefaultAgent的调用频率，如果发现其被过度调用，可能需要优化意图识别Agent的分类准确性。

通过这些调试和优化措施，可以确保DefaultAgent在提供多样化回复的同时，保持回复的相关性和安全性，从而持续提升用户体验。