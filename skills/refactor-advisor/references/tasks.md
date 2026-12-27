# 重构建议 · 输入、任务契约与复核

## 证据和适用范围

历史部分按 UTC 自然日、文件和提交去重。扩展按新增材料或存量扩展信号，存量修改按旧侧有效行删除与替换，两榜可以重叠。静态部分检查循环、跨层、依赖面、共享字段、规范化重复、含糊名称、布尔参数、状态数字、函数复杂度等候选。独立运行时只在入榜文件间查结构关系，范围外依赖、重复和例外可能遗漏。要全面观察低频高后果问题，使用完整工具包的全量分析，或明确指定静态检查范围。

历史证据 `H` 的 `old_locations` 配合 `parent`，`growth_locations` 和 `locations` 配合 `commit`。静态证据 `EQ` 对应实际分析快照。需要通过同一业务入口反查条件、依赖和例外，不能仅凭结构相似或共同修改判断应当合并。

## 结构化任务

`refactor-tasks.json` 的 `tasks` 保存所有问题对应的候选，`focus` 记录两榜重点样本，`observe` 记录暂不改的对象。`execution_allowed` 固定为 false。

| 字段 | 语义 |
|---|---|
| id、task_id、issue_id、scenario_id | 同仓任务编号、兼容别名、问题和场景编号。以稳定的相对路径、符号、问题类型及同类次序形成标识，重命名或次序改变需重新关联 |
| scope、excluded_scope、change_ids、samples | 路径、行号、符号、不改范围、当前可关联的变更和历史提交样本。缺少当前差异时不补造变更编号 |
| evidence_ids、history_path | 静态与历史证据索引、贡献频率的文件。文件计数不能移作方法计数 |
| current、problem_condition、impact_scope、root_cause、counterevidence、cost_of_inaction | 现状、触发条件、影响、成因假设、反证及维持原状的代价 |
| before、after、steps、preserve | 最小设计调整、步骤和应保持的外部契约 |
| metric、expected_benefit | 指标名、可复算基线、拟议目标、口径及预期收益。重复候选只统计已列出的样本位置 |
| priority、score、factors、contributions、missing、rationale | 排序、原始因子、实际贡献、缺失数据及调整原因 |
| estimated_cost、implementation_risk、severity、confidence | 实施工作量、改动风险、现状业务严重度和置信度。未知现状不可认定安全 |
| preconditions、dependencies、verification、acceptance、rollback | 前提、尚未识别则为空的依赖、验证建议、验收条件及停止或回退边界 |

## 重排规则

使用 `--policy` 指向独立 JSON。必须声明 `version`，只覆盖所需字段。以下示例提高重复收益和成本的排序权重。`items` 的键替换成上次报告中的真实 `issue_id`，按公司核实材料填写。没有人工证据时移除整个 `items`，保留未知项。

```json
{
  "version": "internal-1",
  "weights": {"duplication": 21, "cost": -5, "benefit": 7},
  "thresholds": {"P0": 70, "P1": 42, "P2": 20},
  "items": {
    "R-example-Q-example": {"impact": 2, "defects": 1, "cost": 1, "risk": 2, "confidence": 2}
  }
}
```

| 因子 | 默认贡献 |
|---|---|
| edits 与 growth | 文件的存量修改与扩展次数，每类最多取 5，各乘 3 |
| cochange | 所列对象间的最高同改次数，最多取 3，乘 4 |
| coupling、duplication、complexity | 对应结构类别分别加 12、18、9，未命中计零 |
| benefit | 频繁同改且重复取 3，重复、循环或跨层取 2，其他取 1，乘 4 |
| confidence | 循环与重复的结构证据默认 2，其他 1，乘 5，不能替代业务复核 |
| cost、risk | 简单局部调整一般取 1，涉及协作者一般取 2，各乘负 3 |
| impact、defects | 仅按已核实的人工材料评分，分别乘 8 和 6，未知项不加分并列出 |

每项人工因子用 0–3 整数，1–3 表示低至高，0 不作为该项加分依据。未知用省略字段表示。总分达到 70、42、20 分别取 P0、P1、P2，其余 P3。P0 还要求明确重大业务影响、非零缺陷证据和至少中等置信。低置信最高 P2。排序用于选择先核对的候选，禁止自动执行。

## 语义复核模板

| 任务及样本 | 频繁修改的原因与合理性 | 下一次同类需求影响 | 最小边界及反证 | 基线、目标和复算 | 决策与回退 |
|---|---|---|---|---|---|
| 真实编号及 2–5 个提交，样本不足据实 | 区分业务规则、同步契约和技术债 | 调用点、共享状态、事务或协议 | 先对照例外，再决定是否提取 | 按同一业务口径量化或说明应补采的数据 | 建议实施、待确认、暂不重构 |

例如两个入口计算相同费用且历史上共同演进，先核实单位、舍入、异常、计价日与适用客户是否相同。若属同一规则，将定义从两处收敛到一处，保留两个入口和各自例外。若合同允许独立调价，则保留两处并以清晰命名说明差异。以上数字仅示意。
