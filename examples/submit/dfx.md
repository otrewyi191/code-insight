# DFx 变更评审

仓库 R-639dbf2e97 · 开发基线 6799f99512246d3c6d763ac5c4a1acff38ea893d · 目标 524170cae168cbdc14c90b2bfd044645a2c6a211

共 66 个场景与规则组合。适用候选 66，静态子项有判定 5，待确认 61，合并后问题线索 3 项。

规则为参考基线。命中只表示要检查，静态子项的判定不代表运行时或整项合规。未知项未计作通过。

[完整判定与证据索引](dfx.json)

## 评审摘要

1. **行为与影响**　SiteJob.background 新增 · 异步处理、通过 SFTP 获取第三方文件。SiteJob.syncDaily 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支。db/V2__site.sql 新增 · 表结构含非空约束。service/application.properties 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间。service/messages_en.properties 新增 · 语言资源
2. **触发原因**　迁移脚本、表、字段或索引变更、异步任务、外部连接或调用、文件传输或落地、日志事件、第三方或他人信息获取、地址与端口、操作审计、凭据引用、返回或中止分支、异常路径、周期调度、时区或日历时间、数据写入或状态转换、配置键或默认值、语言资源。各维度组合数为 audit 4、diagnosis 6、globalization 7、ipv6 9、performance 5、reliability 5、security 15、upgrade 9、evolution 2、operations 2、retention 2。
3. **现有机制**　SiteJob.syncDaily 入口注解与已声明的统一切面精确匹配，可见同包扫描、代理、运行期保留、放行和写入。仅确认静态绑定，运行与事务结果另核。
4. **变化归因**　本次新增缺口 4、无法归因 61、本次新增覆盖 1。
5. **优先处理**　入口绑定到统一操作审计 复用已验证的统一审计入口，明确系统任务和异步执行者。默认日志级别可见性 只在关键决策或终态补充必要的 INFO、WARN 或 ERROR 事件，已有可用记录时不重复打印。资源键与占位符 两种语言共用键及参数契约，声明缺失时回退

## 静态子项待业务复核

| 问题编号 | 影响场景 | 子项及归因 | 风险 | 优先级 | 影响 | 最小建议 | 验收 |
|---|---|---|---|---|---|---|---|
| R-639dbf2e97-F-288e588120e4 | SiteJob.background | 入口绑定到统一操作审计 · 本次新增缺口 | 高 | P1 | 重要操作无法追溯到发起者与最终结果 | 复用已验证的统一审计入口，明确系统任务和异步执行者 | 写操作、敏感读取、传输、任务启停、登录退出和配置变更均有可复核的绑定或等效路径 |
| R-639dbf2e97-F-2b6f3d5551fe | SiteJob.syncDaily、SiteJob.background | 默认日志级别可见性 · 本次新增缺口 | 中 | P2 | 线上无法从直接日志复现关键决策 | 只在关键决策或终态补充必要的 INFO、WARN 或 ERROR 事件，已有可用记录时不重复打印 | 默认级别下可定位关键事件且不泄露数据 |
| R-639dbf2e97-F-772979c9549d | service/messages_en.properties | 资源键与占位符 · 本次新增缺口 | 中 | P2 | 界面或告警可能丢失关键信息 | 两种语言共用键及参数契约，声明缺失时回退 | 中英文和回退语言正确替换同一组参数 |

## 操作审计覆盖矩阵

| 业务位置 | 核对要求 | 现有机制与缺口 | 判定 | 证据节选 |
|---|---|---|---|---|
| service/SiteJob.java:26 SiteJob.background | 入口绑定到统一操作审计 | 异步入口未沿用该方法注解路径，需核对主体传递与任务终态。仅对该切点作结论，网关、其他审计服务和业务适用性待核。 | 未满足 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-954c85cc8128 |
| service/SiteJob.java:9 SiteJob.syncDaily | 操作内容与最终结果 | 可见局部机制，生效和分支完整性待核。存在关联或公共实现候选，未据此确认覆盖。 | 证据不足，待确认 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-7df226870bf6 |
| service/SiteJob.java:26 SiteJob.background | 操作内容与最终结果 | 需补匹配链或外部材料，不能据此认定缺失。存在关联或公共实现候选，未据此确认覆盖。 | 证据不足，待确认 | R-639dbf2e97-E-7df226870bf6 R-639dbf2e97-E-f736f97195fa |
| service/SiteJob.java:9 SiteJob.syncDaily | 入口绑定到统一操作审计 | 入口注解与已声明的统一切面精确匹配，可见同包扫描、代理、运行期保留、放行和写入。仅确认静态绑定，运行与事务结果另核。 | 已满足 | R-639dbf2e97-E-7df226870bf6 R-639dbf2e97-E-954c85cc8128 |

## 默认日志与定位矩阵

