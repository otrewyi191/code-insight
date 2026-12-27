# R-639dbf2e97 · 逆向设计初稿

> 自动静态分析，尚需助手回读源码。以下是候选关系和源码顺序，不能据此断言实际调用顺序、设计动机、环境配置或测试通过。

## 1 范围与设计思路

当前版本 `524170cae168cbdc14c90b2bfd044645a2c6a211`，比较目标 `6799f99512246d3c6d763ac5c4a1acff38ea893d`。读取 9 个文件，记录 61 条索引，跳过或解析不完整 0 项。

按变更与一跳关联上下文展开。


变更清单节选（A 新增、M 修改、D 删除、? 未跟踪）。

- A · db/V2__site.sql
- A · service/SiteJob.java
- M · service/application.properties
- A · service/messages_en.properties
- A · service/messages_zh.properties

设计原因待结合需求、测试与历史说明核实。候选截取展示，完整材料见 `inventory.json` 和 `evidence.jsonl`。

## 2 接口与业务场景

### HTTP 入口、外呼与异步任务

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000013 | service/SiteJob.java:10 | SiteJob.syncDaily | SiteJob.syncDaily | 定时调度 · @Scheduled |
| E000033 | service/SiteJob.java:26 | SiteJob.background | Async | 异步入口候选，需核对调用者与代理 |

## 3 架构 4+1

### 逻辑视图

核心类型候选。仅连接能在本图内唯一识别的显式基类及 Java 成员依赖。

```mermaid
classDiagram
    class C0["SiteJob"]
    class C1["AuditAspect"]
    class C2["Audited"]
    class D3["SftpClient"]
    C0 --> D3 : field
    class D4["HistoryRepository"]
    C0 --> D4 : field
    class D5["SiteConfig"]
    C0 --> D5 : field
    class D6["Logger"]
    C0 --> D6 : field
    class D7["AuditSink"]
    C1 --> D7 : field
```

图中依据 E000004、E000048、E000061、E000006、E000008、E000010、E000012、E000050。

### 开发视图

图示文件归属。目录层级不能直接证明运行时依赖。

```mermaid
flowchart TD
    M0["service"] --> F0["SiteJob.java"]
    M0["service"] --> F1["AuditAspect.java"]
    M0["service"] --> F2["Audited.java"]
```

图中依据 E000013、E000048、E000061。

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000003 | service/SiteJob.java:2 | SiteJob | SiteJob | 组件角色 · @Component |
| E000006 | service/SiteJob.java:4 | SiteJob | SftpClient | 字段持有 · sftp |
| E000008 | service/SiteJob.java:5 | SiteJob | HistoryRepository | 字段持有 · repository |
| E000010 | service/SiteJob.java:6 | SiteJob | SiteConfig | 字段持有 · site |
| E000012 | service/SiteJob.java:7 | SiteJob | Logger | 字段持有 · log |
| E000047 | service/AuditAspect.java:3 | AuditAspect | AuditAspect | 组件角色 · @Component |
| E000050 | service/AuditAspect.java:5 | AuditAspect | AuditSink | 字段持有 · audit |

### 过程视图

单入口的直接调用候选，按源码位置排列。不同分支可能互斥，需核对代理和事务边界。

```mermaid
sequenceDiagram
    participant A as 入口触发方
    participant B as SiteJob.syncDaily
    participant C as 被调符号
    A->>B: SiteJob.syncDaily
    B->>C: Files.createTempFile
    B->>C: site.downloadDir
    B->>C: sftp.connect
    B->>C: sftp.download
    B->>C: Files.readString
    B->>C: repository.save
    opt 异常路径待核实
    Note over B: 捕获异常 IOException
    Note over B: 显式抛出 ImportFailure
    end
```

图中依据 E000013、E000017、E000018、E000019、E000023、E000025、E000026、E000030、E000032。

### 物理视图

部署声明与所属文件。机器数量、连通性和运行状态待核实。

```mermaid
flowchart TD
    R0["compose.yaml"] --> U0["service"]
    R0["compose.yaml"] --> U1["api"]
```

