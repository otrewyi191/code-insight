# order-demo · 逆向设计初稿

> 自动静态分析，尚需助手回读源码。以下是候选关系和源码顺序，不能据此断言实际调用顺序、设计动机、环境配置或测试通过。

## 1 范围与设计思路

当前版本 `目录快照`，比较目标 `未指定`。读取 7 个文件，记录 133 条索引，跳过或解析不完整 0 项。

分析可见目录快照。

- 没有可用的本地提交历史，按目录快照分析。

设计原因待结合需求、测试与历史说明核实。候选截取展示，完整材料见 `inventory.json` 和 `evidence.jsonl`。

## 2 接口与业务场景

### HTTP 入口、外呼与异步任务

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000042 | order-service/src/main/java/demo/OrderController.java:31 | OrderController.submit | POST /api/orders | HTTP 映射候选 · @PostMapping POST /api/orders |
| E000127 | quote-api/app.py:23 | quote | POST /v1/quote | 路由装饰器 · POST /v1/quote |
| E000051 | order-service/src/main/java/demo/OrderController.java:42 | OrderController.submit | POST /v1/quote | HTTP 调用候选 · POST /v1/quote |
| E000103 | order-service/src/main/java/demo/OrderStore.java:32 | OrderStore.expirePending | OrderStore.expirePending | 定时调度 · @Scheduled |

## 3 架构 4+1

### 逻辑视图

核心类型候选。仅连接能在本图内唯一识别的显式基类及 Java 成员依赖。

```mermaid
classDiagram
    class C0["AppConfig"]
    class C1["OrderRequest"]
    class C2["Price"]
    class C3["OrderController"]
    class C4["OrderStore"]
    class C5["QuoteRequest"]
    C3 --> C4
```

图中依据 E000008、E000023、E000032、E000034、E000082、E000124、E000038。

### 开发视图

图示文件归属。目录层级不能直接证明运行时依赖。

```mermaid
flowchart TD
    M0["order-service/src/main/java/demo"] --> F0["OrderController.java"]
    M1["quote-api"] --> F1["app.py"]
    M0["order-service/src/main/java/demo"] --> F2["OrderStore.java"]
    M0["order-service/src/main/java/demo"] --> F3["AppConfig.java"]
```

图中依据 E000042、E000127、E000103、E000008。

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000004 | order-service/src/main/java/demo/AppConfig.java:3 |  | org.springframework.context.annotation.* | Java 导入 |
| E000005 | order-service/src/main/java/demo/AppConfig.java:4 |  | org.springframework.http.client.SimpleClientHttpRequestFactory | Java 导入 |
| E000006 | order-service/src/main/java/demo/AppConfig.java:5 |  | org.springframework.scheduling.annotation.EnableScheduling | Java 导入 |
| E000007 | order-service/src/main/java/demo/AppConfig.java:6 |  | org.springframework.web.client.RestTemplate | Java 导入 |
| E000014 | order-service/src/main/java/demo/OrderController.java:3 |  | java.util.Map | Java 导入 |
| E000015 | order-service/src/main/java/demo/OrderController.java:4 |  | jakarta.validation.Valid | Java 导入 |
| E000016 | order-service/src/main/java/demo/OrderController.java:5 |  | jakarta.validation.constraints.* | Java 导入 |
| E000017 | order-service/src/main/java/demo/OrderController.java:6 |  | org.springframework.http.ResponseEntity | Java 导入 |

### 过程视图

单入口的直接调用候选，按源码位置排列。不同分支可能互斥，需核对代理和事务边界。

```mermaid
sequenceDiagram
    participant A as 入口触发方
    participant B as OrderController.submit
    participant C as 被调符号
    A->>B: POST /api/orders
    B->>C: order.requestId
    B->>C: store.register
    B->>C: ResponseEntity.status
    B->>C: body
    B->>C: http.postForObject
    B->>C: store.fail
```

图中依据 E000042、E000045、E000046、E000048、E000049、E000050、E000053。

### 物理视图

部署声明与所属文件。机器数量、连通性和运行状态待核实。

```mermaid
flowchart TD
    R0["compose.yaml"] --> U0["order-service"]
    R0["compose.yaml"] --> U1["quote-api"]
    R0["compose.yaml"] --> U2["orders-db"]
```

图中依据 E000001、E000002、E000003。

### 场景视图（+1）

入口与处理函数映射。返回值、失败补偿与业务终态需从代码补齐。

```mermaid
flowchart TD
    S0["POST /api/orders"] --> H0["OrderController.submit"]
    S1["POST /v1/quote"] --> H1["quote"]
    S2["OrderStore.expirePending"] --> H2["OrderStore.expirePending"]
```

图中依据 E000042、E000127、E000103。

## 4 异常与恢复

核实原始异常、转换位置、对外结果、部分提交和幂等策略。

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000047 | order-service/src/main/java/demo/OrderController.java:36 | OrderController.submit | DuplicateKeyException | 捕获异常 |
| E000052 | order-service/src/main/java/demo/OrderController.java:43 | OrderController.submit | HttpClientErrorException | 捕获异常 |
| E000056 | order-service/src/main/java/demo/OrderController.java:46 | OrderController.submit | ResourceAccessException | 捕获异常 |
| E000061 | order-service/src/main/java/demo/OrderController.java:50 | OrderController.submit | RestClientException | 捕获异常 |
| E000131 | quote-api/app.py:27 | quote | HTTPException | 抛出异常 HTTP 404 |