| 业务位置 | 核对要求 | 现有机制与缺口 | 判定 | 证据节选 |
|---|---|---|---|---|
| service/SiteJob.java:9 SiteJob.syncDaily | 默认日志级别可见性 | 按唯一可见默认 INFO 阈值，直接日志 0 处可见、2 处低于阈值。需确认应用绑定、环境覆盖和采集过滤。 | 未满足 | R-639dbf2e97-E-322ee789f893 R-639dbf2e97-E-53d4c5e17768 |
| service/SiteJob.java:26 SiteJob.background | 默认日志级别可见性 | 按唯一可见默认 INFO 阈值，直接日志 0 处可见、1 处低于阈值。需确认应用绑定、环境覆盖和采集过滤。 | 未满足 | R-639dbf2e97-E-e2e1b65dbb8c R-639dbf2e97-E-ce29d8f842f2 |
| service/SiteJob.java:9 SiteJob.syncDaily | 失败路径与根因 | 可见局部机制，生效和分支完整性待核。推演提前返回或中止、异常传播或捕获、未调度、跳过与执行失败、外部超时或异常结果、写入失败或状态不一致。 | 证据不足，待确认 | R-639dbf2e97-E-322ee789f893 R-639dbf2e97-E-1e4f4fdbf660 |
| service/SiteJob.java:26 SiteJob.background | 失败路径与根因 | 需补匹配链或外部材料，不能据此认定缺失。推演异步未执行或执行失败、外部超时或异常结果。 | 证据不足，待确认 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 |
| service/SiteJob.java:9 SiteJob.syncDaily | 日志量和重复打印 | 可见局部机制，生效和分支完整性待核。存在关联或公共实现候选，未据此确认覆盖。 | 证据不足，待确认 | R-639dbf2e97-E-53d4c5e17768 R-639dbf2e97-E-c598e364bf13 |
| service/SiteJob.java:26 SiteJob.background | 日志量和重复打印 | 需补匹配链或外部材料，不能据此认定缺失。 | 证据不足，待确认 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-e2e1b65dbb8c |

日志字段限脱敏对象标识、关联 ID、阶段、原因分类、耗时、尝试次数和终态。禁止记录凭据、原始报文、个人数据和未脱敏参数。


| 建议位置 | 核对分支 | 事件 | 级别与限制 |
|---|---|---|---|
| service/SiteJob.java:12 SiteJob.syncDaily | 提前返回或中止、异常传播或捕获、未调度、跳过与执行失败、外部超时或异常结果、写入失败或状态不一致 | 关联业务终态与失败阶段，按批次统计成功和失败 | 成功或受控跳过 INFO，可恢复异常 WARN，最终失败 ERROR。已有等效事件时无需重复。 |
| service/SiteJob.java:26 SiteJob.background | 异步未执行或执行失败、外部超时或异常结果 | 关联业务终态与失败阶段，按批次统计成功和失败 | 成功或受控跳过 INFO，可恢复异常 WARN，最终失败 ERROR。已有等效事件时无需重复。 |


## 升级继承与回退

开发基线 6799f99512246d3c6d763ac5c4a1acff38ea893d，发布版 1f36ac78bd1a7d3f1c36992729f94af550c513a5。

文件线索仅表示材料可见。业务兼容性、运行时生效顺序与回退能力均待核实。

| 场景 | 现状 | 证据节选 | 判定 | 验证要点 |
|---|---|---|---|---|
| 全新安装 | 变更命中 1 处 | R-639dbf2e97-EX-ed2bbb6760e4 | 证据不足，待确认 | 从空库核对建表、初始值、索引及默认配置 |
| 相邻版本升级 | 变更命中 2 处 | R-639dbf2e97-EX-96e9320d07d0 R-639dbf2e97-EX-ed2bbb6760e4 R-639dbf2e97-EX-d3e8a9a068f7 | 证据不足，待确认 | 从有旧数据的最近发行版升级，检查非空字段、默认值、初始化及回填 |
| 跨版本升级 | 变更命中 2 处 | R-639dbf2e97-EX-96e9320d07d0 R-639dbf2e97-EX-ed2bbb6760e4 R-639dbf2e97-EX-d3e8a9a068f7 | 证据不足，待确认 | 逐个核对支持的起始版本与迁移顺序，补查遗漏脚本和前置条件 |
| 大数据量 | 变更命中 2 处 | R-639dbf2e97-EX-96e9320d07d0 R-639dbf2e97-EX-ed2bbb6760e4 R-639dbf2e97-EX-d3e8a9a068f7 | 证据不足，待确认 | 核对索引创建、表锁、批次、资源上限、暂停续跑和变更窗口 |
| 历史配置缺失 | 变更命中 6 处 | R-639dbf2e97-EX-72baeb9a5b78 R-639dbf2e97-EX-389c16f178a5 R-639dbf2e97-EX-f56e96a54abd | 证据不足，待确认 | 分别核对缺键、旧键、重复键、自定义值、环境覆盖及配置优先级 |
| 新旧版本混合运行 | 缺少对应材料，缺少相应发布版证据，需补目标材料 | 待补 | 证据不足，待确认 | 核对旧读新写、新读旧写、枚举与消息字段及生产消费顺序 |
| 升级中断 | 变更命中 2 处 | R-639dbf2e97-EX-96e9320d07d0 R-639dbf2e97-EX-ed2bbb6760e4 R-639dbf2e97-EX-d3e8a9a068f7 | 证据不足，待确认 | 核对部分成功后的重入、去重、断点和再次执行顺序 |
| 失败恢复 | 缺少对应材料，缺少相应发布版证据，需补目标材料 | 待补 | 证据不足，待确认 | 核对一致性恢复点、备份、补偿、恢复验证与重试限制 |
| 版本回退 | 缺少对应材料，缺少相应发布版证据，需补目标材料 | 待补 | 证据不足，待确认 | 核对旧实例读取新数据、恢复配置、不可逆迁移和禁止回退条件 |
| 界面与用户习惯 | 缺少前端证据，缺少相应发布版证据，需补目标材料 | 待补 | 证据不足，待确认 | 核对菜单、权限、个性化配置、收藏旧链接及引导方式，复走历史流程 |

