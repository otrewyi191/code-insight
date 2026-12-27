# 订单报价服务详细设计 · 开发评审稿

提交两支 `PEN`，系统按每支 350 分计算。**只有订单变为 `CONFIRMED` 且报价 700 分一并提交后，Java 才返回 201。** 若报价服务已完成计算，订单却在确认前过期，调用方会收到 409，数据库不会增加该笔报价。评审时应同时核对 HTTP 响应、订单状态和报价记录。

## 1 范围与设计思路

本稿以 `order-demo` 的目录快照为准。示例采集日期为 2026 年 12 月 27 日。已逐一阅读 7 个被索引的源码及配置文件，另读了 [示例说明](../order-demo/README.md)。无本地提交历史和比较基线，无法区分新增、修改、删除和沿用内容。示例省略构建依赖、启动入口和数据库认证，未运行服务、连接数据库或模拟故障。下文的返回值为代码路径预期，事务、校验、序列化和调度均以相应组件正确装配为前提。

| 评审问题 | 实现选择与代价 | 依据 |
|---|---|---|
| 等待报价时需要占用事务吗？ | 先登记并提交，再同步请求报价，最后单独确认或记录失败。这样缩短了持有数据库事务的时间，也留下了已登记但尚未确认的窗口。 | **决策有记录**，OrderController.java 第 39 行注释，M02、E000046、E000051、E000093 |
| 调用方能用同一编号安全重试吗？ | 订单主键阻止重复登记，重复请求直接返回 409。不会重放原结果，也不会核对两次商品或数量是否相同。失败后沿用旧编号也会被拦截。 | **实现可证**，E000047、E000108 |
| 晚到的报价能覆盖已过期订单吗？ | 确认、失败、过期都只更新 PENDING。确认检查更新行数，失败路径忽略行数，后者可能使响应与库中状态不一致。 | **实现可证**，E000096、E000102、E000106 |
| 如何处理进程中断？ | 按创建时间批量标记超龄的 PENDING。这可以收敛遗留订单，但不会重新报价、退款或删除历史。 | **推断**，M03。任务也可能用于处理长时间未返回的正常调用，未发现更具体的策略说明。 |

## 2 接口与主要流程

### 2.1 契约与调用边界

| 编号 | 调用方和入口 | 正常结果 | 失败及约束 |
|---|---|---|---|
| I01 | 客户端 → Java，`POST /api/orders`，OrderController.submit（E000042、E000043） | 201，响应对象含字符串 requestId 和整数 cents，单位为分 | 校验异常由框架处理。业务分支返回 409、422、502 或 503，错误体为字符串，见第 4 节。客户端超时未指定。 |
| I02 | Java → Python，`POST /v1/quote`，主机 `quote-api`、端口 8000。直接传入 OrderRequest，按 Price 接收（E000051、E000127） | 默认成功路径返回含整数 cents 的对象，按单价乘数量计算。Python 无订单表写入和请求去重。 | 未知 SKU 返回 404，detail 为 UNKNOWN_SKU。校验错误依赖框架。Java 连接超时 500 ms，读取超时 2,000 ms，未设整条请求的总时限（E000010、E000012）。 |
| I03 | Java 调度器 → OrderStore.expirePending，无入参（E000103、E000106） | 上轮结束后间隔 60 秒再调度。按数据库时间更新创建已超过 5 分钟且仍在等待的订单。方法无返回值。 | 不保证第 5 分钟立即执行。未见专门重试、异常处理或更新计数日志。 |

下表以 JSON 字段名展示两端请求约定。两端都要求这三个字段，均未声明业务默认值。Java 通过 `@Valid` 校验，Python 通过 QuoteRequest 校验。具体框架版本、隐式类型转换和错误响应格式待联调确认。所读路由与 Compose 未展示认证、授权、外部网关重写或消息队列。

| 字段 | I01 · Java | I02 · Python | 边界影响 |
|---|---|---|---|
| requestId | String，非空，正则 `[a-zA-Z0-9-]{1,40}` | str，正则 `^[a-zA-Z0-9-]{1,40}$` | 用于订单主键、报价外键和两端日志关联。 |
| sku | String，非空，正则 `[A-Z0-9-]{1,20}` | str，未声明长度或字符范围 | 价格表仅有 PEN（350 分）和 BOOK（2,500 分）。格式合法不代表商品存在。 |
| quantity | int，正整数，无额外业务上限 | int，闭区间 1 至 100 | 101 可通过 Java 校验并先登记。若 Python 按声明拒绝且返回 4xx，Java 将订单标为 REJECTED。 |

