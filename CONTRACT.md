# Code Insight 2.0 数据契约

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