## 专项静态补证

以下按命中点列出，旧版材料只供对照。状态仅针对可见片段，未作为新问题重复计数。

| 规则 | 位置 | 局部观察 | 判定 | 证据节选 |
|---|---|---|---|---|
| DFX-UP-001 | db/V2__site.sql:1 | 非空约束，检查存量空值、默认值、回填顺序及写入兼容 | 证据不足，待确认 | R-639dbf2e97-EX-96e9320d07d0 |
| DFX-UP-001 | db/V2__site.sql:2 | 建表或建索引线索，需独立确认新装脚本和存量升级路径 | 证据不足，待确认 | R-639dbf2e97-EX-ed2bbb6760e4 |
| DFX-UP-001 | db/V2__site.sql:2 | 历史表字段或约束变化，复核执行顺序、重复执行和大表锁影响 | 证据不足，待确认 | R-639dbf2e97-EX-ed2bbb6760e4 |
| DFX-IP-003 | service/SiteJob.java:4 | 存在连接或监听，按客户端参数约定核对端口、作用域、DNS、双栈回退 | 证据不足，待确认 | R-639dbf2e97-EX-ee27c3933efe |
| DFX-TIME-003 | service/SiteJob.java:10 | 发现时区来源，确认是否按站点加载及转换 | 证据不足，待确认 | R-639dbf2e97-EX-b6fd59b5f00c |
| DFX-TIME-003 | service/SiteJob.java:10 | 发现本地时间或周期调度，核实缺失或重复时刻采用的跳过、顺延和去重策略 | 证据不足，待确认 | R-639dbf2e97-EX-b6fd59b5f00c |
| DFX-IP-003 | service/SiteJob.java:15 | 存在连接或监听，按客户端参数约定核对端口、作用域、DNS、双栈回退 | 证据不足，待确认 | R-639dbf2e97-EX-f5a71b24e3ce |
| DFX-IP-003 | service/SiteJob.java:16 | 存在连接或监听，按客户端参数约定核对端口、作用域、DNS、双栈回退 | 证据不足，待确认 | R-639dbf2e97-EX-80e955e93b37 |
| DFX-IP-003 | service/SiteJob.java:28 | 存在连接或监听，按客户端参数约定核对端口、作用域、DNS、双栈回退 | 证据不足，待确认 | R-639dbf2e97-EX-69c46ea28325 |
| DFX-TIME-003 | service/application.properties:3 | 发现时区来源，确认是否按站点加载及转换 | 证据不足，待确认 | R-639dbf2e97-EX-d6a7f5421c88 |
| DFX-IP-001 | service/application.properties:4 | IPv6 纯地址。核对输入契约及比较规则 | 证据不足，待确认 | R-639dbf2e97-EX-142b43ee797f |
| DFX-IP-003 | service/application.properties:8 | 存在连接或监听，按客户端参数约定核对端口、作用域、DNS、双栈回退 | 证据不足，待确认 | R-639dbf2e97-EX-98cc89050c74 |
| DFX-UP-002 | service/application.properties:6 | 发布版同文件未检出该键，检查缺省行为和自定义值继承 | 证据不足，待确认 | R-639dbf2e97-EX-72baeb9a5b78 |
| DFX-UP-002 | service/application.properties:4 | 发布版同文件未检出该键，检查缺省行为和自定义值继承 | 证据不足，待确认 | R-639dbf2e97-EX-389c16f178a5 |
| DFX-UP-002 | service/application.properties:7 | 发布版同文件未检出该键，检查缺省行为和自定义值继承 | 证据不足，待确认 | R-639dbf2e97-EX-f56e96a54abd |
| DFX-UP-002 | service/application.properties:5 | 发布版同文件未检出该键，检查缺省行为和自定义值继承 | 证据不足，待确认 | R-639dbf2e97-EX-27d0b701fe06 |
| DFX-UP-002 | service/application.properties:8 | 发布版同文件未检出该键，检查缺省行为和自定义值继承 | 证据不足，待确认 | R-639dbf2e97-EX-5765ada6fc68 |
| DFX-UP-002 | service/application.properties:3 | 发布版同文件未检出该键，检查缺省行为和自定义值继承 | 证据不足，待确认 | R-639dbf2e97-EX-f139f2e95b2b |
| DFX-I18N-001 | service/messages_en.properties:1 | 所选中英文资源的显式占位符不一致，核实格式化器及参数绑定 | 未满足 | R-639dbf2e97-EX-61f755e39755 R-639dbf2e97-EX-1c83551af425 |
| DFX-TIME-003 | service/SiteJob.java:10 | 按可见配置离线推演 2025 年日历，短日 1 天、长日 1 天，指定时刻缺失 1 天、重复 1 天。调度器的处理策略及站点覆盖待核 | 证据不足，待确认 | R-639dbf2e97-EX-b6fd59b5f00c R-639dbf2e97-EX-f139f2e95b2b |

## 仍需哪些材料