## 5 数据设计

仅展示建表声明。若有 ALTER、DROP、多套方言或同名表，按迁移顺序重新构造终态。

```mermaid
erDiagram
    orders {
        VARCHAR request_id PK
        VARCHAR sku
        INTEGER quantity
        VARCHAR status
        TIMESTAMPTZ created_at
    }
    quotes {
        VARCHAR request_id PK
        INTEGER cents
    }
    orders ||--o| quotes : request_id
```

图中依据 E000107、E000114、E000116。

外键方向如下。唯一性和可空性需结合约束复核。

```mermaid
flowchart TD
    quotes["quotes"] -->|request_id| orders["orders"]
```

图中依据 E000116。

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000089 | order-service/src/main/java/demo/OrderStore.java:15 | OrderStore.register | orders | SQL 表引用候选 · INTO |
| E000096 | order-service/src/main/java/demo/OrderStore.java:21 | OrderStore.confirm | orders | SQL 表引用候选 · UPDATE |
| E000098 | order-service/src/main/java/demo/OrderStore.java:23 | OrderStore.confirm | quotes | SQL 表引用候选 · INTO |
| E000102 | order-service/src/main/java/demo/OrderStore.java:29 | OrderStore.fail | orders | SQL 表引用候选 · UPDATE |
| E000106 | order-service/src/main/java/demo/OrderStore.java:34 | OrderStore.expirePending | orders | SQL 表引用候选 · UPDATE |
| E000107 | order-service/src/main/resources/db/migration/V1__orders.sql:1 | DDL | orders | 建表声明 |
| E000114 | order-service/src/main/resources/db/migration/V1__orders.sql:10 | DDL | quotes | 建表声明 |
| E000108 | order-service/src/main/resources/db/migration/V1__orders.sql:2 | orders | request_id | VARCHAR(40) PRIMARY KEY |
| E000109 | order-service/src/main/resources/db/migration/V1__orders.sql:3 | orders | sku | VARCHAR(20) NOT NULL |
| E000110 | order-service/src/main/resources/db/migration/V1__orders.sql:4 | orders | quantity | INTEGER NOT NULL |
| E000111 | order-service/src/main/resources/db/migration/V1__orders.sql:5 | orders | status | VARCHAR(16) NOT NULL |
| E000112 | order-service/src/main/resources/db/migration/V1__orders.sql:6 | orders | created_at | TIMESTAMPTZ NOT NULL DEFAULT |
| E000115 | order-service/src/main/resources/db/migration/V1__orders.sql:11 | quotes | request_id | VARCHAR(40) PRIMARY KEY |
| E000117 | order-service/src/main/resources/db/migration/V1__orders.sql:12 | quotes | cents | INTEGER NOT NULL |
| E000113 | order-service/src/main/resources/db/migration/V1__orders.sql:8 | orders | idx_orders_pending | INDEX (status, created_at) |
| E000116 | order-service/src/main/resources/db/migration/V1__orders.sql:11 | quotes | request_id | 引用 orders(request_id) |

## 6 DFx 与日志老化

下列配置键及注解仅是定位线索，尚未核实运行效果。

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000010 | order-service/src/main/java/demo/AppConfig.java:14 | AppConfig.quoteClient | setConnectTimeout | 超时与熔断 · 调用候选 |
| E000012 | order-service/src/main/java/demo/AppConfig.java:15 | AppConfig.quoteClient | setReadTimeout | 超时与熔断 · 调用候选 |
| E000025 | order-service/src/main/java/demo/OrderController.java:14 | OrderRequest | NotNull | 输入校验 · 注解候选 |
| E000026 | order-service/src/main/java/demo/OrderController.java:14 | OrderRequest | Pattern | 输入校验 · 注解候选 |
| E000028 | order-service/src/main/java/demo/OrderController.java:15 | OrderRequest | NotNull | 输入校验 · 注解候选 |
| E000029 | order-service/src/main/java/demo/OrderController.java:15 | OrderRequest | Pattern | 输入校验 · 注解候选 |
| E000031 | order-service/src/main/java/demo/OrderController.java:16 | OrderRequest | Positive | 输入校验 · 注解候选 |
| E000043 | order-service/src/main/java/demo/OrderController.java:32 | OrderController.submit | Valid | 输入校验 · 注解候选 |
| E000057 | order-service/src/main/java/demo/OrderController.java:47 | OrderController.submit | log.warn | 日志级别调用 |
| E000086 | order-service/src/main/java/demo/OrderStore.java:13 | OrderStore.register | Transactional | 事务与并发 · 注解候选 |
| E000093 | order-service/src/main/java/demo/OrderStore.java:19 | OrderStore.confirm | Transactional | 事务与并发 · 注解候选 |
| E000099 | order-service/src/main/java/demo/OrderStore.java:27 | OrderStore.fail | Transactional | 事务与并发 · 注解候选 |
| E000123 | quote-api/app.py:9 |  | logging.getLogger | 诊断与指标 |
| E000133 | quote-api/app.py:28 | quote | log.info | 诊断日志 |

日志专项 · 已执行静态检查。

[日志老化专项分析](log-retention.md) · 2 条候选。

## 7 验证与缺口

识别测试定义 0 条，未执行目标工程。请按场景补齐测试映射。


## 8 代码质量与重构方向

已采集

[体检候选和热点](code-health.md) · 0 项静态线索，历史状态 unavailable。详查根因和收益后另写重构建议。

