# TechAgent技术咨询Agent

<cite>
**Referenced Files in This Document**   
- [XianyuAgent.py](file://XianyuAgent.py)
- [prompts/tech_prompt_example.txt](file://prompts/tech_prompt_example.txt)
</cite>

## 目录
1. [技术咨询Agent概述](#技术咨询agent概述)
2. [外部知识检索机制](#外部知识检索机制)
3. [意图路由策略](#意图路由策略)
4. [提示词设计最佳实践](#提示词设计最佳实践)
5. [扩展潜力与未来集成](#扩展潜力与未来集成)
6. [配置与性能考量](#配置与性能考量)

## 技术咨询Agent概述

TechAgent是专为处理技术参数咨询类问题而设计的智能代理，继承自BaseAgent基类。该Agent通过专门的提示词和增强功能，为用户提供专业、准确的产品技术参数解答。其核心职责是将复杂的技术规格转化为用户易于理解的日常语言，并结合商品信息和对话历史提供针对性的建议。

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L247-L270)

## 外部知识检索机制

TechAgent的核心优势在于其能够激活外部知识检索能力，以弥补大语言模型静态知识库的局限性。当用户咨询商品技术规格、型号对比等需要最新或专业数据的问题时，这一机制至关重要。

该功能通过在调用大模型API时设置`extra_body`参数来实现。具体而言，在`generate`方法中，向API请求体注入`{"enable_search": True}`，从而激活搜索功能。这使得模型在生成回复前，能够自动检索最新的外部信息，确保回复的准确性和时效性。

```mermaid
sequenceDiagram
participant 用户
participant TechAgent
participant 大模型
participant 搜索服务
用户->>TechAgent : 提出技术参数问题
TechAgent->>TechAgent : 构建消息链
TechAgent->>大模型 : 发送请求(enable_search=True)
大模型->>搜索服务 : 触发外部知识检索
搜索服务-->>大模型 : 返回相关知识
大模型->>TechAgent : 生成增强回复
TechAgent->>用户 : 返回准确解答
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L249-L265)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L249-L265)

## 意图路由策略

TechAgent由IntentRouter根据预设规则优先路由。该路由策略采用三级判定机制，确保技术类问题能够被准确识别和处理。

路由规则基于关键词和正则表达式模式进行匹配：
- **关键词匹配**：包含“参数”、“规格”、“型号”、“连接”、“对比”等词汇时，优先判定为技术类问题。
- **正则模式匹配**：匹配“和.+比”等用于产品对比的句式结构。

这种优先级设计确保了技术咨询类问题能够被及时捕获，即使在复杂的对话场景中也能准确路由到TechAgent进行处理。

```mermaid
flowchart TD
Start([用户输入]) --> CleanText["清理文本\n移除非中文字符"]
CleanText --> CheckTechKeywords["检查技术关键词\n参数, 规格, 型号..."]
CheckTechKeywords --> TechMatch{"匹配成功?"}
TechMatch --> |是| RouteToTech["路由至TechAgent"]
TechMatch --> |否| CheckTechPattern["检查技术正则\n和.+比"]
CheckTechPattern --> TechPatternMatch{"匹配成功?"}
TechPatternMatch --> |是| RouteToTech
TechPatternMatch --> |否| CheckPrice["检查价格类关键词"]
CheckPrice --> PriceMatch{"匹配成功?"}
PriceMatch --> |是| RouteToPrice["路由至PriceAgent"]
PriceMatch --> |否| Fallback["大模型兜底分类"]
Fallback --> RouteToDefault["路由至DefaultAgent"]
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L138-L188)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L138-L188)

## 提示词设计最佳实践

TechAgent的行为由其专用提示词（`tech_prompt.txt`）定义。`prompts/tech_prompt_example.txt`文件提供了设计此类提示词的最佳实践范例。

该提示词设计强调以下原则：
1. **角色定义**：明确Agent作为“资深产品技术专家”的身份，确保回复的专业性。
2. **参数解读**：要求将专业技术参数转化为日常用语，使用场景化描述帮助用户理解。
3. **产品对比**：指导Agent客观分析不同产品的优缺点，并针对不同使用场景给出建议。
4. **简洁表达**：限制回复长度（≤40字），确保信息传达清晰高效。
5. **知识引用**：隐含要求引用可靠知识源，避免过度承诺或使用未经证实的数据。

**Section sources**
- [prompts/tech_prompt_example.txt](file://prompts/tech_prompt_example.txt#L0-L16)

## 扩展潜力与未来集成

TechAgent的设计预留了强大的扩展潜力。代码中注释掉的`_fetch_tech_specs`方法代表了未来集成内部数据源的可能性。

该方法的原始设计意图是连接内部数据库或产品知识库，实现精准技术参数的实时注入。通过取消注释并实现该方法，TechAgent可以：
- 直接查询内部产品数据库，获取最准确的技术规格。
- 动态注入商品的详细参数，如功率、接口类型、频响范围等。
- 实现与企业内部系统的深度集成，形成闭环的知识管理体系。

这种设计模式体现了从外部搜索到内部知识库的演进路径，为系统未来的智能化升级提供了清晰的技术路线。

```mermaid
classDiagram
class TechAgent {
+generate(user_msg, item_desc, context)
-_build_messages(user_msg, item_desc, context)
-_fetch_tech_specs() str
}
class BaseAgent {
+generate(user_msg, item_desc, context)
+_build_messages(user_msg, item_desc, context)
+_call_llm(messages)
}
TechAgent --|> BaseAgent : 继承
Note over TechAgent#_fetch_tech_specs : 方法被注释<br/>代表未来扩展潜力<br/>可连接内部数据库
```

**Diagram sources**
- [XianyuAgent.py](file://XianyuAgent.py#L272-L278)

**Section sources**
- [XianyuAgent.py](file://XianyuAgent.py#L272-L278)

## 配置与性能考量

启用TechAgent的搜索功能需要正确的API配置。系统通过环境变量`API_KEY`和`MODEL_BASE_URL`进行配置，确保能够访问支持搜索功能的大模型服务。

**启用搜索功能的必要条件**：
- 确保API密钥具有搜索功能的访问权限。
- 配置正确的模型基础URL，指向支持`extra_body`参数的API端点。
- 确认账户有足够的配额来支持频繁的搜索请求。

**性能影响**：
- **响应延迟增加**：由于需要执行外部搜索，TechAgent的响应时间会比普通Agent更长。
- **成本考量**：搜索功能可能会产生额外的API调用费用，需监控使用量。
- **可靠性依赖**：回复质量部分依赖于外部搜索服务的可用性和准确性。

系统通过`XianyuReplyBot`主类统一管理这些配置，并在初始化时加载所有Agent，确保TechAgent能够正常工作。