- DFX-AUD-002 核对操作者、时间、来源、对象、动作、结果、失败原因、脱敏摘要、关联标识、事务提交和异步终态
- DFX-IP-001 核对字段契约、值解析、比较、去重及缓存键
- DFX-IP-002 追 ORM、迁移、数据库查询和展示
- DFX-IP-003 区分 URI、SSH 直连、SCP/SFTP 主机路径与库的独立 host 参数
- DFX-LOG-002 回查提前返回、异常链、统一处理器、状态与超时，区分未调度和执行失败
- DFX-PERF-001 按批次大小、并发、解压和保留窗口核算空间
- DFX-REL-001 追唯一约束、幂等记录、锁、确认位点及漏调度补跑
- DFX-REL-002 回查客户端配置、重试边界与最终失败路径
- DFX-REL-003 追代理调用、提交回滚、分批、异步发出与补偿边界
- DFX-SEC-001 追 DTO 绑定、校验组和调用次序，比较前后约束与外部响应落库路径
- DFX-SEC-002 核对过滤链、拦截器匹配范围、调用主体与资源归属检查
- DFX-SEC-003 追踪受控引用、证书校验、访问范围、失败清理和变更恢复

## 变更追踪表

每行对应一个场景和一条规则。未满足仅限表中具体子条件，优先复核本次退化。

