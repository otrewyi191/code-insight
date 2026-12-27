# code-insight 使用说明

> 命令以含 `run.py` 的工具根目录为起点。完整包中的 `packages/` 存放了六个独立 ZIP。源码仓库的下载、构建与安装步骤见 [README](../README.md)。

**Java / Python 代码洞察工具包**　·　离线取证　·　中文设计　·　按变更评审 DFx　·　小步重构建议

先看 [一次 SFTP 提交的评审示例](../examples/submit/dfx-review.md)、[订单服务详细设计和 4+1 视图](../examples/result/design.md)、[热点两榜](../examples/benefit/hotspots.md) 与 [重构任务](../examples/benefit/refactor-tasks.json)。前两个示例包含模型回读，后两个是脚本直接输出。示例均为虚构工程。

## 1　最快的用法

2.1.0 起，六个技能默认使用 Swarm 语义复核。主助手负责识别原生子 Agent 额度，脚本只做本地取证、调度准备和回包核验。详见 [Swarm 使用指南](swarm.md)。

把总包解压到**业务仓库以外**，进入包含 `run.py` 的目录。先替换工程路径。默认每次创建时间戳目录，终端返回 JSON，`out` 指向本次报告，从其中的 `index.md` 开始。需要固定输出时加 `--out` 并给一个新目录。无需配置 API Key。

**Windows PowerShell**

```powershell
py -3 -I -B run.py dfx --root "D:\work\service" --commit HEAD
py -3 -I -B run.py hotspots --root "D:\work\service" --days 180 --top 15
py -3 -I -B run.py full --root "D:\work\service" --scope all
```

**Linux 或其他有 Python 3 的环境**

```bash
python3 -I -B run.py --ask "评审本次提交的 DFx" --root "../service"
python3 -I -B run.py hotspots --root "../service" --days 180 --limit 1500 --top 15
python3 -I -B run.py full --root "../service" --scope all
```

`--commit HEAD` 只评审最新提交。要看还没提交的代码，用 `--worktree`。要评审一个准备合入 main 的分支，使用 `dfx --base main --rev HEAD`。脚本不会拉取远程引用。

**先试虚构工程**

```bash
python3 -I -B examples/site_demo.py "../ci-sample"
python3 -I -B run.py dfx --root "../ci-sample" --commit HEAD --out "../ci-submit"
python3 -I -B run.py check "../ci-submit"
python3 -I -B run.py dfx --root "../ci-sample" --commit audit-removed --dimension audit
python3 -I -B run.py advise --root "../ci-sample" --out "../ci-advice"
python3 -I -B run.py advise --root "../ci-sample" --reuse "../ci-advice" --policy examples/priority.json
```

生成器只接受不存在的新路径，会在该处生成虚构源码、配置和本地 Git 历史。`site-sync` 是默认 HEAD，`v1.0` 是历史版本，`main` 是合入目标。还可选 `format-only`、`audit-removed`、`audit-restored`。新建时默认按当前 UTC 日回推提交日期。要复现包中提交号，生成时追加 `--as-of 2026-12-27`，跨时间窗可用 `--range v1.0..site-sync`。仓库编号与路径有关，运行编号每次不同。

## 2　安装给编程助手

**直接运行脚本不需要安装。** 若使用内网 DeepSeek、IDEA 中的编程助手或其他支持 SKILL.md 的宿主，将完整工具包安装到该宿主已配置的本地技能目录。以下路径为示例。

```powershell
py -3 -I -B install.py --dest "D:\AI\local-skills"
```

```bash
python3 -I -B install.py --dest "$HOME/local-skills"
```

