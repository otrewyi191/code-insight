# DFx 变更评审

仓库 R-639dbf2e97 · 开发基线 97bbbc3a92363490887c7ac754b699dc7169d127 · 目标 ef452b71c41430d9a448b489fe049684bbcfa674

共 5 个场景与规则组合。适用候选 5，静态子项有判定 1，待确认 4，合并后问题线索 1 项。

规则为参考基线。命中只表示要检查，静态子项的判定不代表运行时或整项合规。未知项未计作通过。

[完整判定与证据索引](dfx.json)

## 评审摘要

1. **行为与影响**　SiteJob.syncDaily 调整 · 操作审计绑定、原有逻辑或约束移除候选
2. **触发原因**　操作审计、原有逻辑或约束移除候选。各维度组合数为 audit 2、evolution 1、upgrade 1、retention 1。
3. **现有机制**　尚未核实完整绑定，局部候选与反证见下表。
4. **变化归因**　已有机制退化 1、无法归因 4。
5. **优先处理**　入口绑定到统一操作审计 复用已验证的统一审计入口，明确系统任务和异步执行者

## 静态子项待业务复核

| 问题编号 | 影响场景 | 子项及归因 | 风险 | 优先级 | 影响 | 最小建议 | 验收 |
|---|---|---|---|---|---|---|---|
| R-639dbf2e97-F-ccee50a9174b | SiteJob.syncDaily | 入口绑定到统一操作审计 · 已有机制退化 | 高 | P1 | 重要操作无法追溯到发起者与最终结果 | 复用已验证的统一审计入口，明确系统任务和异步执行者 | 写操作、敏感读取、传输、任务启停、登录退出和配置变更均有可复核的绑定或等效路径 |

## 操作审计覆盖矩阵

| 业务位置 | 核对要求 | 现有机制与缺口 | 判定 | 证据节选 |
|---|---|---|---|---|
| service/SiteJob.java:10 SiteJob.syncDaily | 入口绑定到统一操作审计 | 入口未标注该方法注解，当前统一切点不能覆盖。仅对该切点作结论，网关、其他审计服务和业务适用性待核。 | 未满足 | R-639dbf2e97-E-c53c83d1a9a3 R-639dbf2e97-E-ebe0a594df90 |
| service/SiteJob.java:10 SiteJob.syncDaily | 操作内容与最终结果 | 需补匹配链或外部材料，不能据此认定缺失。存在关联或公共实现候选，未据此确认覆盖。 | 证据不足，待确认 | R-639dbf2e97-E-5fa64d07fd13 R-639dbf2e97-E-2d8646e8a5b7 |


## 升级继承与回退

开发基线 97bbbc3a92363490887c7ac754b699dc7169d127，发布版 1f36ac78bd1a7d3f1c36992729f94af550c513a5。

文件线索仅表示材料可见。业务兼容性、运行时生效顺序与回退能力均待核实。

| 场景 | 现状 | 证据节选 | 判定 | 验证要点 |
|---|---|---|---|---|
| 全新安装 | 缺少对应材料，需补目标材料 | 待补 | 证据不足，待确认 | 从空库核对建表、初始值、索引及默认配置 |
| 相邻版本升级 | 仅文件线索 | R-639dbf2e97-EX-d3e8a9a068f7 R-639dbf2e97-EX-524955c7a968 R-639dbf2e97-EX-83fddda58f3b | 证据不足，待确认 | 从有旧数据的最近发行版升级，检查非空字段、默认值、初始化及回填 |
| 跨版本升级 | 仅文件线索 | R-639dbf2e97-EX-d3e8a9a068f7 R-639dbf2e97-EX-524955c7a968 R-639dbf2e97-EX-83fddda58f3b | 证据不足，待确认 | 逐个核对支持的起始版本与迁移顺序，补查遗漏脚本和前置条件 |
| 大数据量 | 仅文件线索 | R-639dbf2e97-EX-d3e8a9a068f7 R-639dbf2e97-EX-524955c7a968 R-639dbf2e97-EX-83fddda58f3b | 证据不足，待确认 | 核对索引创建、表锁、批次、资源上限、暂停续跑和变更窗口 |
| 历史配置缺失 | 仅文件线索 | R-639dbf2e97-EX-18c51ffa506b R-639dbf2e97-EX-3d8c8ca83e98 | 证据不足，待确认 | 分别核对缺键、旧键、重复键、自定义值、环境覆盖及配置优先级 |
| 新旧版本混合运行 | 缺少对应材料，缺少相应发布版证据，需补目标材料 | 待补 | 证据不足，待确认 | 核对旧读新写、新读旧写、枚举与消息字段及生产消费顺序 |
| 升级中断 | 仅文件线索 | R-639dbf2e97-EX-d3e8a9a068f7 R-639dbf2e97-EX-524955c7a968 R-639dbf2e97-EX-83fddda58f3b | 证据不足，待确认 | 核对部分成功后的重入、去重、断点和再次执行顺序 |
| 失败恢复 | 缺少对应材料，缺少相应发布版证据，需补目标材料 | 待补 | 证据不足，待确认 | 核对一致性恢复点、备份、补偿、恢复验证与重试限制 |
| 版本回退 | 缺少对应材料，缺少相应发布版证据，需补目标材料 | 待补 | 证据不足，待确认 | 核对旧实例读取新数据、恢复配置、不可逆迁移和禁止回退条件 |
| 界面与用户习惯 | 缺少前端证据，缺少相应发布版证据，需补目标材料 | 待补 | 证据不足，待确认 | 核对菜单、权限、个性化配置、收藏旧链接及引导方式，复走历史流程 |