| 变更位置 | 业务动作 | 触发项与理由 | 已有机制 | 证据节选 | 判定 | 归因 | 建议 |
|---|---|---|---|---|---|---|---|
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-AUD-001 入口绑定到统一操作审计 · 异步任务、文件传输或落地、第三方或他人信息获取 | 异步入口未沿用该方法注解路径，需核对主体传递与任务终态。仅对该切点作结论，网关、其他审计服务和业务适用性待核。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-954c85cc8128 | 未满足 | 本次新增缺口 | 复用已验证的统一审计入口，明确系统任务和异步执行者 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-LOG-001 默认日志级别可见性 · 返回或中止分支、外部连接或调用、异常路径、文件传输或落地、日志事件、周期调度、第三方或他人信息获取、数据写入或状态转换 | 按唯一可见默认 INFO 阈值，直接日志 0 处可见、2 处低于阈值。需确认应用绑定、环境覆盖和采集过滤。 | R-639dbf2e97-E-322ee789f893 R-639dbf2e97-E-53d4c5e17768 | 未满足 | 本次新增缺口 | 只在关键决策或终态补充必要的 INFO、WARN 或 ERROR 事件，已有可用记录时不重复打印 |
| service/messages_en.properties:1  | 新增 · 语言资源 | DFX-I18N-001 资源键与占位符 · 语言资源 | 所选中英文资源的显式占位符不一致，核实格式化器及参数绑定 | R-639dbf2e97-EX-61f755e39755 R-639dbf2e97-EX-1c83551af425 | 未满足 | 本次新增缺口 | 两种语言共用键及参数契约，声明缺失时回退 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-LOG-001 默认日志级别可见性 · 异步任务、外部连接或调用、文件传输或落地、日志事件、第三方或他人信息获取 | 按唯一可见默认 INFO 阈值，直接日志 0 处可见、1 处低于阈值。需确认应用绑定、环境覆盖和采集过滤。 | R-639dbf2e97-E-e2e1b65dbb8c R-639dbf2e97-E-ce29d8f842f2 | 未满足 | 本次新增缺口 | 只在关键决策或终态补充必要的 INFO、WARN 或 ERROR 事件，已有可用记录时不重复打印 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-AUD-002 操作内容与最终结果 · 操作审计、文件传输或落地、周期调度、第三方或他人信息获取、数据写入或状态转换 | 可见局部机制，生效和分支完整性待核。存在关联或公共实现候选，未据此确认覆盖。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-7df226870bf6 | 证据不足，待确认 | 无法归因 | 核对操作者、时间、来源、对象、动作、结果、失败原因、脱敏摘要、关联标识、事务提交和异步终态 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-IP-001 地址输入、比较和去重 · 地址与端口、外部连接或调用 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 核对字段契约、值解析、比较、去重及缓存键 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-IP-002 地址存储与历史兼容 · 地址与端口、外部连接或调用 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 追 ORM、迁移、数据库查询和展示 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-IP-003 连接语法与双栈 · 地址与端口、外部连接或调用 | 存在连接或监听，按客户端参数约定核对端口、作用域、DNS、双栈回退 | R-639dbf2e97-EX-f5a71b24e3ce R-639dbf2e97-EX-80e955e93b37 | 证据不足，待确认 | 无法归因 | 区分 URI、SSH 直连、SCP/SFTP 主机路径与库的独立 host 参数 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-LOG-002 失败路径与根因 · 返回或中止分支、外部连接或调用、异常路径、文件传输或落地、日志事件、周期调度、第三方或他人信息获取、数据写入或状态转换 | 可见局部机制，生效和分支完整性待核。推演提前返回或中止、异常传播或捕获、未调度、跳过与执行失败、外部超时或异常结果、写入失败或状态不一致。 | R-639dbf2e97-E-322ee789f893 R-639dbf2e97-E-1e4f4fdbf660 | 证据不足，待确认 | 无法归因 | 回查提前返回、异常链、统一处理器、状态与超时，区分未调度和执行失败 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-PERF-001 磁盘容量、临时文件和清理 · 文件传输或落地 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 按批次大小、并发、解压和保留窗口核算空间 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-REL-001 互斥、幂等和漏执行 · 外部连接或调用、周期调度、数据写入或状态转换 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 追唯一约束、幂等记录、锁、确认位点及漏调度补跑 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-REL-002 超时、重试和失败恢复 · 外部连接或调用、异常路径、文件传输或落地、周期调度、数据写入或状态转换 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 回查客户端配置、重试边界与最终失败路径 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-REL-003 事务与部分失败 · 数据写入或状态转换 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 追代理调用、提交回滚、分批、异步发出与补偿边界 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-SEC-001 输入与外部数据校验 · 文件传输或落地、第三方或他人信息获取 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 追 DTO 绑定、校验组和调用次序，比较前后约束与外部响应落库路径 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-SEC-002 身份和资源权限 · 第三方或他人信息获取 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 核对过滤链、拦截器匹配范围、调用主体与资源归属检查 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-SEC-003 认证与凭据生命周期 · 凭据引用、外部连接或调用 | 可见局部机制，生效和分支完整性待核。存在关联或公共实现候选，未据此确认覆盖。 | R-639dbf2e97-E-b27701185618 R-639dbf2e97-E-7eb954a0ffcc | 证据不足，待确认 | 无法归因 | 追踪受控引用、证书校验、访问范围、失败清理和变更恢复 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-SEC-004 用途、字段与脱敏 · 凭据引用、异常路径、文件传输或落地、日志事件、第三方或他人信息获取 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 核对字段白名单、脱敏顺序及异常兜底 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-SEC-005 文件和运行身份 · 文件传输或落地 | 可见局部机制，生效和分支完整性待核。 | R-639dbf2e97-E-7fbda18863be R-639dbf2e97-E-69fed3c4015c | 证据不足，待确认 | 无法归因 | 核实安全创建、复制、解压、移动、升级继承与系统默认权限 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-SEC-006 数据和命令参数边界 · 数据写入或状态转换 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 只读核对 ORM、驱动绑定、排序映射与进程 API 入参 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-SEC-007 Web 交互边界 · 外部连接或调用 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 对照网关和应用路由配置，核实浏览器、服务间调用及跳转约定 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-TIME-003 站点时间与夏令时 · 周期调度、时区或日历时间 | 发现时区来源，确认是否按站点加载及转换。发现本地时间或周期调度，核实缺失或重复时刻采用的跳过、顺延和去重策略 | R-639dbf2e97-EX-b6fd59b5f00c R-639dbf2e97-EX-f139f2e95b2b | 证据不足，待确认 | 无法归因 | 追时区来源、客户端与数据库转换、秒毫秒及自然日边界 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-UP-003 契约、异常码与新旧混部 · 数据写入或状态转换 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 对照发布版接口、读写方、旧文件及灰度矩阵 |
| db/V2__site.sql:1  | 新增 · 表结构含非空约束 | DFX-UP-001 历史数据与结构迁移 · 迁移脚本、表、字段或索引变更 | 非空约束，检查存量空值、默认值、回填顺序及写入兼容。建表或建索引线索，需独立确认新装脚本和存量升级路径 | R-639dbf2e97-EX-96e9320d07d0 R-639dbf2e97-EX-ed2bbb6760e4 | 证据不足，待确认 | 无法归因 | 对照发布版建表、迁移、初始化、唯一冲突与历史空值 |
| db/V2__site.sql:1  | 新增 · 表结构含非空约束 | DFX-UP-003 契约、异常码与新旧混部 · 表、字段或索引变更 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-2abe3dd794ff | 证据不足，待确认 | 无法归因 | 对照发布版接口、读写方、旧文件及灰度矩阵 |
| db/V2__site.sql:1  | 新增 · 表结构含非空约束 | DFX-UP-005 回退前提 · 迁移脚本、表、字段或索引变更 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-2abe3dd794ff | 证据不足，待确认 | 无法归因 | 对照回退步骤、快照和新旧格式兼容性 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-AUD-002 操作内容与最终结果 · 异步任务、文件传输或落地、第三方或他人信息获取 | 需补匹配链或外部材料，不能据此认定缺失。存在关联或公共实现候选，未据此确认覆盖。 | R-639dbf2e97-E-7df226870bf6 R-639dbf2e97-E-f736f97195fa | 证据不足，待确认 | 无法归因 | 核对操作者、时间、来源、对象、动作、结果、失败原因、脱敏摘要、关联标识、事务提交和异步终态 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-IP-001 地址输入、比较和去重 · 外部连接或调用 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 核对字段契约、值解析、比较、去重及缓存键 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-IP-002 地址存储与历史兼容 · 外部连接或调用 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 追 ORM、迁移、数据库查询和展示 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-IP-003 连接语法与双栈 · 外部连接或调用 | 存在连接或监听，按客户端参数约定核对端口、作用域、DNS、双栈回退 | R-639dbf2e97-EX-69c46ea28325 R-639dbf2e97-E-f736f97195fa | 证据不足，待确认 | 无法归因 | 区分 URI、SSH 直连、SCP/SFTP 主机路径与库的独立 host 参数 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-LOG-002 失败路径与根因 · 异步任务、外部连接或调用、文件传输或落地、日志事件、第三方或他人信息获取 | 需补匹配链或外部材料，不能据此认定缺失。推演异步未执行或执行失败、外部超时或异常结果。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 回查提前返回、异常链、统一处理器、状态与超时，区分未调度和执行失败 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-PERF-001 磁盘容量、临时文件和清理 · 文件传输或落地 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 按批次大小、并发、解压和保留窗口核算空间 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-REL-001 互斥、幂等和漏执行 · 异步任务、外部连接或调用 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 追唯一约束、幂等记录、锁、确认位点及漏调度补跑 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-REL-002 超时、重试和失败恢复 · 异步任务、外部连接或调用、文件传输或落地 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 回查客户端配置、重试边界与最终失败路径 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-SEC-001 输入与外部数据校验 · 文件传输或落地、第三方或他人信息获取 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 追 DTO 绑定、校验组和调用次序，比较前后约束与外部响应落库路径 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-SEC-002 身份和资源权限 · 第三方或他人信息获取 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 核对过滤链、拦截器匹配范围、调用主体与资源归属检查 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-SEC-003 认证与凭据生命周期 · 外部连接或调用 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 追踪受控引用、证书校验、访问范围、失败清理和变更恢复 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-SEC-004 用途、字段与脱敏 · 文件传输或落地、日志事件、第三方或他人信息获取 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 核对字段白名单、脱敏顺序及异常兜底 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-SEC-005 文件和运行身份 · 文件传输或落地 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 核实安全创建、复制、解压、移动、升级继承与系统默认权限 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-SEC-007 Web 交互边界 · 外部连接或调用 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 对照网关和应用路由配置，核实浏览器、服务间调用及跳转约定 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-TIME-003 站点时间与夏令时 · 异步任务 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-f736f97195fa | 证据不足，待确认 | 无法归因 | 追时区来源、客户端与数据库转换、秒毫秒及自然日边界 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-EVO-001 公共机制影响面 · 配置键或默认值 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-4b10d4255d85 R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 比对调用者、切点、过滤链、灰度配置与依赖注入 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-IP-001 地址输入、比较和去重 · 地址与端口 | IPv6 纯地址。核对输入契约及比较规则 | R-639dbf2e97-EX-142b43ee797f R-639dbf2e97-E-4b10d4255d85 | 证据不足，待确认 | 无法归因 | 核对字段契约、值解析、比较、去重及缓存键 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-IP-002 地址存储与历史兼容 · 地址与端口 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-4b10d4255d85 R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 追 ORM、迁移、数据库查询和展示 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-IP-003 连接语法与双栈 · 地址与端口 | 存在连接或监听，按客户端参数约定核对端口、作用域、DNS、双栈回退 | R-639dbf2e97-EX-98cc89050c74 R-639dbf2e97-E-4b10d4255d85 | 证据不足，待确认 | 无法归因 | 区分 URI、SSH 直连、SCP/SFTP 主机路径与库的独立 host 参数 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-SEC-003 认证与凭据生命周期 · 凭据引用 | 可见局部机制，生效和分支完整性待核。 | R-639dbf2e97-E-7eb954a0ffcc R-639dbf2e97-E-4b10d4255d85 | 证据不足，待确认 | 无法归因 | 追踪受控引用、证书校验、访问范围、失败清理和变更恢复 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-SEC-004 用途、字段与脱敏 · 凭据引用 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-4b10d4255d85 R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 核对字段白名单、脱敏顺序及异常兜底 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-TIME-003 站点时间与夏令时 · 时区或日历时间 | 发现时区来源，确认是否按站点加载及转换 | R-639dbf2e97-EX-d6a7f5421c88 R-639dbf2e97-E-4b10d4255d85 | 证据不足，待确认 | 无法归因 | 追时区来源、客户端与数据库转换、秒毫秒及自然日边界 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-UP-002 旧配置继承与优先级 · 配置键或默认值 | 发布版同文件未检出该键，检查缺省行为和自定义值继承 | R-639dbf2e97-EX-72baeb9a5b78 R-639dbf2e97-EX-389c16f178a5 | 证据不足，待确认 | 无法归因 | 对照发布版键、部署覆盖和配置绑定 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-UP-003 契约、异常码与新旧混部 · 配置键或默认值 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-4b10d4255d85 R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 对照发布版接口、读写方、旧文件及灰度矩阵 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-UP-005 回退前提 · 配置键或默认值 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-4b10d4255d85 R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 对照回退步骤、快照和新旧格式兼容性 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-EVO-003 扩展与多实例 · 周期调度 | 需补匹配链或外部材料，不能据此认定缺失。存在关联或公共实现候选，未据此确认覆盖。 | R-639dbf2e97-E-a3780bd117d2 R-639dbf2e97-E-69fed3c4015c | 证据不足，待确认 | 无法归因 | 比较类型分支和共享状态的变化范围 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-I18N-002 文本、编码与区域格式 · 文件传输或落地 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 追文件输入输出、字段容量、日期数字和货币格式 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-LOG-003 日志量和重复打印 · 返回或中止分支、异常路径、日志事件 | 可见局部机制，生效和分支完整性待核。存在关联或公共实现候选，未据此确认覆盖。 | R-639dbf2e97-E-53d4c5e17768 R-639dbf2e97-E-c598e364bf13 | 证据不足，待确认 | 无法归因 | 比较循环体、重试、调用方和统一处理器的事件粒度 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-OPS-001 可观测性、健康度与可测试性 · 外部连接或调用、周期调度、数据写入或状态转换 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 追客户端与调度边界、指标维度和告警路由 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-PERF-002 批量性能和资源释放 · 外部连接或调用、数据写入或状态转换 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 追分页、批次、连接归还、索引与部署规格 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-RET-001 集中留存与本地老化边界 · 操作审计、返回或中止分支、异常路径、日志事件 | 集中平台的路由匹配、保留和删除证明待补。应用滚动不证明远端留存。 | R-639dbf2e97-E-69fed3c4015c R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 复用本次日志老化证据，核实写入目标、滚动、删除执行者和集中平台规则 |
| service/messages_en.properties:1  | 新增 · 语言资源 | DFX-I18N-002 文本、编码与区域格式 · 语言资源 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-c598e364bf13 R-639dbf2e97-E-bd5a25ac707d | 证据不足，待确认 | 无法归因 | 追文件输入输出、字段容量、日期数字和货币格式 |
| db/V2__site.sql:1  | 新增 · 表结构含非空约束 | DFX-PERF-002 批量性能和资源释放 · 表、字段或索引变更 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-2abe3dd794ff | 证据不足，待确认 | 无法归因 | 追分页、批次、连接归还、索引与部署规格 |
| db/V2__site.sql:1  | 新增 · 表结构含非空约束 | DFX-UP-004 界面与使用习惯 · 表、字段或索引变更 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-2abe3dd794ff | 证据不足，待确认 | 无法归因 | 比对旧入口、前端资源和后台权限 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-I18N-002 文本、编码与区域格式 · 文件传输或落地 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 追文件输入输出、字段容量、日期数字和货币格式 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-LOG-003 日志量和重复打印 · 日志事件 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-e2e1b65dbb8c | 证据不足，待确认 | 无法归因 | 比较循环体、重试、调用方和统一处理器的事件粒度 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-OPS-001 可观测性、健康度与可测试性 · 异步任务、外部连接或调用 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 追客户端与调度边界、指标维度和告警路由 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-PERF-002 批量性能和资源释放 · 异步任务、外部连接或调用 | 需补匹配链或外部材料，不能据此认定缺失。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-da090212e041 | 证据不足，待确认 | 无法归因 | 追分页、批次、连接归还、索引与部署规格 |
| service/SiteJob.java:26 SiteJob.background | 新增 · 异步处理、通过 SFTP 获取第三方文件 | DFX-RET-001 集中留存与本地老化边界 · 日志事件 | 集中平台的路由匹配、保留和删除证明待补。应用滚动不证明远端留存。 | R-639dbf2e97-E-f736f97195fa R-639dbf2e97-E-e2e1b65dbb8c | 证据不足，待确认 | 无法归因 | 复用本次日志老化证据，核实写入目标、滚动、删除执行者和集中平台规则 |
| service/application.properties:1  | 调整 · 地址与端口、配置键或默认值、凭据引用、时区或日历时间 | DFX-UP-004 界面与使用习惯 · 配置键或默认值 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-4b10d4255d85 R-639dbf2e97-E-ce29d8f842f2 | 证据不足，待确认 | 无法归因 | 比对旧入口、前端资源和后台权限 |
| service/SiteJob.java:9 SiteJob.syncDaily | 新增 · 按站点时间调度、通过 SFTP 获取第三方文件、写入或更新状态、含中止分支 | DFX-AUD-001 入口绑定到统一操作审计 · 操作审计、文件传输或落地、周期调度、第三方或他人信息获取、数据写入或状态转换 | 入口注解与已声明的统一切面精确匹配，可见同包扫描、代理、运行期保留、放行和写入。仅确认静态绑定，运行与事务结果另核。 | R-639dbf2e97-E-7df226870bf6 R-639dbf2e97-E-954c85cc8128 | 已满足 | 本次新增覆盖 | 保留现有绑定 |