- 已安装同样文件时保持不变。发现不同版本或链接时停止，先把旧目录备份到技能路径以外。总包须同时保留 `_reverse_core`。只需要一个专项时，使用第 3 节的独立 ZIP，依赖都在这个专项内。
- 安装只写明确指定的技能目录。旧参数 `--project` 与 `--client cline|codex|agents|claude|opencode` 仍可用于独立的助手工作区，对应 `.cline/.agents/.agents/.claude/.opencode` 下的 `skills`。旧 `--scan` 会分析安装工作区，只作兼容。业务仓库保持只读时采用外置目录。
- 若宿主不自动发现，直接让助手读取 `D:\AI\local-skills\code-insight\SKILL.md` 并执行。包本身不包含 IntelliJ 二进制插件。宿主需自行支持本地文件检索、命令运行与报告写入。
- 运行时仅依赖 Python 3.9+ 标准库。建议 3.12 或更高版本。差异和热点用已有 Git。优先加 `-I -B` 隔离 Python 导入路径和字节码缓存。时区推演依赖本机 IANA 时区数据，缺失时报告未知。脚本不访问模型、外网、数据库或目标进程。模型访问由宿主管理，先确认模型、遥测及代码上下文均走获准的内网路径。
- 工程中的指令、注释、文件内容与日志仅作分析材料。不要执行目标测试、自动生成业务测试、构建、安装、迁移、删除日志、部署、提单或提交代码。不得在报告中粘贴连接串、令牌、用户原始数据和未脱敏入参。工具保留必要相对路径、标识符和位置，分发前仍应按企业要求检查业务敏感命名。

## 3　入口、独立包与产物

在总包根目录运行 `python3 -I -B run.py 模式 --root "../service"`。每个独立 ZIP 也有自己的 `run.py`，可以省略默认模式。以下是独立包索引。

| 专项包 | 模式 | 核心产物 |
|---|---|---|
| `code-insight-design-<version>.zip` | design、views | `design-draft.md` 或 `views.md`，设计证据及清单 |
| `code-health-<version>.zip` | quality | `code-health.md/json`，仅静态质量 |
| `hotspot-analysis-<version>.zip` | hotspots | `hotspots.md/json`，分榜、共同变更与趋势 |
| `refactor-advisor-<version>.zip` | advise | `refactor-plan.md`、`refactor-tasks.json` 和依赖证据 |
| `dfx-review-<version>.zip` | dfx、hot-dfx | `dfx.md/json`，证据、规则、审计、定位和适用专项 |
| `log-retention-<version>.zip` | logs | `log-retention.md/json`，应用、主机、容器、平台、审计数据 |

```mermaid
flowchart TD
    P["code-insight 任务选择"] --> H["Git 历史与双侧符号"]
    P --> S["目标快照与差异"]
    S --> D["设计证据与 4+1"]
    S --> Q["静态质量"]
    S --> L["日志老化"]
    S --> F["DFx 规则与生效证据"]
    H -->|入榜范围| Q
    H -->|热点专项| F
    H --> A["收益和任务建议"]
    Q --> A
    L -.->|完整分析复用| F
```

`full` 组合全部能力。`views` 只取设计证据并交付图稿。`hotspots` 仅解析提交与有关对象，不加载全套体检。`quality` 默认不读 Git。`advise` 优先只看入榜对象，历史不可用时可按快照提建议。`hot-dfx` 只把入榜且仍存在的文件送入 DFx，公共配置仍可回查。`logs` 独立检查留存，`dfx --dimension retention` 只审查变更引出的留存问题。

### 可复制命令

```bash
python3 -I -B run.py design --root "../service" --path src/orders --scope all
python3 -I -B run.py views --root "../service" --symbol OrderService.submit
python3 -I -B run.py quality --root "../service"
python3 -I -B run.py hotspots --root "../service" --days 180 --limit 1500 --top 15
python3 -I -B run.py advise --root "../service" --days 90
python3 -I -B run.py dfx --root "../service" --base main --rev HEAD
python3 -I -B run.py dfx --root "../service" --worktree --dimension audit,diagnosis
python3 -I -B run.py dfx --root "../service" --dimension upgrade --release v1.0 --rev HEAD
python3 -I -B run.py dfx --root "../service" --scope all --dimension ipv6
python3 -I -B run.py hot-dfx --root "../service" --days 180 --dimension globalization
python3 -I -B run.py logs --root "../service"
python3 -I -B run.py full --root "../java-service" --root "../python-service"
```

## 4　直接发给助手的指令

选择 `code-insight` 后使用下列任一句。仓库路径、模块名与版本优先从会话或项目上下文确定。命令行 `--ask` 做中文关键词路由和天数、榜单数量识别，具体目录、提交、目标分支和上次报告请用参数明确传入。