字段证据为 E000024 至 E000033、E000124 至 E000126、M04。订单表数量约束也只要求正数。未发现共享的接口定义文件。

### 2.2 S01 · 两支笔如何形成一笔报价

1. 客户端向 I01 提交 `{"requestId":"R-001","sku":"PEN","quantity":2}`。校验通过后，`register` 插入 PENDING 订单。登记事务 T1 先提交（E000086、E000089）。
2. 控制器同步请求 I02。Python 按 sku 查表，记录含请求编号的 INFO 日志，返回 `{"cents":700}`。此时 Java 还没有确认订单（E000129、E000133、M04）。
3. Java 校验价格非空且为正。`confirm` 在事务 T2 内先把仍在等待的订单改为 CONFIRMED，再写入一条 quotes 记录。若条件更新影响零行，直接返回 false，跳过插入（E000065、E000069、E000093、E000096、E000098）。
4. T2 正常提交后返回 201 和 `{"requestId":"R-001","cents":700}`。若报价不可用，转由独立的 `fail` 事务处理。若确认写库失败，控制器没有把它转换成报价异常（E000073、E000075、E000099）。

## 3 架构 4+1

### 3.1 逻辑视图

```mermaid
classDiagram
    class OrderController {
        submit(OrderRequest)
    }
    class OrderRequest {
        String requestId
        String sku
        int quantity
    }
    class Price {
        int cents
    }
    class OrderStore {
        register(OrderRequest)
        confirm(String id, int cents) boolean
        fail(String id, String state)
        expirePending()
    }
    class AppConfig {
        quoteClient() RestTemplate
    }
    OrderController --> OrderStore : 订单写入
    OrderController --> RestTemplate : 同步报价
    OrderController ..> OrderRequest : 校验
    OrderController ..> Price : 读取金额
    OrderStore --> JdbcTemplate : 条件更新
    AppConfig ..> RestTemplate : 创建
```

控制器通过构造器持有存储组件和 HTTP 客户端。两种响应对象由各语言分别定义，Java 与 Python 没有类继承或共享对象关系（E000032、E000041、E000084、E000009、E000128）。

### 3.2 开发视图

```mermaid
flowchart TD
    subgraph Java["order-service · demo 包"]
        C["OrderController.java"] --> S["OrderStore.java"]
        C --> H["Spring Web 与 Jakarta Validation"]
        A["AppConfig.java"] --> W["RestTemplate"]
        C --> W
        S --> J["Spring JDBC 与事务注解"]
    end
    subgraph Python["quote-api"]
        P["app.py · quote"] --> F["FastAPI 与 Pydantic"]
        P --> L["logging.handlers"]
    end
    W -.->|"运行时 HTTP 请求"| P
```

实线来自导入、构造注入与方法引用，虚线表示跨服务通信。Java 的 `resources` 还包含 V1 建表脚本和 Logback 配置，是否由启动程序加载待核实。未提供版本锁定文件或构建脚本（E000015、E000018、E000041、E000051、E000077、E000079、E000107、E000118、E000120 至 E000122）。

### 3.3 过程视图

```mermaid
sequenceDiagram
    participant U as 客户端
    participant C as OrderController
    participant S as OrderStore
    participant D as PostgreSQL
    participant Q as Python 报价
    U->>C: 提交订单
    C->>S: register
    S->>D: T1 插入 PENDING
    alt 主键冲突
        S-->>C: DuplicateKeyException
        C-->>U: 409 DUPLICATE_REQUEST
    else T1 已提交
        C->>Q: POST /v1/quote
        alt 有效报价
            Q-->>C: cents 大于零
            C->>S: confirm
            S->>D: T2 条件更新 PENDING
            alt 更新零行
                S-->>C: false
                C-->>U: 409 NO_LONGER_PENDING
            else 更新一行
                S->>D: T2 插入报价
                alt 写入并提交成功
                    S-->>C: true
                    C-->>U: 201 与总价
                else 插入异常导致 T2 回滚
                    S-->>C: 异常向上抛出
                end
            end
        else 报价异常或无效金额
            C->>S: fail
            S->>D: 独立事务条件更新 PENDING
            alt 方法正常返回
                C-->>U: 按异常类型返回 422 或 503 或 502
            else 写库抛出异常
                S-->>C: 原定响应未执行
            end
        end
    end
```

