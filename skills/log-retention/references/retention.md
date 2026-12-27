# 日志老化核对规则

## 从写入到清理

逐一梳理应用文件、标准输出、主机或容器、采集器、集中索引或存储桶、业务审计表。区分切分、归档、压缩、转发与删除。采集成功只说明日志已转发。业务数据清理要单查任务调度、时间字段、分区、TTL、删除范围、批次大小及重试。

按服务或运行单元核查配置链。从 Logger 或 Handler 反向定位启用的 Appender、Handler、驱动和配置来源，确认测试配置是否混入、启动参数、环境变量、条件装配、挂载和配置中心是否覆盖值。生产材料缺失时明确保留候选级别。

| 体系 | 追踪位置 | 容易误判的边界 |
|---|---|---|
| Logback | `logback-spring.xml`、`logback.xml`、include、springProfile、appender-ref、编程式配置 | 根据有效日期模式判断周期。时间滚动依赖日志事件。maxHistory 为 0 时禁用历史清理。totalSizeCap 还需要启用 maxHistory，先按历史再按容量处理。归档上限不等于整个磁盘的上限 |
| Log4j2 | RollingFile、TriggeringPolicy、RolloverStrategy、Delete、IfLastModified、IfFileName、跟随链接设置及目录深度 | 周期触发、索引窗口、按修改时间删除是不同规则。结合路径与复合条件核实，不能把 max 直接当成天数 |
| Spring Boot | `logging.config`、`logging.file.*`、`logging.logback.rollingpolicy.*`、`logging.log4j2.rollingpolicy.*` | 检查实际版本、依赖、活动 profile、控制台输出、默认配置是否被自定义 XML 替代 |
| Python | logging.handlers、dictConfig、fileConfig、addHandler、propagate、队列监听器、自定义 rotator | RotatingFileHandler 需核实 maxBytes 与 backupCount。备份份数不含当前文件。TimedRotatingFileHandler 在有输出时检查轮转，backupCount 是备份份数，不保证连续留存对应天数。注意 utc、atTime 和多进程争用 |
| 主机与容器 | logrotate、systemd、Docker 日志驱动、kubelet、卷和 sidecar | 全局规则、轮转执行频率、匹配路径、压缩延迟、文件重开和实例数都会影响结果 |
| 集中平台 | 索引生命周期、Loki retention、存储桶清理、托管日志配置 | 分清租户、日志组、标签与存储层，检查生命周期实际是否启用 |

## 报告边界

扫描器只用 Python 标准库。解析常见 XML、Python 语法树、JSON、简单 YAML 缩进和单行属性。仅保留有限的数值、布尔值、单位、日期模式等。自定义任务和 Java setter 只生成线索，不能直接认定为有效策略。XML 和 JSON 以文件定位，XML 输出追加器序号。目录和文件名可能含业务标识，分享前复核。

脚本不运行目标程序，不会解析全部 YAML 语法、配置导入、变量插值、动态注册、日志平台继承和跨服务覆盖。遇到无法解析的值、DTD、非 UTF-8 文件或大文件，按材料范围补查。检查输出中的跳过项。常见依赖、缓存、敏感命名及链接可能在遍历阶段直接排除。

## 建议验证

在独立测试环境使用模拟日志，分别核对跨时间边界但没有新写入、大量写入触及容量、重启后的历史清理、只读目录或清理失败。记录当前文件、备份数、最早可用记录、归档总量、告警与恢复。没有实测材料时仅描述方案。

## 官方参考

- [Logback 滚动文件](https://logback.qos.ch/manual/appenders-rolling.html)
- [Log4j2 Rolling File](https://logging.apache.org/log4j/2.x/manual/appenders/rolling-file.html)
- [Spring Boot 日志配置](https://docs.spring.io/spring-boot/reference/features/logging.html)
- [Python logging.handlers](https://docs.python.org/3/library/logging.handlers.html)

## 2.0 输出与判定

`findings` 保留配置字段、源文件、原始编号及核查方法。`locator=file` 表示整份 XML 或 JSON，统一入口行号 1 用作文件锚点。检查多个 Appender 时按“追加器序号”与同文件引用回读。配置文件含测试环境时不得用于确认生产留存。

每个 `policies` 条目与 `findings` 的 `id` 对应。`service` 是顶层目录提示或 Compose 服务名摘要，`environment` 是路径上的环境提示。对服务实际启用的日志策略逐条补查，不能仅因处在同一路径就合并多个实例、存储介质或处理器。`pending` 提示需补材料，`summary.remote_retention` 保留平台状态。检测到保留开关也可能处于关闭状态。

| 分层 | 可核实的正例 | 不能据此推断的情形 | 建议验收场景 |
|---|---|---|---|
| 应用 | 路由明确指向指定滚动 Appender，条件与激活配置一致 | 声明 Handler，未证明被 Logger 使用 | 模拟低流量、高流量、重启及归档失败后是否可查询 |
| 主机 | 应用写入文件与轮转规则、执行计划对应 | 目录有脚本，执行计划不可见 | 检查轮转时服务能否重新打开文件 |
| 容器 | 服务使用指定日志驱动，能找到节点限制 | 只看到 ConsoleAppender | 对照重启、重调度、多个副本及节点磁盘压力 |
| 集中平台 | 租户或索引显式绑定已启用保留策略 | 只发现 Fluentd、Filebeat 或其他转发路径 | 核对离线的策略导出、早晚边界和延迟清理记录 |
| 审计数据 | 任务覆盖指定审计表、时间字段及分区 | 只看到带审计关键词的删除调用 | 对照跨时区截止日、失败中断和再次执行的范围 |

Python 大小轮转仅在 `maxBytes` 与 `backupCount` 均为可解析正整数时估算单处理器名义字节数，公式为 `maxBytes × (backupCount + 1)`。不估算超大单条记录、多实例、压缩、转发副本及存储冗余。定时轮转、按份数或索引保留无法据此估出实际留存天数。

所有验收项只写验证建议，不在分析工程内落盘测试数据，不发起服务请求，不调用平台管理接口。
