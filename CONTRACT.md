# Code Insight 数据契约

发布版本由 `skills/_reverse_core/VERSION` 决定。原始报告仍为 `2.0.0`，新协作契约为 `1.4`，保留 `1.1`、`1.2` 和 `1.3` 归档校验，未带 `review.schema` 的旧协作记录仍按 `1.0` 重放。旧报告不需要协作文件。六个静态分析模块和各自的缓存摘要继续单独校验。

## 语义复核与证据绑定

取证时 `run.json.review` 记录策略、并发、宿主额度和热点解释意图。单仓纯榜单保留原来的文件集合。多仓根目录统一排队。完成后在报告的 `swarm/` 中读取以下文件。

| 文件 | 含义 |
| --- | --- |
| [plan.json](examples/swarm/swarm/plan.json) | 按仓库记录运行编号、机器清单摘要。任务含问题、范围、证据索引、必要规则和依赖。批次是预计顺序，实际批次受回包和限流影响 |
| `start-NNNNNN.json` | 新版每批首次 next 记录起始毫秒时间戳，关联计划摘要与批号。翻页不重置 |
| [batch-000001.json](examples/swarm/swarm/batch-000001.json) | 每一批只写一次。按 task_id 记录已核验的 results 和未接收的错误代码。保留实际派发数、限流标记、可选耗时和 Token |
| [merged.json](examples/swarm/swarm/merged.json) | 稳定排序、按仓库和证据去重的发现、未知项、分歧、未覆盖范围与执行统计。未观测的值为 unknown。结论仍须主助手复核 |

主助手按 [协作说明](docs/swarm.md) 传入报告和授权根目录。`next` 按安装位置返回任务包，绝对路径只在本地交接时解析。worker 原样返回 `repo / run_id / task_id / scope_id / attempt`。声明 `status`、`reviewed_paths`、`findings`、`unknowns`。每项发现含非空 `claim / limits / evidence`。状态 `ok / partial / blocked` 仅指任务覆盖程度。无发现时须提供 `coverage` 证据或标为 blocked 并列出缺项。

任务包 `reply_template` 带齐五个身份字段。每条 `evidence` 有一个 `ref`。优先采用清单的原始编号，DFx 的 `-E-` 和 `-EX-` 编号在本仓证据目录中尾码唯一时可用末 12 位。完整编号必须在本任务内唯一定位一条锚点。相同编号含多个位置时，按对应行的 16 位摘要区分。旧摘要继续有效。禁止近似匹配。主助手只在本任务允许范围内展开 `{"ref":"简码","role":"support"}`，写入完整原始锚点。也可复制任务中的 `module / id / path / line / symbol / side / version`，增加 `role=support|counter`。历史按提交和父版本，静态按 target、base、release，工作区及暂存区按 WORKTREE 或 INDEX 与快照摘要识别。没有行号时保留 null。拒绝虚构证据、越界路径、外仓或旧轮回包。工作区和暂存区在交接及合并时重新核对，发生变化需换新目录取证。离线 `check` 核验归档本身，不能证明工程仍未变化。

回包信封按任务编号映射。遗漏、坏格式、可恢复工具错误（值为 `{"error":"tool"}`）和范围或证据不符（`reference`）通常共享一次重试机会，1.4 对汇总任务的上游格式失败有一项例外。缺少身份字段为格式错误，已有身份字段与本次不符记 `invalid_reference`，不采纳也不重派。1.0 归档保持原有引用拒绝行为。业务证据不足保留未知。相同仓库相同 `topic` 出现相反 `stance=yes|no` 时，把有分歧的命题和双方证据合为一次中性反证复核。主助手需对齐表达不同但含义相同的命题。保留双方意见，不按票数决定事实。模型结论不进入静态缓存。

`preflight` 与 `submit` 共用验证器，`diagnostics` 只记录协议字段和位置。前者不改变批次，后者持久化通过核验的结果。`summary.accepted` 包括 ok、partial 和 blocked，`failed` 是终态失败数，`dependency_blocked` 单列未派发的依赖任务。`uncovered[].blocked_by` 列出其直接阻塞项。`rejections` 按每次尝试累计。批次 `elapsed_source` 取 host、next_to_submit 或 unknown，若任何批次缺测则对应总计为 unknown。没有宿主数据时不估算 token 或实测并发。

### 1.4 自动分组、汇总依赖和宿主交接