T1 和 T2 代表不同的方法事务。上图仅展开登记冲突和报价后的主要分支，独立调度可能在两次事务间改变订单状态。未提供事务管理器配置，不能据此断言生产回滚行为（E000046、E000047、E000051、E000069、E000086、E000093、E000099、M03）。

### 3.4 物理视图

```mermaid
flowchart TD
    subgraph Env["Compose 示例环境"]
        A["order-service · 8080"] -->|"HTTP 8000"| Q["quote-api"]
        A -->|"JDBC 5432"| D["orders-db · PostgreSQL"]
        A --> O["order-logs 卷"]
        Q --> L["quote-logs 卷"]
        D --> V["orders-data 卷"]
    end
    H["宿主机 8080"] --> A
```

图示来自 `compose.yaml` 的端口、环境变量、依赖和卷声明，以及 I02 的目标地址。只有订单端口配置了宿主映射。镜像是占位名称，依赖声明无法证明就绪、可连通或高可用。实例数、节点分布、数据库备份和生产拓扑待核实（E000001、E000002、E000003、E000051、M05）。

### 3.5 场景视图（+1）

```mermaid
flowchart TD
    A["I01 提交"] --> B{"参数有效？"}
    B -->|"否"| V["S08 框架拒绝"]
    B -->|"是"| C{"登记成功？"}
    C -->|"主键冲突"| R["S02 返回 409"]
    C -->|"是"| P["PENDING"]
    P --> Q{"I02 报价结果"}
    Q -->|"有效金额"| T{"确认结果"}
    T -->|"提交"| Y["S01 返回 201"]
    T -->|"更新零行"| N["S06 返回 409"]
    T -->|"写库异常"| X["S07 异常上抛"]
    Q -->|"异常或无效"| F{"失败标记正常返回？"}
    F -->|"是"| E["S03 至 S05 返回 422、503 或 502"]
    F -->|"否"| X
    P -.->|"I03 超过 5 分钟且仍处于等待状态"| Z["S06 标记 EXPIRED"]
```

虚线表示独立调度的竞争路径。若它先更新，随后正常到达的报价会进入确认零行分支。失败标记方法即使更新零行也会正常返回（E000071、E000102、E000103、E000106）。

| 场景 | 接口与关键组件 | 进程及部署单元 | 验证用例 |
|---|---|---|---|
| S01 成功 | I01 OrderController、OrderStore → I02 quote | order-service、quote-api、orders-db | T01 |
| S02 重复登记 | I01 OrderStore.register | order-service、orders-db | T02 |
| S03 下游拒绝 | I01、I02 QuoteRequest / quote、OrderStore.fail | order-service、quote-api、orders-db | T03 |
| S04 通信异常 | I01、I02 RestTemplate、OrderStore.fail | order-service、orders-db，quote-api 可能未收到请求 | T04 |
| S05 其他报价失败 | I01、I02 Price、OrderStore.fail | order-service、quote-api 或其测试替身、orders-db | T05 |
| S06 过期与竞争 | I03 expirePending 和 I01 confirm / fail | order-service 调度与请求线程、orders-db | T06 |
| S07 存储或进程异常 | I01 OrderStore、I03 expirePending | order-service、orders-db，可能已调用 quote-api | T07 |
| S08 入口校验 | I01 OrderRequest | order-service | T08 |

## 4 异常与恢复

下表按触发点区分业务失败、基础设施故障和并发冲突。S03 至 S05 的预期状态均要求 `fail` 成功更新一行并提交。若更新零行，原状态保持不变，控制器仍按原异常返回。若 `fail` 抛出异常，转入 S07。