## 证据位置

| 证据编号 | 位置 | 配置键 | 版本 | 静态观察 |
|---|---|---|---|---|
| R-639dbf2e97-EX-96e9320d07d0 | db/V2__site.sql:1  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-ed2bbb6760e4 | db/V2__site.sql:2  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-ee27c3933efe | service/SiteJob.java:4  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-b6fd59b5f00c | service/SiteJob.java:10  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-f5a71b24e3ce | service/SiteJob.java:15  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-80e955e93b37 | service/SiteJob.java:16  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-69c46ea28325 | service/SiteJob.java:28  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-d6a7f5421c88 | service/application.properties:3  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-142b43ee797f | service/application.properties:4  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-98cc89050c74 | service/application.properties:8  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-72baeb9a5b78 | service/application.properties:6  | site.downloadDir | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-389c16f178a5 | service/application.properties:4  | site.host | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-f56e96a54abd | service/application.properties:7  | 受保护键 | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-27d0b701fe06 | service/application.properties:5  | site.port | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-5765ada6fc68 | service/application.properties:8  | site.protocol | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-f139f2e95b2b | service/application.properties:3  | site.timezone | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-61f755e39755 | service/messages_en.properties:1  | sync.failed | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-1c83551af425 | service/messages_zh.properties:1  | sync.failed | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-d3e8a9a068f7 | db/V1__history.sql:1  |  | 1f36ac78bd1a7d3f1c36992729f94af550c513a5 | 专项补证 |
| R-639dbf2e97-EX-b1bfd4aebf2f | db/V1__history.sql:1  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-EX-18c51ffa506b | service/application.properties:1  |  | 1f36ac78bd1a7d3f1c36992729f94af550c513a5 | 专项补证 |
| R-639dbf2e97-EX-9cf8befc66da | service/application.properties:1  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 专项补证 |
| R-639dbf2e97-E-2abe3dd794ff | db/V2__site.sql:1  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 当前路径、迁移脚本、表、字段或索引变更、当前变更行 |
| R-639dbf2e97-E-f736f97195fa | service/SiteJob.java:26 SiteJob.background |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 当前路径、异步任务、当前变更行、未命中当前已知切点的声明、异步未执行或执行失败 |
| R-639dbf2e97-E-da090212e041 | service/SiteJob.java:28 SiteJob.background |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 外部连接或调用、文件传输或落地、第三方或他人信息获取、外部超时或异常结果 |
| R-639dbf2e97-E-e2e1b65dbb8c | service/SiteJob.java:29 SiteJob.background |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 日志事件、DEBUG 级事件 |
| R-639dbf2e97-E-7df226870bf6 | service/AuditAspect.java:2  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 发现切面类，单独不足以证明生效、公共机制候选，未证明覆盖该入口 |
| R-639dbf2e97-E-954c85cc8128 | service/AuditAspect.java:8 AuditAspect.trace |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 精确方法注解切点 |
| R-639dbf2e97-E-6ba28afa6a24 | service/AuditAspect.java:3  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 切面容器注册 |
| R-639dbf2e97-E-9d00bc42635c | service/SiteJob.java:2  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 入口容器注册 |
| R-639dbf2e97-E-22df512fbd6f | service/App.java:2  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 包扫描入口 |
| R-639dbf2e97-E-700d1b34be34 | service/App.java:3  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 静态代理开关 |
| R-639dbf2e97-E-d8bc55a654a3 | service/Audited.java:2  |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 注解运行期保留 |
| R-639dbf2e97-E-f428d4619ebe | service/AuditAspect.java:12 AuditAspect.trace |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 审计写入 |
| R-639dbf2e97-E-e4a170fa4dda | service/AuditAspect.java:11 AuditAspect.trace |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 调用目标 |
| R-639dbf2e97-E-ce29d8f842f2 | service/application.properties:1  | logging.level.root | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 默认日志阈值 INFO、显式键或表名对应、当前路径、配置键或默认值 |
| R-639dbf2e97-E-410536157f1c | service/application.properties:1  | logging.level.root | 6799f99512246d3c6d763ac5c4a1acff38ea893d | 原有默认日志级别 INFO、开发基线、配置键或默认值 |
| R-639dbf2e97-E-69fed3c4015c | service/SiteJob.java:9 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 当前路径、操作审计、当前变更行、入口注解文字对应、本地或关联机制线索，需核对生效路径 |
| R-639dbf2e97-E-82e753a40c09 | service/SiteJob.java:15 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 地址与端口、凭据引用、外部连接或调用、外部超时或异常结果 |
| R-639dbf2e97-E-1e4f4fdbf660 | service/SiteJob.java:12 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 返回或中止分支、提前返回或中止 |
| R-639dbf2e97-E-8cc4045a33d5 | service/SiteJob.java:20 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 异常路径、异常传播或捕获 |
| R-639dbf2e97-E-7fbda18863be | service/SiteJob.java:13 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 文件传输或落地、本地或关联机制线索，需核对生效路径 |
| R-639dbf2e97-E-322ee789f893 | service/SiteJob.java:19 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 日志事件、DEBUG 级事件、本地或关联机制线索，需核对生效路径 |
| R-639dbf2e97-E-b27701185618 | service/SiteJob.java:10 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 周期调度、时区或日历时间、未调度、跳过与执行失败、本地或关联机制线索，需核对生效路径 |
| R-639dbf2e97-E-141973504d7b | service/SiteJob.java:16 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 第三方或他人信息获取 |
| R-639dbf2e97-E-1d195c5b98ed | service/SiteJob.java:18 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 数据写入或状态转换、写入失败或状态不一致 |
| R-639dbf2e97-E-c598e364bf13 | service/messages_en.properties:1  | sync.failed | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 显式键或表名对应、本地或关联机制线索，需核对生效路径、当前路径、语言资源、当前变更行 |
| R-639dbf2e97-E-bd5a25ac707d | service/messages_zh.properties:1  | sync.failed | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 对照资源 |
| R-639dbf2e97-E-53d4c5e17768 | service/SiteJob.java:21 SiteJob.syncDaily |  | 524170cae168cbdc14c90b2bfd044645a2c6a211 | DEBUG 级事件、本地或关联机制线索，需核对生效路径 |
| R-639dbf2e97-E-a3780bd117d2 | service/application.properties:8  | site.protocol | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 本地或关联机制线索，需核对生效路径 |
| R-639dbf2e97-E-7eb954a0ffcc | service/application.properties:7  | 受保护键 | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 本地或关联机制线索，需核对生效路径、凭据引用 |
| R-639dbf2e97-E-07f43d86c126 | service/application.properties:4  | site.host | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 地址与端口 |
| R-639dbf2e97-E-4b10d4255d85 | service/application.properties:3  | site.timezone | 524170cae168cbdc14c90b2bfd044645a2c6a211 | 时区或日历时间、当前变更行 |

## 范围与局限

Python 以 AST 定位，Java 使用词法方法范围。只沿唯一可辨的同语言直接调用与显式键引用补证。动态代理、跨语言协议、运行开关和外部平台需按证据单独核实。

规则集摘要 edf65d02b691a5c1，生效维度 audit、diagnosis、evolution、globalization、ipv6、operations、performance、reliability、retention、security、upgrade。规则版本、计数与原始证据索引见 JSON。

- 自动选取可达发布标签作继承候选，请核对是否实际发布。

### 解析降级

| 位置 | 原因 |
|---|---|
| service/Audited.java | Java 词法未定位方法，按文件核对 |
| service/Audited.java | Java 词法未定位方法，按文件核对 |
