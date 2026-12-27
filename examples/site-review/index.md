# Code Insight · 分析概要

运行 `20261227T021924Z-c8efc051`　仓库 `R-639dbf2e97`　模式 `full`

基线 `6799f99512246d3c6d763ac5c4a1acff38ea893d`（目标分支共同祖先），目标 `524170cae168cbdc14c90b2bfd044645a2c6a211`，发布候选 `1f36ac78bd1a7d3f1c36992729f94af550c513a5`。

目标文件 5 个，读入上下文共 12 个。历史单跑不扫描工作区正文。

- 扩展榜 5 项，存量榜 0 项。共同修改需核实是否属成套变更。
- 静态疑点 1 项，需排除合理的职责分离。
- 留存相关记录 0 项，应用轮转和远端保留分别确认。
- 设计证据 61 条。图表为静态候选，运行命令 check 核对结构，再由助手核实业务语义。
- DFx 共 66 个场景检查项，未知 61 项。优先核对 [增量判定与证据](dfx.md)。
- 建议任务 1 项。收益为待验证目标，未执行变更。

## 运行与产物

|模块|状态|说明|报告|
|---|---|---|---|
|设计取证与绘图|执行|首次采集|[design-draft.md](design-draft.md) · [evidence.jsonl](evidence.jsonl) · [inventory.json](inventory.json)|
|历史热点|执行|首次采集|[hotspots.json](hotspots.json) · [hotspots.md](hotspots.md)|
|静态质量|执行|首次采集|[code-health.json](code-health.json) · [code-health.md](code-health.md)|
|重构建议|执行|按当前策略重新评估，未执行重构|[refactor-plan.md](refactor-plan.md) · [refactor-tasks.json](refactor-tasks.json)|
|DFx 判定|执行|首次采集|[dfx.json](dfx.json) · [dfx.md](dfx.md)|
|日志老化|执行|首次采集|[log-retention.json](log-retention.json) · [log-retention.md](log-retention.md)|

[运行记录](run.json)

[变更索引](changes.json)

[场景、证据和任务关联](trace.json)

仓库内证据用相对路径、符号与行号定位。多仓引用请使用仓库编号加本地编号。所有结论受静态材料限制，未运行被分析工程。
