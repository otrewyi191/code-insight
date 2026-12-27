# 主助手的协作流程

1. 仅主助手调度。收到 role=worker 的任务后立即停止本流程，按随包指定的 worker 规范回传。原生工具无法使用时亲自串行复核。不得开线程、启动多个 CLI、让一个模型分饰多角或虚构工具参数。
2. S 为当前技能绝对目录，R 为授权工程，D 为工程外全新的报告目录。先确认宿主可同轮使用的独立子助手数 N，最多声明 5，未知填 0。默认 swarm，每批 3 项。按用户意图解析 --strategy auto|swarm|serial、--concurrency 1..5，解释热点原因加 --explain。仅运行选中的取证命令一次，追加 --host-slots N。多仓重复 --root，共用一份计划。入口示例

```bash
python -I -B "<S>/scripts/run.py" dfx --commit HEAD --root "<R>" --out "<D>" --host-slots 3
python -I -B "<S>/scripts/run.py" swarm next "<D>" --root "<R>"
```

3. 纯统计或零任务直接交付静态结果，说明缺失材料。有任务时，读取 next 的 batch、dispatch 和 tasks。native 表示按任务逐一把完整对象作为自包含指令，在同一轮并列发给原生子助手。CodeAgent 用实际提供的 Agent 工具、Explore 只读子类型，Codex 在用户授权多 Agent 时用原生独立上下文。不要传入父会话。只让 worker 用 Read 各读一次 read_once 中的文件，禁止再用 Skill 加载。main 表示主助手自己按同一证据约束回读，不派发。不要用计划批大小报告实际并发。
4. 同步收齐本批回包，确认身份、范围、脱敏和证据。以 task_id 为键，值为回包对象或原始 JSON 字符串，用 UTF-8 标准输入交给 submit。不要在命令中执行或插值拼接不受信回复。缺包省略对应键，工具暂时失败用 {"error":"tool"}。损坏的外层信封仅重新封装。--sent 为宿主确认实际派发数，串行填 0。若遇限流加 --limited，下一批降低额度。只有能实测才传 --elapsed-ms、--tokens。无数据就省略。不得将未验证回包存入报告。

```bash
python -I -B "<S>/scripts/run.py" swarm submit "<D>" --root "<R>" --batch 1 --sent 3
python -I -B "<S>/scripts/run.py" swarm next "<D>" --root "<R>"
python -I -B "<S>/scripts/run.py" swarm merge "<D>" --root "<R>"
python -I -B "<S>/scripts/run.py" check "<D>"
```

5. 每次提交后重新 next，严格按新批次执行，tasks 为空才 merge。缺包、格式或工具错误最多重派一次，第二次失败保留未覆盖。材料不足用 partial 或 blocked，禁止重派。依赖未完成时不得提前执行。审核分歧时先回读双方原始证据，关键命题用相同 topic 及 yes/no 表示。counter 任务仅一轮，传中性问题和证据，不传投票或诱导性结论。不得按多数决。仍未解决的写明缺项。分析期间输入变化时停止引用该轮结论，在新目录重做。
6. 只由主助手将 swarm/merged.json 中已核实的结论整合成一份所选模式的中文交付物。去重交叉意见，保留证据、反证、适用条件、未覆盖任务、冲突和未知项。仅 views 时只交付视图。跨语言关系核对协议、目标、调用点和字段，无法证实就标断点。禁止落地执行重构。报告、缓存、人工稿和任何业务文件均不覆盖。说明实际模式、实际派发、批次和已观测限制。

任务分页。派发前如某项 next_offset 非空，主助手用同一 next 命令追加 --task 任务编号 --offset 下一偏移，按需将各页的 subjects、rules 和 evidence 合并到该任务。禁止因分页重复派发。材料过多时标明实际复核范围，未覆盖部分记 partial。