| 场景与触发条件 | 处理位置及对外结果 | 数据状态与恢复 | 日志与证据 |
|---|---|---|---|
| S08 · 无效编号、SKU 格式或非正数量 | I01 框架校验，校验启用时阻止进入 submit。未见自定义错误映射，具体状态码待核实。 | 不登记、不外呼。 | 未见业务日志，E000025 至 E000031、E000043 |
| S02 · register 捕获主键冲突 | submit 捕获 DuplicateKeyException，409 `DUPLICATE_REQUEST` | 本次登记失败，已有订单及报价不变，不再请求报价。 | 无专门日志，E000047、E000048、E000108 |
| S03 · 未知商品，或其他下游 4xx 映射为 HttpClientErrorException | Python 对未知 SKU 抛 404。Java 统一返回 422 `QUOTE_REJECTED`。 | REJECTED，无报价。无法从 Java 返回体区分商品不存在与字段越界。 | 未知 SKU 在 Python 成功日志前退出，E000052、E000054、E000131 |
| S04 · 连接或读取失败，抛 ResourceAccessException | submit 先记 WARN，再尝试标记，返回 503 `QUOTE_UNAVAILABLE`。 | UNAVAILABLE，无报价。读取超时时，Python 可能已算出价格。 | Java WARN 带 requestId，Python INFO 可能已写入，E000056 至 E000059 |
| S05 · 其他 RestClientException，如服务端错误被转换为该类异常 | submit 返回 502 `QUOTE_FAILURE`。 | FAILED，无报价。 | 无专门 Java 日志，E000061 至 E000063 |
| S05 · 已得到响应，但 price 为空或 cents 非正 | submit 返回 502 `BAD_QUOTE`。 | FAILED，无报价。若在解码时已抛出异常，应按异常类型判断。 | E000065 至 E000067 |
| S06 · 调度先过期，或订单已不满足确认条件 | confirm 更新零行并返回 false，I01 返回 409 `NO_LONGER_PENDING`。 | 保留已有状态，不新增报价。更新零行本身不能证明一定发生过期。 | 未见调度结果日志，E000069、E000071、E000096、E000106 |
| S07 · 登记发生非重复键异常 | submit 未捕获该类存储失败，最终 HTTP 映射未知。 | 若 T1 已回滚，无新订单。请求尚未到报价步骤。 | E000046、E000047、E000086 |
| S07 · 确认插入失败，或失败标记写库异常 | 报价调用的 catch 不处理这些存储异常。异常上抛，原定业务响应不会执行。 | 若触发事务回滚，T1 仍保留。T2 的更新和报价插入一起撤销。未被其他路径修改的订单仍为 PENDING，后续可过期。 | Python 成功日志不证明 T2 提交，E000093、E000098、E000099、E000133 |

**恢复边界。** 若登记后进程退出，遗留的 PENDING 依赖后续调度。若数据库提交结果未知或在 T2 提交后丢失响应，先按 request_id 核对两张表。此时重复提交可能返回 409，代码中未发现订单查询、恢复原结果、自动重报或专用补偿接口。若 I03 执行失败，后续成功调度仍可命中符合条件的行，实际重调度行为取决于运行配置。

## 5 数据设计

### 5.1 订单与报价的约束

```mermaid
erDiagram
    orders ||--o| quotes : "对应"
    orders {
        VARCHAR(40) request_id PK
        VARCHAR(20) sku
        INTEGER quantity
        VARCHAR(16) status
        TIMESTAMPTZ created_at
    }
    quotes {
        VARCHAR(40) request_id PK, FK
        INTEGER cents
    }
```

`quotes.request_id` 同时是主键和外键。一笔订单可以没有报价，最多关联一笔报价。每笔报价必须对应一笔订单。库内没有校验“仅 CONFIRMED 才可拥有报价”的跨表约束，这一关联由确认事务维护（E000107、E000114 至 E000116、M06）。

| 表与字段 | 物理类型 | 可空及默认值 | 约束与读写入口 |
|---|---|---|---|
| orders.request_id | VARCHAR(40) | 非空，无默认 | 主键。register 写入，confirm 和 fail 用于定位。 |
| orders.sku | VARCHAR(20) | 非空，无默认 | register 写入，字符范围由入口校验。 |
| orders.quantity | INTEGER | 非空，无默认 | CHECK 大于 0，register 写入。没有 100 件上限。 |
| orders.status | VARCHAR(16) | 非空，无默认 | register 显式写入 PENDING，confirm、fail 和 expirePending 条件更新。无枚举约束。 |
| orders.created_at | TIMESTAMPTZ | 非空，默认 now() | 登记时由数据库赋值，expirePending 用于判定超龄。 |
| quotes.request_id | VARCHAR(40) | 非空，无默认 | 主键并引用 orders.request_id。confirm 写入，DDL 未声明级联删除。 |
| quotes.cents | INTEGER | 非空，无默认 | CHECK 大于 0。confirm 写入整单报价，未保存单价或价表版本。 |

