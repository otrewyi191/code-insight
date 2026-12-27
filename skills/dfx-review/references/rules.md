# 规则、输入与离线数据契约

## 企业规则

每个维度一个 JSON 数组。内置项集中在技能的 `rules` 目录。将企业调整放到另一个受信目录，用 `--rules ./company-rules` 指定。只读取该目录第一层的 `*.json`，按文件名排序。目录没有规则文件、文件超过 2 MiB、使用符号链接、对象键重复、编号冲突、检测器或字段非法时停止本次 DFx 评审。规则文件属于受控配置，正则表达式由维护者审查并做小样本性能验证。不要在字段中写入实际凭据、参数、源代码或个人数据。

下例保存为 `company-rules/overrides.json`。覆盖只改声明的字段且必须更换版本号。禁用会保留编号记录。一个编号每次只能操作一次。

```json
[
  {
    "action": "override",
    "id": "DFX-SEC-005",
    "version": "2.1.0",
    "severity": "严重",
    "acceptance": "确认批量导入中断后仍保留受控属主、权限和清理责任"
  },
  {"action": "disable", "id": "DFX-RET-001"}
]
```

新增项可从 `rules/security.json` 复制 `DFX-SEC-004`，更换编号后改写字段，使用 `action=add` 和 `check=signal`。也可独立加载下面的完整示例。只选择已有事实时无需改调度脚本。

```json
[
  {
    "action": "add",
    "id": "ORG-JOB-001",
    "version": "1.0.0",
    "dimension": "operations",
    "name": "计划任务运行标识",
    "description": "一次执行具有稳定标识，覆盖超时与补偿",
    "languages": ["java", "python"],
    "trigger": ["schedule"],
    "exclude": [],
    "applies_to": "有外部依赖的每日作业",
    "exclusions": "无外部依赖时由业务复核排除",
    "evidence": "调度入口、重试事件与终态",
    "method": "沿任务标识对照一次失败和补偿的传播边界",
    "criteria": "每个阶段可关联同次执行，业务键可区分重跑",
    "positive": "沿用现有任务标识并记录重试轮次",
    "negative": "每次重试生成无关联的执行标识",
    "severity": "中",
    "impact": "故障无法关联到原始执行",
    "recommendation": "仅补齐丢失关联的异步边界",
    "acceptance": "同一业务任务的首次执行、重试和补偿均可关联",
    "indicator": "task_?id|execution_?id",
    "check": "signal",
    "mode": "候选提取"
  }
]
```

- `trigger` 中任一事实命中且语言匹配才检查。`exclude` 与触发项不可重复，场景含排除事实时保留“不适用”记录。`applies_to`、`exclusions` 和 `criteria` 是人工或模型复核约定。自然语言条件不会自动执行。
- `languages` 可取 `java`、`python`、`config`、`sql`、`web`、`other`。`mode` 为候选提取或语义复核。`indicator` 为空时只复核业务语义，非空时按不区分大小写的 Python 正则匹配单行候选。命中不能确认覆盖。企业新增规则不允许宣称自动子项。
- `severity` 可取严重、高、中、低。静态不满足或部分满足的初始整改优先级按上述顺序为 P0 至 P3，受复核与审批约束。未知风险保留原等级，整改优先级待定。重构任务另按成本与收益排序。新编号可采用大写字母开头的组织前缀，以及大写字母、数字和连字符，长度 3 至 56。版本格式为三段数字。
- `trigger` 和 `exclude` 允许的业务事实为 `api query batch third schema migration config external address schedule async message file write log failure early ui resource shared removed credential account auth audit time validation command configAction logconfig deploy`。规则可复用这些事实。增加全新事实类型需在 `scripts/dfx_index.py` 添加解析与定位，并增加双版本测试。
- 默认载入 33 项参考规则。每个目录修改都会改变规则摘要并影响缓存。仅按所选维度调用判定器。规则文件的语法与冲突校验覆盖整个目录。

## 机器输出

总包或独立包根目录执行 `python -I -B run.py check <报告目录>` 校验文件、摘要、关联和链接。`dfx.json` 的字段如下。

| 字段 | 含义与复核方式 |
|---|---|
| `schema_version, run_id, repo, base, target, release` | 契约版本、分析批次、仓库标识和开发、目标、发布版本。目标为工作区或暂存区时含快照摘要 |
| `dimensions, evaluated_dimensions, rules, rule_hash, disabled_rules` | 请求维度、命中维度、实际规则版本与来源、规则摘要和禁用编号 |
| `changes, exclusions, degraded, scope_notes` | 变更编号、路径、类型，排除与降级原因。行范围见同批次 `changes.json` |
| `scenarios` | `scenario_id` 按仓库、路径和符号生成。`change_ids` 可关联多文件，`facts` 含事实标签与证据。`relations` 区分调用候选、键对应、旧路径和策略变更点 |
| `checks` | 单位为场景与规则，组合唯一。`id` 为判定编号。`trigger_facts`、`trigger_reason`、`expected_control`、`observed_control`、`status`、`attribution` 依次表示事实、触发因由、应有机制、静态观察、判定及归因 |
| `evidence` | 以编号为键。每条含仓库、相对路径、行号、符号、配置键、版本和版本侧。`support_ids` 为支持或局部线索，`counter_ids` 为反证，`context_ids` 为上下文，`baseline_evidence_ids` 指向对照材料 |
| `baseline_status, exposure, root_version` | 场景对照判定、新增暴露或存量范围与根因版本线索。新增场景引用旧日志阈值时单列旧版证据。开发基线缺失不作变更归因 |
| `risk, confidence, evidence_grade, priority, review_state` | 风险、置信度、静态证据等级、整改优先级、后续状态。未知不能作为通过或低风险 |
| `issues` | 静态子项待核实清单，关联检查和场景编号，提供影响、建议和验收。相同默认日志阈值且归因相同的记录合并，保留每条路径差异。其余按场景保留 |
| `special` | 补充局部证据、时区样本和升级矩阵。仅在适用时生成，不与主判定重复累计 |
| `summary` | 总数含不适用。适用候选为总数扣除不适用。静态已评估为已满足、部分满足和未满足之和。未知计入未完成。未运行目标业务，未给出实际线上覆盖率 |

静态校验使用 `dfx.validate(data)`。人工或模型复核另建增量，避免覆盖脚本报告。复核事实与原结论冲突时保留双方的依据、版本与判断范围。
