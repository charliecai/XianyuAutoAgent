# 闲鱼API客户端

<cite>
**Referenced Files in This Document**   
- [XianyuApis.py](file://XianyuApis.py)
- [utils/xianyu_utils.py](file://utils/xianyu_utils.py)
- [.env.example](file://.env.example)
</cite>

## 目录
1. [简介](#简介)
2. [核心功能](#核心功能)
3. [请求签名机制](#请求签名机制)
4. [Cookie管理策略](#cookie管理策略)
5. [错误重试与恢复机制](#错误重试与恢复机制)
6. [API调用流程](#api调用流程)
7. [客户端稳定性保障](#客户端稳定性保障)

## 简介
`XianyuApis`类是XianyuAutoAgent项目中用于封装闲鱼RESTful API调用的核心组件。该客户端为上层应用提供了稳定、可靠的API访问能力，通过封装复杂的认证、签名和错误处理逻辑，简化了对闲鱼平台的交互。客户端实现了对登录状态检查、WebSocket连接Token获取和商品详情查询等关键API的封装，确保了在各种网络和认证异常情况下的鲁棒性。

## 核心功能

`XianyuApis`类提供了三个主要的API调用方法，分别用于不同的业务场景：

### 登录状态检查 (hasLogin)
该方法通过调用闲鱼的`hasLogin.do`接口来验证当前会话的登录状态。它会自动从会话的Cookie中提取必要的认证信息（如`unb`、`XSRF-TOKEN`等），并构造包含完整用户上下文的请求体。方法实现了递归重试机制，在请求失败时会自动重试，最多尝试2次。成功验证后，会自动清理重复的Cookie并更新环境配置文件。

### 获取WebSocket连接Token (get_token)
此方法用于获取建立WebSocket连接所需的Token。它需要传入设备ID作为参数，该ID通常由上层应用生成。方法会使用当前会话的`_m_h5_tk` Cookie值生成请求签名，并向指定的API端点发起POST请求。当获取Token失败时，客户端会尝试通过`hasLogin`方法重新验证登录状态，并在重新登录成功后再次尝试获取Token。

### 获取商品详情 (get_item_info)
该方法用于查询指定商品的详细信息。通过传入商品ID，客户端会构造相应的请求参数和数据体，并生成有效的签名。与`get_token`方法类似，它也实现了自动重试机制，最多尝试3次。该方法能够处理因Token过期或网络问题导致的API调用失败，并在必要时触发Cookie清理和重试流程。

**Section sources**
- [XianyuApis.py](file://XianyuApis.py#L88-L137)
- [XianyuApis.py](file://XianyuApis.py#L139-L201)
- [XianyuApis.py](file://XianyuApis.py#L203-L265)

## 请求签名机制

闲鱼API要求所有请求都必须包含有效的签名以验证请求的合法性。`XianyuApis`客户端通过调用`utils/xianyu_utils.py`模块中的`generate_sign`函数来生成签名。

```mermaid
flowchart TD
A["获取当前时间戳(t)"] --> B["从Cookie中提取Token"]
B --> C["获取请求数据(data)"]
C --> D["构造消息字符串\nmsg = token&t&appKey&data"]
D --> E["使用MD5算法生成哈希值"]
E --> F["返回16进制格式的签名"]
```

**Diagram sources**
- [utils/xianyu_utils.py](file://utils/xianyu_utils.py#L60-L68)
- [XianyuApis.py](file://XianyuApis.py#L165-L168)

**Section sources**
- [utils/xianyu_utils.py](file://utils/xianyu_utils.py#L60-L68)

## Cookie管理策略

为了确保会话的稳定性和安全性，`XianyuApis`客户端实现了一套完整的Cookie管理策略，包括重复Cookie清理和环境文件自动更新。

### 重复Cookie清理
客户端通过`clear_duplicate_cookies`方法来清理会话中重复的Cookie。该方法会创建一个新的`CookieJar`，并按照Cookie列表的逆序遍历（确保保留最新的值），只将首次出现的Cookie名称添加到新的Jar中。这可以有效避免因Cookie重复导致的认证问题。

### .env文件自动更新
在每次成功进行登录状态检查或清理Cookie后，客户端会自动调用`update_env_cookies`方法更新项目根目录下的`.env`文件。该方法会读取当前会话的所有Cookie，将其格式化为字符串，并使用正则表达式替换`.env`文件中`COOKIES_STR`配置项的值。这一机制确保了认证状态的持久化，即使程序重启也能恢复有效的会话。

```mermaid
sequenceDiagram
participant Client as XianyuApis
participant Cookie as CookieJar
participant Env as .env文件
Client->>Cookie : 获取所有Cookie
Cookie-->>Client : 返回Cookie列表
Client->>Client : 按名称去重，保留最新值
Client->>Client : 构造Cookie字符串
Client->>Env : 读取.env文件内容
Env-->>Client : 返回文件内容
Client->>Client : 使用正则替换COOKIES_STR
Client->>Env : 写回更新后的内容
```

**Diagram sources**
- [XianyuApis.py](file://XianyuApis.py#L45-L86)
- [XianyuApis.py](file://XianyuApis.py#L124-L137)

**Section sources**
- [XianyuApis.py](file://XianyuApis.py#L45-L86)

## 错误重试与恢复机制

`XianyuApis`客户端内置了强大的错误处理和恢复机制，能够在API调用失败时自动进行恢复，最大程度地保证服务的连续性。

### 递归重试策略
所有主要的API调用方法都实现了递归重试逻辑。`hasLogin`和`get_token`方法最多重试2次，而`get_item_info`方法最多重试3次。每次重试前会暂停0.5秒，以避免对服务器造成过大压力。重试机制能够处理网络异常、服务器错误和临时性的认证失败。

### Token失效恢复
当`get_token`或`get_item_info`方法因Token失效而失败时，客户端会尝试调用`hasLogin`方法重新验证登录状态。如果重新登录成功，客户端会重置重试计数并再次尝试原始操作。这一级联恢复机制能够自动处理大多数因会话过期导致的认证问题。

### 最终失败处理
如果所有恢复尝试都失败，客户端会采取不同的策略。对于`get_token`方法，在连续失败后会直接调用`sys.exit(1)`退出程序，并提示用户更新`.env`文件中的`COOKIES_STR`。这确保了程序不会在无效的认证状态下无限循环，而是优雅地退出，等待用户干预。

```mermaid
flowchart TD
Start([API调用开始]) --> CheckRetry{"重试次数 < 最大值?"}
CheckRetry --> |否| HandleFinalFailure["处理最终失败\n退出程序或返回错误"]
CheckRetry --> |是| MakeRequest["发起API请求"]
MakeRequest --> RequestSuccess{"请求成功?"}
RequestSuccess --> |是| ReturnSuccess["返回成功结果"]
RequestSuccess --> |否| CheckSetCookie{"响应包含Set-Cookie?"}
CheckSetCookie --> |是| ClearCookies["清理重复Cookie"]
CheckSetCookie --> |否| Wait["等待0.5秒"]
ClearCookies --> Wait
Wait --> IncrementRetry["重试次数+1"]
IncrementRetry --> CheckRetry
ReturnSuccess --> End([调用结束])
HandleFinalFailure --> End
```

**Diagram sources**
- [XianyuApis.py](file://XianyuApis.py#L139-L201)
- [XianyuApis.py](file://XianyuApis.py#L203-L265)

**Section sources**
- [XianyuApis.py](file://XianyuApis.py#L139-L201)
- [XianyuApis.py](file://XianyuApis.py#L203-L265)

## API调用流程

```mermaid
graph TD
A["初始化XianyuApis客户端"] --> B["调用hasLogin检查登录状态"]
B --> C{"登录成功?"}
C --> |否| D["记录错误并重试"]
C --> |是| E["清理并更新Cookie"]
E --> F["调用get_token获取WebSocket Token"]
F --> G{"获取成功?"}
G --> |否| H["尝试重新登录"]
H --> I{"重新登录成功?"}
I --> |否| J["退出程序"]
I --> |是| K["重试获取Token"]
G --> |是| L["调用get_item_info获取商品详情"]
L --> M{"获取成功?"}
M --> |否| N["检查Set-Cookie并重试"]
M --> |是| O["返回商品信息"]
```

**Diagram sources**
- [XianyuApis.py](file://XianyuApis.py#L0-L266)

## 客户端稳定性保障

`XianyuApis`客户端通过多种机制共同保障了其作为上层应用依赖的稳定性：

1. **会话持久化**：通过自动更新`.env`文件，确保有效的认证状态能够跨程序重启持久化。
2. **自动恢复**：实现了从网络错误到认证失效的多级自动恢复机制，减少了人工干预的需求。
3. **优雅降级**：在无法恢复的情况下，通过明确的错误信息和程序退出，避免了在错误状态下继续运行可能导致的数据不一致。
4. **日志记录**：使用`loguru`库进行详细的日志记录，便于问题排查和系统监控。

这些设计使得`XianyuApis`客户端能够为上层应用提供一个稳定、可靠的闲鱼API访问接口，有效隔离了底层API的复杂性和不稳定性。