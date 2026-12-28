# 主助手的协作流程

1. 仅主助手调度。role=worker 只按随包指定的 worker 规范回传。不可用线程、多个 CLI 或角色扮演模拟并发。S 为当前技能绝对目录，R 为授权工程，D 为工程外全新的报告目录。先确认实际可同时派发的独立子助手数 N，最多 5，未知填 0。默认 swarm，实际上限取用户要求、宿主额度和 5 的最小值。--strategy 可选 swarm、auto、serial、static，--concurrency 可选 1 至 5。解释热点原因加 --explain。取证一次，追加 --host-slots N。多仓重复 --root，共用一份计划。下例假定有五个可用名额。

    python -I -B "<S>/scripts/run.py" dfx --commit HEAD --root "<R>" --out "<D>" --host-slots 5
    python -I -B "<S>/scripts/run.py" swarm next "<D>" --root "<R>"

2. 纯统计、static 或零任务直接交付静态结果，说明未做语义复核和缺失材料。有任务时读取 batch、dispatch 和 tasks。大任务首选在 next 命令后附加 --exchange "<本批全新临时目录>"，工具一次导出所有完整任务。主助手把每个 packet 的绝对路径和只读要求交给对应子助手。临时目录由宿主管理，位于所有工程及报告之外，禁止公开。若不用导出，某项 next_offset 非空时追加 --task 任务编号 --offset 下一偏移，把各页 subjects、rules、allowed_paths 与 evidence 合并，禁止多次派发同一任务。

3. native 时将各任务同轮并列发给独立子助手。CodeAgent 用原生 Agent 工具的 Explore 只读类型，Codex 在用户授权多 Agent 时使用原生独立上下文。不传父会话。只让 worker 用 Read 各读一次指定文件，不再用 Skill 加载。导出文件时把 dispatch_prompt 原样作为派发指令。直接传任务对象时，必须另附下列整段回包规则，勿只给规范路径。main 由主助手按同一规则亲自回读，禁止派发。未覆盖全部材料时标明 partial。

> {{DISPATCH_RULES}}

4. 同步收齐本批，优先把宿主返回的原始文本直接传给 submit --transcript - 的标准输入。可一次传多份独立 JSON，允许普通说明文字和 Markdown 围栏。已保存的原文可传 --transcript 文件路径（可重复）。每份必须带本批唯一 task_id，不读整段会话或其他工具日志。混入外部、重复或损坏的 JSON 时工具停止且不记批次。宿主不支持原文转发时使用 compact_template，只需中转一次。不得在命令中插值或执行回答。

   也可重复传 --reply-file 任务编号 文件路径，或让宿主把独立 JSON 存到 --exchange 目录的 reply 路径。传统输入为以 task_id 为键的 UTF-8 JSON 对象。缺包省略键，工具暂时失败填 {"error":"tool"}。不得让子助手写文件。不将原始回答写进报告。

    python -I -B "<S>/scripts/run.py" swarm preflight "<D>" --root "<R>" --batch 1 --transcript "<回答文件>"
    python -I -B "<S>/scripts/run.py" swarm submit "<D>" --root "<R>" --batch 1 --sent 3 --transcript "<回答文件>"
    python -I -B "<S>/scripts/run.py" swarm next "<D>" --root "<R>"

5. 有可复用的文件或数据流时先执行 preflight。只能单次转发文本时直接 submit --transcript -，内置同一校验。preflight 不写批次，不消耗重试。退出 1 时按 diagnostics 的任务和字段检查原始回答或修复传输问题，json[行,列] 从 1 开始，数组下标从 0 开始。不得猜填身份、证据或结论。外层信封损坏先重新封装。未修复的单项随其余结果一起 submit，仅失败任务按规则重派。--sent 为实际派发数，串行填 0。限流加 --limited。耗时自动从本批第一次 next 计至 submit，含等待及中转。宿主有实测值可传 --elapsed-ms 覆盖。有实际用量才传 --tokens。对每项已有的实测记录，在 submit 上追加 --task-elapsed 任务编号 毫秒。能观测起止时间则改用 --task-window 任务编号 开始毫秒 结束毫秒，同批须使用相同的时间基准。不可用批次时长、派发数或提交时间编造单任务数据。仅完整区间能核算峰值并发。

6. 每次提交后重新 next。仅对缺包、格式、可恢复引用错误和工具失败重派一次。跨仓或旧轮身份不符直接拒绝。重试失败、材料不足或依赖受阻时列明未覆盖项，禁止提前执行下游任务。关键争议使用中性 topic 及 yes/no。counter 只复核一轮，传问题和证据，不传投票或诱导性结论。输入变动时停止引用本轮结果，换新目录重新分析。tasks 为空才合并。

    python -I -B "<S>/scripts/run.py" swarm merge "<D>" --root "<R>"
    python -I -B "<S>/scripts/run.py" check "<D>"

7. 主助手回读跨模块调用、异常和资源生命周期，核对双方原始证据。依据 swarm/merged.json 写一份中文交付物，保留证据、反证、适用条件、冲突和未知项。跨语言关系核对协议、目标、调用点和字段，无法证实就标断点。只要视图时只交付视图。完整设计动笔前先读 references/output.md，再执行 scripts/evidence.py outline 和成稿 check。报告、缓存、人工稿和业务文件均不覆盖。禁止执行重构。说明真实派发数、接收数、批次、重试、计时来源和限制，不把额度当实测并发。