## 仍需哪些材料

- DFX-AUD-002 核对操作者、时间、来源、对象、动作、结果、失败原因、脱敏摘要、关联标识、事务提交和异步终态
- DFX-EVO-002 比对移除位置、新入口和历史依赖
- DFX-UP-005 对照回退步骤、快照和新旧格式兼容性
- DFX-RET-001 复用本次日志老化证据，核实写入目标、滚动、删除执行者和集中平台规则

## 变更追踪表

每行对应一个场景和一条规则。未满足仅限表中具体子条件，优先复核本次退化。

| 变更位置 | 业务动作 | 触发项与理由 | 已有机制 | 证据节选 | 判定 | 归因 | 建议 |
|---|---|---|---|---|---|---|---|
| service/SiteJob.java:10 SiteJob.syncDaily | 调整 · 操作审计绑定、原有逻辑或约束移除候选 | DFX-AUD-001 入口绑定到统一操作审计 · 操作审计 | 入口未标注该方法注解，当前统一切点不能覆盖。仅对该切点作结论，网关、其他审计服务和业务适用性待核。 | R-639dbf2e97-E-c53c83d1a9a3 R-639dbf2e97-E-ebe0a594df90 | 未满足 | 已有机制退化 | 复用已验证的统一审计入口，明确系统任务和异步执行者 |
| service/SiteJob.java:10 SiteJob.syncDaily | 调整 · 操作审计绑定、原有逻辑或约束移除候选 | DFX-AUD-002 操作内容与最终结果 · 操作审计 | 需补匹配链或外部材料，不能据此认定缺失。存在关联或公共实现候选，未据此确认覆盖。 | R-639dbf2e97-E-5fa64d07fd13 R-639dbf2e97-E-2d8646e8a5b7 | 证据不足，待确认 | 无法归因 | 核对操作者、时间、来源、对象、动作、结果、失败原因、脱敏摘要、关联标识、事务提交和异步终态 |
| service/SiteJob.java:10 SiteJob.syncDaily | 调整 · 操作审计绑定、原有逻辑或约束移除候选 | DFX-EVO-002 移除与替代路径 · 原有逻辑或约束移除候选 | 旧路径存在的约束或处理动作已不可见，需核对是否迁移。 | R-639dbf2e97-E-2d8646e8a5b7 R-639dbf2e97-E-c53c83d1a9a3 | 证据不足，待确认 | 无法归因 | 比对移除位置、新入口和历史依赖 |
| service/SiteJob.java:10 SiteJob.syncDaily | 调整 · 操作审计绑定、原有逻辑或约束移除候选 | DFX-UP-005 回退前提 · 原有逻辑或约束移除候选 | 触发条件已定位，尚需核对端到端契约和运行材料。 | R-639dbf2e97-E-2d8646e8a5b7 R-639dbf2e97-E-c53c83d1a9a3 | 证据不足，待确认 | 无法归因 | 对照回退步骤、快照和新旧格式兼容性 |
| service/SiteJob.java:10 SiteJob.syncDaily | 调整 · 操作审计绑定、原有逻辑或约束移除候选 | DFX-RET-001 集中留存与本地老化边界 · 操作审计 | 集中平台的路由匹配、保留和删除证明待补。应用滚动不证明远端留存。 | R-639dbf2e97-E-2d8646e8a5b7 R-639dbf2e97-E-c53c83d1a9a3 | 证据不足，待确认 | 无法归因 | 复用本次日志老化证据，核实写入目标、滚动、删除执行者和集中平台规则 |

