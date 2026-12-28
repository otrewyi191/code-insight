# Code Insight 2.2.0 验收报告

2.2.0 在 Linux Python 3.12 上运行 65 项测试，Windows Python 3.13 跳过其中 2 项需要创建符号链接的测试，由 Linux 补验。完整包和六个独立包均检查解压调用与安装后调用。

本版增加 8 项回归测试，覆盖预检不落盘、单条精确定位与重试、依赖解锁及失败链、版本混用、任务分配、宿主文件交接与批次计时、静态策略、设计提纲和 DFx 信号。使用虚构数据验证协议，不从离线测试推算真实并发或项目耗时。

23 个虚构任务的协议对照包含 5 个错误引用、1 个损坏的 JSON 和 1 个受阻的下游任务。每个获准重试的任务第二次都返回正确数据。旧协议接收 17 项，新协议经过 6 次重试接收 23 项。该结果说明正确的重试可以恢复覆盖，真实子助手可能再次失败。

2.0.0 的 Windows 基线为 43 项，42 项通过、1 项符号链接测试因权限跳过。2.1.0 增加 14 项，Linux Python 3.12 通过全部 57 项，Windows Python 3.13 通过 55 项，另 2 项符号链接测试由 Linux 覆盖。

- 协议测试使用离线 JSON，覆盖 0、1、3、5、8 个任务，5+3 分批、依赖、降额、无工具回退、单次重试、缺损与重复回包、证据篡改、版本侧、跨仓隔离、串并行一致性和一轮反证复核。
- 端到端测试复用虚构样例。旧版范围、缓存、只读及脱敏断言继续运行。新增工作区和暂存区变动失效、中文空格路径、回包重放、已安装技能模板寻址与独立 ZIP 验证。
- 2.1.0 的 [Codex 原生试验](examples/swarm/dfx-review.md) 实际派发三个独立子助手，观察到三个执行区间重叠。三份结果通过核验，其中两项受运行证据限制。公司 CodeAgent 未实测，见[单条验收指令](docs/swarm.md)。离线协议测试不用于证明真实并发。

在 Git 克隆根目录复现本版测试和打包。

```powershell
python -B -m unittest discover -s tests -v
python -I -B tools/build.py
python -I -B tests/verify_packages.py
python -I -B tests/verify_packages.py --archive dist/code-insight-2.2.0.zip
python -I -B run.py check examples/submit examples/regression examples/benefit examples/site-review examples/swarm
python -I -B skills/code-insight/scripts/evidence.py check examples/result --root examples/order-demo
```

## 历史验收记录 · 2.0.0