字段依据为 E000108 至 E000112、E000115 至 E000117、M06。除主键外，`idx_orders_pending` 按 `(status, created_at)` 排列，匹配先等值筛选状态再按时间做范围判断的查询形态。索引没有限定状态的 WHERE 子句，实际使用情况需结合数据分布和执行计划核对（E000113）。

### 5.2 事务、迁移与存储老化

- 代码中仅 `register`、`confirm`、`fail` 标注了 `@Transactional`。前述分步提交要求事务代理生效且没有外层事务包住 submit。调度方法仅执行一条 UPDATE，未显式声明事务。数据库隔离级别和连接池配置未知（E000086、E000093、E000099、E000103）。
- I03 的时间条件为 `created_at < now() - interval '5 minutes'`。恰好 5 分钟时不匹配。确认路径不检查订单年龄，故已超龄但尚未被调度更新的订单仍可确认（M03）。
- 仅见 V1，先创建订单表和索引，再创建报价表。未见执行记录、回退脚本或历史版本。新增强制约束前应先核查已有数据与旧服务的写入方式。未发现订单或报价的删除、归档、分区和恢复作业。EXPIRED 状态仍占用主键。备份与恢复目标待核实。

## 6 DFx 设计

### 6.1 当前机制与评审建议

| 维度与场景 | 代码行为和限制 | 建议验证或决策 |
|---|---|---|
| 可靠性 · S02、S04、S07 | 主键去重，远程调用配有两种超时。控制器没有显式重试、退避、熔断、降级或隔离逻辑。上游重试策略未知（E000010、E000012、E000047、E000051）。 | 约定响应丢失后的查单方式。对重复提交、读取超时和提交结果未知分别演练。 |
| 一致性 · S03 至 S07 | 条件更新阻止覆盖终态，但 fail 忽略受影响行数（E000096、E000102）。 | 记录失败标记零行及提交异常。决定是否应统一对外冲突语义。 |
| 安全与审计 · S01、S08 | 参数化 SQL、输入格式约束，业务日志包含请求号。所读片段未展示身份校验、按主体隔离编号或审计留存配置（E000026、E000089、E000133）。 | 核对入口鉴权、编号归属、日志读权限及保留要求。 |
| 性能与扩展 · S01、S06 | 同步等待占用请求处理线程。过期任务一次更新所有命中行，未分批。多副本调度互斥未见配置（E000051、E000103、E000106）。 | 在模拟积压与慢响应下测延迟、锁等待、线程及连接池占用。多实例下核对调度次数。 |
| 可维护性与演进 · S03、S05 | 价格表与目标地址写在代码中。两端请求模型分别维护，无共享版本或灰度开关证据（M02、M04）。 | 先确定数量上限和兼容策略，再做新旧版本交叉契约测试。价格变化时确定历史重算所需字段。 |
| 可测试性与诊断 · S01 至 S08 | 控制器构造器接收两个依赖，便于替换报价端和存储端。仅见 I/O 警告与计价成功日志，没有状态转移指标或告警声明（E000041、E000057、E000133）。 | 单元测试替换依赖，集成测试验证真实事务边界。监测超龄等待量、过期更新行数和各类失败。 |

### 6.2 日志老化

Java 的 Logback 文件配置按日及 50 MB 分片，gzip 压缩，最多保留 14 个历史周期，归档总量上限 1 GB，启动时清理。容量限制可能提前清掉历史。Python 每份约 5 MiB，保留 7 份备份，另有当前文件。两端配置各对应一个 Compose 卷。未核实运行时加载、集中平台留存、容器输出策略和清理效果。详见 [日志老化专项](log-retention.md)（LOG-001、LOG-002、M05、M07）。

## 7 验证与缺口

### 7.1 建议验收用例

以下为待执行用例。示例未附自动化测试，未执行应用或数据库验证。各用例使用独立请求号，只有重复测试复用同一编号。