## 证据位置

| 证据编号 | 位置 | 配置键 | 版本 | 静态观察 |
|---|---|---|---|---|
| R-639dbf2e97-EX-d3e8a9a068f7 | db/V1__history.sql:1  |  | 1f36ac78bd1a7d3f1c36992729f94af550c513a5 | 专项补证 |
| R-639dbf2e97-EX-524955c7a968 | db/V1__history.sql:1  |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 专项补证 |
| R-639dbf2e97-EX-83fddda58f3b | db/V2__site.sql:1  |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 专项补证 |
| R-639dbf2e97-EX-18c51ffa506b | service/application.properties:1  |  | 1f36ac78bd1a7d3f1c36992729f94af550c513a5 | 专项补证 |
| R-639dbf2e97-EX-3d8c8ca83e98 | service/application.properties:1  |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 专项补证 |
| R-639dbf2e97-E-c53c83d1a9a3 | service/SiteJob.java:10 SiteJob.syncDaily |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 当前路径、未命中当前已知切点的声明、新路径 |
| R-639dbf2e97-E-2d8646e8a5b7 | service/SiteJob.java:9 SiteJob.syncDaily |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 开发基线、操作审计、旧变更行、入口注解文字对应、本地或关联机制线索，需核对生效路径、旧路径、旧路径移除候选 |
| R-639dbf2e97-E-a29560047919 | service/AuditAspect.java:2  |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 发现切面类，单独不足以证明生效、公共机制候选，未证明覆盖该入口 |
| R-639dbf2e97-E-59730ede0722 | service/AuditAspect.java:8 AuditAspect.trace |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 精确方法注解切点 |
| R-639dbf2e97-E-680b73f650f0 | service/AuditAspect.java:3  |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 切面容器注册 |
| R-639dbf2e97-E-004e5f27cbdc | service/SiteJob.java:2  |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 入口容器注册 |
| R-639dbf2e97-E-e5b49354ab55 | service/App.java:2  |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 包扫描入口 |
| R-639dbf2e97-E-d79956c92e63 | service/App.java:3  |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 静态代理开关 |
| R-639dbf2e97-E-83d549c307eb | service/Audited.java:2  |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 注解运行期保留 |
| R-639dbf2e97-E-2933f7f1fb00 | service/AuditAspect.java:12 AuditAspect.trace |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 审计写入 |
| R-639dbf2e97-E-993b01b57589 | service/AuditAspect.java:11 AuditAspect.trace |  | 97bbbc3a92363490887c7ac754b699dc7169d127 | 调用目标 |
| R-639dbf2e97-E-5fa64d07fd13 | service/AuditAspect.java:2  |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 发现切面类，单独不足以证明生效、公共机制候选，未证明覆盖该入口 |
| R-639dbf2e97-E-ebe0a594df90 | service/AuditAspect.java:8 AuditAspect.trace |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 精确方法注解切点 |
| R-639dbf2e97-E-d8a8765cc5c2 | service/AuditAspect.java:3  |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 切面容器注册 |
| R-639dbf2e97-E-de66c5edf45c | service/SiteJob.java:2  |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 入口容器注册 |
| R-639dbf2e97-E-8129eb978cf5 | service/App.java:2  |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 包扫描入口 |
| R-639dbf2e97-E-aba7ea7d760d | service/App.java:3  |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 静态代理开关 |
| R-639dbf2e97-E-5fd6ba3128ea | service/Audited.java:2  |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 注解运行期保留 |
| R-639dbf2e97-E-a045878454ba | service/AuditAspect.java:12 AuditAspect.trace |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 审计写入 |
| R-639dbf2e97-E-4d60615704ad | service/AuditAspect.java:11 AuditAspect.trace |  | ef452b71c41430d9a448b489fe049684bbcfa674 | 调用目标 |

## 范围与局限

Python 以 AST 定位，Java 使用词法方法范围。只沿唯一可辨的同语言直接调用与显式键引用补证。动态代理、跨语言协议、运行开关和外部平台需按证据单独核实。

规则集摘要 edf65d02b691a5c1，生效维度 audit、diagnosis、evolution、globalization、ipv6、operations、performance、reliability、retention、security、upgrade。规则版本、计数与原始证据索引见 JSON。

- 自动选取可达发布标签作继承候选，请核对是否实际发布。

### 解析降级

| 位置 | 原因 |
|---|---|
| service/Audited.java | Java 词法未定位方法，按文件核对 |
| service/Audited.java | Java 词法未定位方法，按文件核对 |