> 本文和引用的测试输出保留了原始交付包的验收记录。当前提交的测试状态见 [GitHub Actions](https://github.com/otrewyi191/code-insight/actions/workflows/skills.yml)。从 Git 克隆目录复现时，请先按 [README](README.md) 构建，命令 C 的输入改为 `dist/code-insight.zip`。

**验证对象**　打包的 Python 脚本、SKILL 指令、11 个维度的 33 条内置参考规则、虚构 Java 与 Python 代码和 Git 历史。未读取用户公司的实际项目。

**执行环境**　Linux x86_64，Debian 13，Python 3.12.16，Git 2.56.1。脚本使用标准库，离线 Mermaid 验证使用本机已有的渲染器。测试工程只在隔离目录生成。本批 43 项 unittest 测试通过，另有独立安装、压缩包和规模实验。T01–T13 均有实际验证记录。覆盖的是下表列出的样例条件。

## 复现

在完整包目录执行。命令 C 的 ZIP 路径按实际保存位置修改。D 会新建规模样例和报告，输出 JSON 不能与已有文件重名。

```bash
python3 -B -m unittest discover -s tests -v
python3 -I -B tests/verify_packages.py
python3 -I -B tests/verify_packages.py --archive ../code-insight-2.0.0.zip
python3 -I -B tests/benchmark.py --pairs 1100 --output ../my-benchmark.json
python3 -I -B run.py check examples/submit examples/regression examples/benefit examples/site-review
python3 -I -B skills/code-insight/scripts/evidence.py check examples/result --root examples/order-demo
```

上面六条命令按顺序记为 A 至 F。详见 [自动测试结果](tests/unittest-results.txt)、[独立包结果](tests/independent-results.txt)、[DFx 机器期望](tests/expect-site.json)。开发中修正了无效提交错误回退、版本标识丢失、同一次改动双榜位置混用和复用时整份加载旧证据的问题，修正后复测。

## 验收清单

| 组 | 命令与预期 | 实际结果 | 结论 |
|---|---|---|---|
| T01 | A、E、F。全量与增量证据一致，按文件或符号聚焦 | 全量可见入口、异常、表与迁移。增量追到旧表且未展开无关票据模块。暂存、未暂存、未跟踪路径符合预置状态。只画图未生成详细初稿 | 通过 |
| T02 | A。热点只运行历史模块 | 从隔离副本删除设计、DFx、日志、重构与静态耦合模块，仍生成相同两榜。记录工作区正文 0 个，未产出无关报告 | 通过 |
| T03 | A。改名保留历史，机械替换、格式、合并、生成及测试噪声按口径处理 | 测试工程的方法命中与预置 4 次相符，未修改方法未被分摊。联动、样本和历史截断分别断言 | 通过 |
| T04 | A、E。静态不读历史，支持建议与复用 | 计价方法联动 4 次，候选维护位置基线 2，目标 1。合理增长列观察。相同证据重排保留任务编号并改变评分，执行标志为 false | 通过 |
| T05 | A、E。对 6.2 的变化矩阵及 6.3 完整案例自动选项、去重和归因 | 提交触发 5 个场景、66 个组合。22 个必验规则编号均出现。仅格式 0 项，删除注解判退化，恢复判已补齐。追溯正反及历史侧证据 | 通过 |
| T06 | A、E。区分审计路径、可见日志和远端保留 | 定时入口静态绑定成立，异步入口未匹配该切点。静态 INFO 下三处 DEBUG 不可见。提前返回可定位，未给远端策略保持未知。留存子项独立运行 | 通过 |
| T07 | A、E。分离开发及发布基线并输出九类升级场景 | main 与 v1.0 不同，单独指定 upgrade 使用发布基线。覆盖历史值、回填、混合版本、失败恢复、回退和前端资料缺失 | 通过 |
| T08 | A。离线地址与时区资源语义 | 验证等价 IPv6、映射地址、作用域、回环、未指定地址、端点、URI、CIDR 与 SSH/SFTP 表示。中英文占位符不一致被识别。2025 年样例时区的 02:30 有一次缺失、一次重复 | 通过 |
| T09 | A。降级、输入变化和规则覆盖 | 无 Git 不虚构历史，浅克隆标记受限，无效提交不计入 HEAD。变更公共类、配置、规则、基线都会使相应结果失效。重复编号、缺少字段和冲突被拒绝 | 通过 |
| T10 | B、C。干净目录独立执行 | 总包及六个专项包在中文带空格的临时路径解压。分别验证根入口和安装后的技能脚本，独立 DFx 另测 hot-dfx | 通过 |
| T11 | A。业务工程只读，模拟敏感值不进入产物 | 对比源文件摘要、配置、Git 引用、暂存清单和 index 字节。脚本执行标记未产生。日志、报告和缓存均未发现预设模拟凭据与提交者邮箱 | 通过 |
| T12 | A、C、E、F。结构、追溯、文档和归档 | 解析 JSON/JSONL，检查关联键与引用、文件摘要、相对链接、图块、ZIP CRC 和解压。损坏清单能被拒绝。六份技能主文件通过格式验证 | 通过 |
| T13 | D。记录规模、分页、合并和单文件复用 | 2,200 文件、238,700 行、113,300 条证据。两次实验均通过首页、下一页、末页、模块合并与复用检查 | 通过 |

## 规模与资源

合成 1,100 个 Java 文件和 1,100 个 Python 文件，每类 11 个方法。命令行冷扫描指未用报告缓存，未清操作系统缓存。耗时含进程启动及文件 I/O，内存为单进程峰值 RSS。通过 [首次记录](examples/benchmark.json) 与 [再次测量](examples/benchmark-repeat.json) 可查到原始参数和环境。两轮间调整了初稿图表选取，耗时波动不用于推断性能增益比例。

| 步骤 | 首次耗时 / 峰值 | 再测耗时 / 峰值 |
|---|---|---|
| 设计全量 | 8.188 秒 / 35.43 MiB | 4.618 秒 / 35.60 MiB |
| 同输入复用 | 0.651 秒 / 33.79 MiB | 0.578 秒 / 33.80 MiB |
| 一个 Python 文件增加 4 行，复用 2,199 份旧解析 | 2.499 秒 / 38.31 MiB | 2.314 秒 / 38.45 MiB |

该实验不含 Git 历史分析、完整 DFx、模型推理和真实仓库依赖。大 JSON 会在本地解析，JSONL 可按行翻页。未验证极大历史、复杂动态代理或大量异常分支下的峰值。建议先按模块运行。

## 图形与语义复核

- 订单成稿 6 图、原始订单初稿 7 图、SFTP 增量设计 6 图、SFTP 语义复核 1 图和本版说明 1 图，均交给本地 Mermaid 渲染器。单表 ER 图返回一个实体对象，按单一实体复核，未把它解释为已证明的多表关系。`run.py check` 的日常检查只验证基本图形结构。
- [单次提交复核](examples/submit/dfx-review.md) 经模型回读。已确认同步入口的静态切点匹配，对提前返回被登记为成功的业务歧义另行评审。[删除注解对照](examples/regression/dfx.md) 引用旧版材料。若要判断异步任务是否已被其他机制审计，需要额外提供调用者、平台配置和异步终态记录。
- 建议中收敛至一处是待验收目标。原版保留的 96 组等价比较只针对另外的隔离计价样例，不能推广为当前工程已实现的节省。

## 尚未验证或需要外部材料

| 层次 | 能力边界 |
|---|---|
| 自动判定 | 只对可定位静态子条件判满足、未满足或部分满足。规则匹配、方法同改、依赖和结构重复只产生线索 |
| 模型复核 | 业务同义或例外、真实设计意图、动态装配、跨服务调用、变更根因、是否该重构和最终中文设计稿需要回读。未使用公司 DeepSeek 做对照评测 |
| 外部材料 | 公司正式规范、生产日志级别覆盖、平台保留、真实数据量与回退窗口、客户旧配置、实际前端、MR 与需求映射需另行提供。未提供时不能作合规或生产结论 |
| 运行环境 | 已执行 Linux Python 3.12.16。Python 3.9 只检查语法兼容。未实测 Windows、macOS、IDEA 宿主、企业网关、实际 Spring/Python 服务、生产调度、数据库或 SFTP。脚本没有业务验证权限和执行功能 |