- `compact_template` 和 `topics` 的字段保持不变。顶层 `items` 全部由连续的两段字符串和两个数组组成时，按四个元素一组还原，最多 500 组。对单行文本还支持完整条目相邻但外层方括号缺失的情况。只处理顶层条目边界，保持角色、顺序和下标。混合结构、缺少值、其他语法错误或身份与证据不符仍按原规则处理。
- `preflight` 和 `submit` 的 `repairs` 按任务说明已修正且通过核验的回答。批次只归档固定代码 `items_brackets` 和规范化结果。`summary.repaired` 按回包计数，覆盖率仍以实际状态为准。旧计划保持原校验与调度语义。
- `advise` 等待依赖进入终态。`dependencies` 只含可用的 ok 和 partial 记录。`incomplete_dependencies` 按任务列出不完整原因，可能是 partial、blocked 或失败代码。若有缺口且至少有一项可用，允许汇总，状态上限为 partial。合并保留上游自身的缺口，并在汇总的 `uncovered` 记录列明原因。`summary.dependency_partial` 只计带此类缺口的 partial 汇总。
- 若汇总没有可用输入，未被已派发任务消费的上游连续两次 format 失败，可进入 `attempt=3`。该次仅接受完整 `reply_template`，`compact_template` 为 null。`summary.full_format_retries` 记录实际进入第三次的任务数。该次仍失败则保留未覆盖项。身份不符、证据不符和缺包均不会获得第三次机会。
- `--host-results` 接收宿主明确导出的本批最终回答。宿主计时只从外层记录读取，不能由回包自报。内层回答仍须核对原始身份。格式损坏和空回答也可关联宿主提供的任务编号与计时。预检与提交分别返回 `timed_tasks` 和 `untimed_rejections` 两个列表。各批 `timed_rejections` 列出有观测的被拒任务。`summary.rejected_duration_ms` 的 count、missing 和 total 分别是实际派发且未接收的尝试中有实测的次数、缺测次数及实测毫秒总和。无样本时总和为 unknown。未派发的任务不计入耗时。

### 1.3 回包、隔离与计时

- `compact_template` 保留五项身份、状态和未知项。`items` 每项固定为 `[claim, limits, support_ids, counter_ids]`，支持和反证均为数组，合计至少一个编号。没有反证必须保留空数组。可选顶层 `topics` 按从 0 开始的条目序号关联命题。例如 `"topics":{"0":{"topic":"任务是否完成","stance":"unknown"}}`。序号须对应现有条目，立场限 yes、no 或 unknown。旧计划按原契约接受旧条目。
- `coverage` 可用编号字符串数组。精简格式不能混入 `findings` 或 `reviewed_paths`。每次引用确认已回读该路径，归档中只计入真实引用的去重路径。完整格式仍显式列出已读路径。两种输入均在校验后展开成完整证据。`diagnostics` 沿用输入坐标，例如 `items[2][3][0]` 是第三项的第一条反证。`hints` 和重试包中的 `correction.hint` 只用协议位置及固定文案，不回显原文。
- 逐行交接建议每行一份回答，行首写左花括号，首字段写 task_id。`parse_errors` 列出来源序号、行和列，均从 1 起。仅从可解析的顶层前缀提取本批任务编号以标记 format。无法归属时缺少的任务记 missing，不按行顺序猜测身份。独立 JSON 必须使用不同的本批编号，拒绝混批、重复和歧义。默认按编号索引的外层信封仍需整体合法。
- `swarm capture` 是宿主交接入口。临时文件不进入报告。`<task_id>.time.json` 绑定五项身份，保存与回包无关的宿主实测时间。`preflight` 和 `submit --exchange` 核对身份和计时来源，拒绝重复录入。每次尝试只计一次，被拒、无回包的任务也能保留计时。
- `summary.task_duration_ms` 按实际派发的每次尝试统计，`count` 是样本数，`missing` 是缺测次数。均值、分位数只用实测值，p95 使用最近秩。`worker_to_wall_ratio` 是实测任务累计工时除以各批总时长，含重试和批内空档，不能用于代替串行对照。批次总时长不可用、无样本或时长矛盾时保留 unknown。
- 时间窗采用同一时基的左闭右开区间。`window_count` 记录有效窗口数。`measured_concurrency` 为已观测峰值，`worker_active_ms` 是实测区间并集长度。仅在本批窗口齐全且批次时长足够时给出 `outside_worker_ms`，其中包括等待、调度、校验等。`measured_concurrency_scope` 和 `worker_to_wall_ratio_scope` 分别标记 complete、lower_bound 或 unknown。缺少时间窗时不得依据时长推算重叠。

UTF-8 JSON 或 JSONL。以一次报告目录为最小交付单元。读取 `run.json` 的版本、仓库、模块状态及实际文件，再按模块取数据。没有运行的模块不给零分或通过结论。接入前运行 `python3 -I -B run.py check REPORT`。返回 0 表示已通过脚本覆盖的结构检查。此命令不执行模型、业务服务或部署验证。

## 关联键和位置