图中依据 E000042、E000043。

### 场景视图（+1）

入口与处理函数映射。返回值、失败补偿与业务终态需从代码补齐。

```mermaid
flowchart TD
    S0["调度触发"] --> H0["SiteJob.syncDaily"]
    H0 --> X0["site.downloadDir / sftp.download"]
    H0 -.-> Y0["异常 IOException / ImportFailure"]
    S1["事件或异步触发"] --> H1["SiteJob.background"]
    H1 --> X1["sftp.download / site.downloadDir"]
```

图中依据 E000013、E000018、E000023、E000030、E000032、E000033、E000035、E000037。

## 4 异常与恢复

核实原始异常、转换位置、对外结果、部分提交和幂等策略。

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000030 | service/SiteJob.java:20 | SiteJob.syncDaily | IOException | 捕获异常 |
| E000032 | service/SiteJob.java:22 | SiteJob.syncDaily | ImportFailure | 显式抛出 |
| E000053 | service/AuditAspect.java:9 | AuditAspect.trace | Throwable | 声明抛出 |
| E000057 | service/AuditAspect.java:14 | AuditAspect.trace | Throwable | 捕获异常 |
| E000060 | service/AuditAspect.java:16 | AuditAspect.trace | failure | 显式抛出 |

## 5 数据设计

仅展示建表声明。若有 ALTER、DROP、多套方言或同名表，按迁移顺序重新构造终态。

```mermaid
erDiagram
    history {
        BIGINT id PK
        INT amount
    }
```

图中依据 E000044。

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000044 | db/V1__history.sql:1 | DDL | history | 建表声明 |
| E000045 | db/V1__history.sql:1 | history | id | BIGINT PRIMARY KEY |
| E000046 | db/V1__history.sql:1 | history | amount | INT NOT NULL |
| E000002 | db/V2__site.sql:2 | history | site_record | UNIQUE INDEX (site_id, id) |
| E000001 | db/V2__site.sql:1 | DDL | history | ALTER，需按版本顺序复核 |

## 6 DFx 与日志老化

下列配置键及注解仅是定位线索，尚未核实运行效果。

| 证据 | 位置 | 所属符号 | 条目 | 说明 |
|---|---|---|---|---|
| E000028 | service/SiteJob.java:19 | SiteJob.syncDaily | log.debug | 日志级别调用 |
| E000031 | service/SiteJob.java:21 | SiteJob.syncDaily | log.debug | 日志级别调用 |
| E000033 | service/SiteJob.java:26 | SiteJob.background | Async | 异步与线程池 · 注解候选 |
| E000038 | service/SiteJob.java:29 | SiteJob.background | log.debug | 日志级别调用 |

日志专项 · 同次扫描复用。

[日志老化专项分析](log-retention.md) · 0 条候选。

## 7 验证与缺口

识别测试定义 0 条，未执行目标工程。请按场景补齐测试映射。



## 入口与场景追踪

逐项回读业务规则、调用结果与失败终态。源码顺序可能包含互斥路径。

### R-639dbf2e97-S-2ece94033fb0 · SiteJob.syncDaily

定时调度 · @Scheduled · E000013

- 调用候选包括 site.enabled E000015、Files.createTempFile E000017、site.downloadDir E000018、sftp.connect E000019、site.host E000020、site.port E000021、credentials.getPassword E000022、sftp.download E000023、site.remotePath E000024、Files.readString E000025、repository.save E000026、parse E000027。
- 异常或转换候选包括 IOException E000030、ImportFailure E000032。
- 已有机制候选包括 log.debug E000028、log.debug E000031。

### R-639dbf2e97-S-568eadb5674f · SiteJob.background

异步入口候选，需核对调用者与代理 · E000033

- 调用候选包括 sftp.download E000035、site.remotePath E000036、site.downloadDir E000037。
- 已有机制候选包括 Async E000033、log.debug E000038。

### 待回读的分支和状态码

|位置|线索|证据|
|---|---|---|
|service/SiteJob.java#12|条件分支 提前返回|E000016|