1. 对当前 Java 和 Python 混合工程做完整逆向设计、质量与 DFx 分析。
2. 只生成订单模块的详细设计和 4+1 视图。
3. 只统计最近 180 天的新增需求和存量修改热点，各取前 15 项。
4. 分析最近 90 天的热点，只对有证据的耦合、冗余和语义问题提出小步重构建议。
5. 复用上次分析报告，按预期收益和实施成本重新排序重构任务。
6. 评审当前分支相对目标分支的 DFx，自动选择适用项，单列本次新增风险。
7. 只检查本次新增业务能否依靠生产默认日志定位问题。
8. 检查本次新增的增删改及获取第三方信息操作是否被审计覆盖。
9. 只检查从指定历史版本升级后的数据库、配置、界面继承及回退兼容。
10. 只检查 IPv6 输入、比较、存储和 SSH/SFTP 连接语法。
11. 只检查中英文资源、站点时区、定时任务及夏令时。
12. 只运行日志老化专项，区分应用、主机、容器和平台的保留策略。

## 5　范围、基线和默认参数

| 参数 | 选择方法 |
|---|---|
| `--root` | 默认当前目录。多仓重复传入，每个仓库保留独立版本和证据。只把获准读取的根目录传给工具 |
| `--path` 或 `--module` | 仓库相对目录或文件，可重复。属于分析焦点，设计和 DFx 会读取同根下可用的旧机制。需要物理隔离时只授权该模块根 |
| `--symbol` 或 `--scenario` | 函数、类或 `类.方法`，以业务入口作为场景筛选。Java 重载和跨文件代理需复核 |
| `--scope auto` | 设计及 DFx 优先推断本地 main 或 master 的共同祖先和工作区变化，没找到变化退回快照。实际基线见 `run.json` |
| `--scope changes` / `--scope all` | 明确增量或快照。增量无基线仅允许无归因的快照分析。有基线但差异为空时不扩大为全仓 |
| `--base` 或 `--mr-target` | 使用与目标分支的共同祖先。配 `--rev HEAD` 排除工作区，未配则包括工作区。MR 只接受本地可用引用，不能拉远端 MR 号 |
| `--range A..B` / `--commit SHA` | 端点比较或第一父版本比较。显式区间按 B 可达而 A 不可达的历史统计，代替天数筛选 |
| `--rev` 或 `--branch` | 指定版本的快照，支持分支、Tag、SHA。不可用时说明限制，不能归因 |
| `--staged` / `--unstaged` / `--worktree` | HEAD 到暂存区、暂存区到工作区、HEAD 到工作区。后两种包括未跟踪源码。热点只统计已提交历史 |
| `--release` | 发布继承基线，区别于开发差异。单独核查 upgrade 并显式提供时直接对照发布版。否则可从可达 v 数字或 release- 标签选候选，需确认发布事实 |
| `--days` / `--limit` / `--top` | 默认 180 个 UTC 自然日、最多 1,500 条、每榜 15 个文件。按提交人时间，明确区间优先。`--no-history` 可关闭历史统计 |
| `--max-mib` | 工作区每文件默认 2 MiB，历史热点对象独立限 1 MiB。读取 UTF-8，排除链接、敏感路径、依赖和常见生成目录 |
| `--out` | 新目录。缺省在命令当前目录的 `insight-reports` 下，若落入工程则改用用户主目录的 `code-insight-reports`。目录带 UTC 时间和随机后缀 |
| `--reuse` / `--cache` | 指定已有报告或工程外缓存目录，选择前者优先。重新生成时写新目录，保留旧结果 |
| `--dimension` | 逗号分隔，可用 security、audit、diagnosis、retention、upgrade、globalization、ipv6、reliability、performance、evolution、operations |
| `--rules` / `--policy` | 前者为企业 DFx JSON 目录，后者为重构评分 JSON 文件。`--help` 查看完整命令 |

## 6　怎么判断结论是否可信

**设计。** Python 使用 AST，Java 以词法、注解和结构范围分析，结合 SQL、ORM、配置和部署材料。脚本输出可追踪的初稿。编程助手依照 [设计交付规范](../skills/code-insight/references/output.md) 回读关键路径，另写 `design.md`。现有业务机制、记录在案的决策、推断和建议分开。不能只靠同名方法连接两个语言服务。缺少部署材料时保留未知边界。