| 输入 | 主要字段及含义 | 校验与消费方式 |
|---|---|---|
| `run.json` | `version`、`run_id`、`repo`、`head`、`branch`、`base`、`base_mode`、`target`、`source`、`release`、`snapshot`、`state`、`parameters`、`modules`、`excluded`、`notes` | source 表示工作区、暂存区或解析到的目标对象。target 是可用的提交锚点，工作区实体以内容摘要限定。可无 Git，未知字段允许 null。时间为 UTC |
| `modules` | `status` 取 ran、reused、skipped 或 degraded，附 `reason`。有产物时含输入摘要、缓存键、相对文件名到 SHA-256 的映射、处理秒数 | 先核验文件摘要，再读取。耗时按模块记录，不含全部公共采集和进程启动时间。降级时先读注释和真实样本量 |
| `changes.json` | `changes[]` 含 `id`、`path`、`old_path`、`kind`、`added`、`removed`、`untracked`、`excluded` | 行号从 1 起。added 位于目标，removed 位于基线。snapshot 不表示新增，只保存行数。格式或测试排除有理由，rename 允许带实际差异 |
| `trace.json` | 每一行 `scenarios[]` 以本仓路径和符号关联，按实际任务带接口、设计证据、变更、检查、发现、质量与任务编号 | 复用同一场景键时相互参照。未能定位到同一入口的文件级规则单列。合并不建立跨仓调用关系 |
| `inventory.json` 与 `evidence.jsonl` | `files[]` 的 `first / last` 是 JSONL 中从 1 起的记录区间，`byte_start / byte_end` 是左闭右开字节位置。每条记录含 `id / path / line / kind / name / owner / detail` | 沿用 E000001 等编号，仅在该次该仓内有效。changed 或上下文身份看 `change` 与 `files[].reason`。索引不含源码全文 |
| `hotspots.json` | `growth[] / edits[] / pairs[] / classes[] / methods[] / evidence[]` | 每个样本提交以前后文件和位置为依据，当前名称不能替代旧名。明细、排除单位和抽样限制见 [历史口径](skills/hotspot-analysis/references/statistics.md) |
| `code-health.json` | `issues[].id / kind / path / line / symbol / peers / countercheck / evidence_ids` | 仅表示候选，按本文件 `evidence[].id` 回查。静态快照版本以运行清单为准 |
| `dfx.json` | `scenarios[] / rules / checks[] / evidence / issues[] / special / summary / exclusions / degraded` | evidence 是按编号索引的对象。每个场景与 rule_id 的组合唯一。`side` 为 base、target 或 release，旧行必须回查旧版。见 [判定契约](skills/dfx-review/references/rules.md) |
| `log-retention.json` | `findings[] / policies / pending / summary` | 按路径、层级、环境、执行者核对，记录符号引用和限制。缺失策略不能自动折算天数 |
| `refactor-tasks.json` | `tasks[] / observe / focus / weights / thresholds` | 任务级消费，见下文。观察项不得作为自动执行项 |
| `collection.json` | `reports[]` 保留仓库、运行、范围、子目录和摘要 | 多仓或分模块合并使用子目录与原编号联合引用。范围重合不累计 |

## DFx 和下游任务

1. 以 `repo + run_id + id` 唯一定位判定。`scenario_id` 找场景，`change_ids` 找变化，`rule_id + rule_version` 对应规则。`support_ids / counter_ids / context_ids / baseline_evidence_ids` 保留支持、反对、上下文和历史侧证据。`issue_id` 可将多个受影响场景合并。基线无法取得时保留未知归因。
2. `status` 单列静态满足情况，`attribution` 单列变化，`risk` 为潜在后果，`priority` 为建议处理顺序。`confidence / evidence_grade / review_state` 说明依据。`summary.total` 以场景和规则的组合为单位，`evaluated` 只计有明确静态判定的适用子项。未知项不计入通过。
3. `tasks[].id` 和 `task_id` 指向同一任务。`issue_id` 指向静态发现，`evidence_ids` 是静态证据及历史样本的并集。`samples` 是实际提交号。单独按历史提议时 `change_ids` 可为空。`scope / excluded_scope / preserve` 描述改动边界。`metric.baseline / target / method` 定义可复算指标，缺数时补采。`score / factors / contributions / missing` 可重算排序，未知影响、缺陷不等于零风险。
4. 先核对反证、前置条件、依赖、验收和回退边界。任务始终 `execution_allowed=false`，仅供外部流程评审。工具不会提交工单、自动重构、创建 MR 或更新环境。跨版本路径移动和符号改名后须对照代码重新识别。

## 兼容与验证边界

工具校验模块文件摘要、JSON 结构、同一次运行标识、规则去重、关键引用、任务只读标志、Markdown 相对链接及 Mermaid 基本结构。尚不能判定所有外部文件和动态关系的正确性。设计稿还可用 `skills/code-insight/scripts/evidence.py check REPORT` 做章节和证据核对。新成稿不得覆盖机器文件。复用输入和企业规则必须来自本地受信目录，文件摘要用于变更核对，不提供发布者身份保证。