| 用例与场景 | 前置条件和操作 | 对外及数据库断言 | 日志或调用断言 |
|---|---|---|---|
| T01 · S01 | 新编号，PEN × 2。在报价返回前从另一连接读取订单。 | 先可见 PENDING，最终 201、700 分，CONFIRMED 和一条 700 分的报价。 | 一次报价调用，Python INFO 可按编号定位。 |
| T02 · S02 | 并发提交相同编号，首次完成后更改数量再提交。 | 正常下游下仅一笔成功，其余 409，已有数据不变。 | 成功登记的一方才触发 I02。 |
| T03 · S03 | 分别提交未知商品、BOOK × 100、BOOK × 101。 | 未知商品下游 404、上游 422。100 件应为 250,000 分。101 件验证下游校验 4xx 和上游 422。拒绝场景预期 REJECTED 且无报价。 | 前后两个拒绝用例都不应触发 Python 成功计价日志。 |
| T04 · S04 | 分别模拟连接失败和响应延迟超过读取超时。 | 映射为 ResourceAccessException 时预期 503、UNAVAILABLE、无报价。 | 检查 WARN 带正确编号。允许延迟场景出现 Python INFO。 |
| T05 · S05 | 用测试替身分别返回 5xx、空响应、零和负数。 | 前者按 RestClientException 路径核对 QUOTE_FAILURE，后三种按解码结果核对 BAD_QUOTE。均预期 502、FAILED、无报价。 | 核对调用次数和响应解码结果。 |
| T06 · S06 | 用可控数据库时间分别准备刚满和超过 5 分钟的订单。让过期更新分别先于确认、先于失败标记、晚于确认。 | 刚满不命中。过期先提交时确认返回 409，失败路径仍按原异常响应。确认先提交时过期更新跳过。 | 检查行数、调度完成间隔及报价记录，不能仅靠日志判断。 |
| T07 · S07 | 分别模拟 T1 后进程退出、T2 插入异常、fail 写库异常和 T2 提交后响应丢失。 | 前三种在相应回滚后检查 PENDING 及后续过期。最后一种检查 CONFIRMED、已有报价和重试 409。记录框架实际映射。 | 对齐数据库事务事件、请求号和下游调用记录。 |
| T08 · S08 | 提交含空格的编号、小写 sku 或 quantity 为 0。 | 校验启用时不登记，记录框架响应。 | 确认未调用报价端。 |

### 7.2 证据索引和验证边界

以下路径相对 [示例工程](../order-demo/)。E 编号对应本次 [静态证据](evidence.jsonl)，M 编号补充源码核对所得的精确条件。文件摘要、范围和解析情况见 [采集清单](inventory.json)。[自动初稿](design-draft.md) 保留候选调用顺序，仅供复查。

| 补充编号 | 路径与行号 | 复核内容 |
|---|---|---|
| M01 | `README.md` 第 3 至 13 行 | 样本性质、缺失材料和预期核对项。 |
| M02 | `order-service/src/main/java/demo/OrderController.java` 第 13 至 61 行 | OrderRequest、Price、submit 的分支、HTTP 目标、事务意图及响应体。 |
| M03 | `order-service/src/main/java/demo/OrderStore.java` 第 13 至 35 行 | register、confirm、fail、expirePending 的 SQL 条件、影响行数与调度间隔。 |
| M04 | `quote-api/app.py` 第 8 至 29 行 | 日志挂载、PRICES、QuoteRequest 与 quote 的边界、异常和计价。 |
| M05 | `compose.yaml` 第 1 至 25 行 | 三个服务、端口及各卷挂载。 |
| M06 | `order-service/src/main/resources/db/migration/V1__orders.sql` 第 1 至 13 行 | 两张表的主外键、正数校验、默认时间和索引顺序。 |
| M07 | `order-service/src/main/resources/logback-spring.xml` 第 2 至 13 行 | FILE 追加器、滚动条件及 root 引用。 |
| M08 | `order-service/src/main/java/demo/AppConfig.java` 第 8 至 16 行 | EnableScheduling 与 quoteClient 请求工厂的两项超时。 |

主索引有 133 条记录，自动扫描报告跳过或解析异常 0 项。示例目录内未发现尚未阅读的源码。成稿的 6 幅 Mermaid 图已通过本地渲染检查。**上线前仍需确认**事务管理器、调度及参数校验是否实际启用，二次提交的业务期望、数量上限、提交异常的 HTTP 映射，以及生产日志和业务数据保留要求。

## 8 代码质量与重构方向

体检覆盖 4 个 Java / Python 文件，自动规则未命中。缺少可读的 Git 历史，新增需求和存量修改热点均不可判定。回读源码后建议先用 0、1、100、101 件四组输入固定两端现有行为，再把两处 FAILED 与 502 的处理合并到一个私有方法，保留两种错误体。按 T03 至 T07 对照响应、落库和异常传播。提前拒绝超量订单、过期后统一返回 409 都会改变业务行为，需单独决策。详见[体检证据](code-health.md)和[重构建议](refactor-plan.md)。