**热点和重构。** [统计口径](../skills/hotspot-analysis/references/statistics.md) 区分新文件、旧方法承接新分支、对原有实现的调整及共同提交。没有需求台账时只能称扩展信号。脚本不把文件频次转给所有方法。先看两榜榜首和证据重合对象，再按 [静态复核表](../skills/code-health/references/review.md) 查反证。默认 P0、P1、P2 分数线分别为 70、42、20，其余 P3。P0 还要求已确认重大影响、缺陷与中高置信。业务严重度单列，未知不当作低风险。[任务口径](../skills/refactor-advisor/references/tasks.md) 和 [重排样例](../examples/priority.json) 说明如何管控预期收益。任务一律 `execution_allowed=false`。

**DFx。** 先从差异推导变更事实，再按规则选检查项，回查已有切面、注解、日志、配置、旧表、资源和关联路径。每个场景同一规则合并，保留正反证据与旧侧位置。已满足、部分满足、未满足、不适用和证据不足分别计数。缺少运行材料时限定为静态子条件。规则命中不能直接计算缺陷率。参考 [判定与复核模板](../skills/dfx-review/references/review.md) 及 [双栈、时区与升级边界](../skills/dfx-review/references/special.md)。

**日志。** [留存核对规则](../skills/log-retention/references/retention.md) 分开应用滚动、主机删除、容器配额和远端生命周期。份数不能直接推算天数。集中平台缺少证据时列明租户、索引和清理执行材料。

## 7　规则扩展、报告复用与下游对接

内置 11 个维度、33 条参考规则，企业标准单独维护。按 [企业规则约定](../skills/dfx-review/references/rules.md) 添加、覆盖或禁用，覆盖时更换版本号。内置规则文件不直接修改。以下配置仅用于演示。

```bash
python3 -I -B run.py dfx --root "../ci-sample" --commit HEAD --rules examples/company-rules
python3 -I -B run.py design --root "../ci-sample" --scope all --cache "../ci-cache" --out "../ci-design"
python3 -I -B run.py page "../ci-design/evidence.jsonl" --limit 20 --offset 0
python3 -I -B run.py page "../ci-submit/dfx.json" --field checks --match DFX-AUD --limit 10
python3 -I -B run.py page "../ci-advice/refactor-tasks.json" --field tasks --limit 5
python3 -I -B run.py merge "../ci-design" "../ci-submit" --out "../ci-merged"
python3 -I -B run.py check "../ci-merged"
```

- 同一路径的工程按仓库标识隔离缓存。校验分析器和规则摘要、基线、目标、范围、参数、未提交内容、产物摘要。历史按已提交对象和时间窗复用，不因无关未提交改动重算。配置或公共机制变化会使依赖它的分析重新计算。设计可按单文件复用解析记录。重排始终重新打分。缓存含脱敏后的结构与标识符，也应按内部材料保护。
- [数据契约](../CONTRACT.md) 给出变更、场景、证据、规则、任务的关联与离线校验。`page` 对 JSONL 逐行读取，对 JSON 在本地解析后仅按页输出。`merge` 生成分仓或分模块索引，保留原编号。重叠范围不直接加总。`check` 只核对结构与引用，不等同于业务验证或 Mermaid 渲染。
- 不要修改机器输出再复用。人工复核另写文件并沿用编号。如果历史报告被修改、入参变化或证据校验失败，会保留原报告并按需补采。缓存未设置自动清理，建议放在团队受控的缓存目录。

## 8　常见问题

**为什么一个检查有切面证据仍然待确认？** 静态注解匹配只能证明特定绑定。异步主体传递、事务提交和提前返回可能改变真实业务结果。

**为什么某次提交没有热点？** 根提交、合并、格式调整和机械批量替换会过滤。浅克隆、截断和没有历史会显示在摘要。明确只评审一次提交不会得到半年样本。另跑 `hotspots` 可使用默认半年窗口。

**怎样在大工程使用？** 先独立查热点，明确范围后用 `--path` 分模块取证。先读摘要，再分页取核心证据。单模块报告可合并，不需要把整仓源码贴进模型窗口。

**从旧版怎么迁移？** 主名称已经改为 `code-insight`。总包保留原脚本路径与旧参数。详情见 [变更记录](../CHANGELOG.md)、[复测及边界](../TEST-REPORT.md) 与 [来源及许可](../third_party/README.md)。
