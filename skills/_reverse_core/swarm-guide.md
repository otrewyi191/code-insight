# 主助手的协作流程

1. 仅主助手调度。role=worker 只按随包指定的 worker 规范回传。不可用线程、多个 CLI 或角色扮演模拟并发。S 为当前技能绝对目录，R 为授权工程，D 为工程外全新的报告目录。先确认实际可同时派发的独立子助手数 N，最多 5，未知填 0。默认 swarm，实际上限取用户要求、宿主额度和 5 的最小值。--strategy 可选 swarm、auto、serial、static，--concurrency 可选 1 至 5。解释热点原因加 --explain。取证一次，追加 --host-slots N。多仓重复 --root，共用一份计划。下例假定有五个可用名额。

    python -I -B "<S>/scripts/run.py" dfx --commit HEAD --root "<R>" --out "<D>" --host-slots 5
    python -I -B "<S>/scripts/run.py" swarm next "<D>" --root "<R>"

2. 纯统计、static 或零任务直接交付静态结果，说明未做语义复核和缺失材料。有任务时读取 batch、dispatch 和 tasks。大任务首选在 next 命令后附加 --exchange "<本批全新临时目录>"，工具一次导出所有完整任务。主助手把每个 packet 的绝对路径和只读要求交给对应子助手。临时目录由宿主管理，位于所有工程及报告之外，禁止公开。若不用导出，某项 next_offset 非空时追加 --task 任务编号 --offset 下一偏移，把各页 subjects、rules、allowed_paths 与 evidence 合并，禁止多次派发同一任务。

3. native 时将各任务同轮并列发给独立子助手。CodeAgent 用原生 Agent 工具的 Explore 只读类型，Codex 在用户授权多 Agent 时使用原生独立上下文。不传父会话。只让 worker 用 Read 各读一次指定文件，不再用 Skill 加载。把 next --exchange 输出或对应 .task.json 中的 dispatch_prompt 原样作为派发指令，两者相同。重试时务必使用新版指令，其中有上次失败原因和位置。直接传任务对象时，必须另附下列整段回包规则，勿只给规范路径。main 由主助手按同一规则亲自回读，禁止派发。未覆盖全部材料时标明 partial。

> {{DISPATCH_RULES}}

4. 选用宿主实际具备的交接方式，等待本批结束再提交。首选只读 Explore 加宿主完成回调。宿主每收到一份回答，就把原文从标准输入交给 capture，绝不把回答拼进命令。--task 使用派发时的本批编号。可在此处附上 --task-window 任务编号 开始毫秒 结束毫秒，即使无回答也能用空标准输入登记时间。已登记的任务不再重复传入计时。

    python -I -B "<S>/scripts/run.py" swarm capture "<D>" --root "<R>" --batch 1 --exchange "<本批目录>" --task "<任务编号>"
    python -I -B "<S>/scripts/run.py" swarm preflight "<D>" --root "<R>" --batch 1 --exchange "<本批目录>"
    python -I -B "<S>/scripts/run.py" swarm submit "<D>" --root "<R>" --batch 1 --sent 3 --exchange "<本批目录>"

   仅当宿主可强制限制子助手只在本任务 reply_path 新建一个文件时，允许在 next --exchange 后加 --worker-output。该参数仅声明交接方式，不赋予写权限。只读 Explore 不使用此选项。禁止覆盖已有回包或写业务文件。未验内容仅留在主助手私有交接目录。

   无回调时优先检查宿主能否导出本批最终回答。可将宿主提供的 JSON 数组、JSONL 或单个结果直接传给 preflight 和 submit 的 --host-results 文件路径，可重复传入或用 - 从标准输入读取。支持原始回答字符串、回包对象或带 result / content 的最终结果。宿主可随记录提供 task_id、attempt 和 start_ms、end_ms 或 duration_ms。只导入本批最终回答，禁止搜集会话历史、工具日志或内部缓存。没有导出或转发能力时仍须主助手中转。

   也可传 --reply-file 任务编号 文件路径，或 --transcript 文件路径（可重复），也可用 --transcript - 读取宿主原始文本。每份回答独占一行且行首直接写左花括号。语法损坏的行单独列入 parse_errors，其他任务仍可提交。外仓编号、重复编号或重名键仍须先排除混批。不能自动转发时仅中转一次精简回包。传统按 task_id 索引的外层 JSON 仍须合法，缺包省略键，工具暂时失败填 {"error":"tool"}。

5. 有可复用的文件或数据流时先执行 preflight。只能单次转发文本时直接 submit --transcript -，内置同一校验。preflight 不写批次，不消耗重试。repairs 标记已自动修正且通过校验的平铺条目，无需重派。退出 1 时按 diagnostics 的任务和字段检查原始回答或修复传输问题，json[行,列] 从 1 开始，数组下标从 0 开始。不得猜填身份、证据或结论。外层信封损坏先重新封装。未修复的单项随其余结果一起 submit，仅失败任务按规则重派。--sent 为实际派发数，串行填 0。限流加 --limited。耗时自动从本批第一次 next 计至 submit，含等待及中转。宿主有实测值可传 --elapsed-ms 覆盖。有实际用量才传 --tokens。从派发开始按任务编号记录每次返回时间，包含格式损坏、工具失败和超时。预检及提交都带上相同的实测参数，预检不会保存计时。提交前检查 untimed_rejections，按实际派发记录补齐遗漏。对每项已有的实测记录，在命令上追加 --task-elapsed 任务编号 毫秒。能观测起止时间则改用 --task-window 任务编号 开始毫秒 结束毫秒，同批须使用相同的时间基准。不可用批次时长、派发数或提交时间编造单任务数据。有时间窗就报告已观测峰值。标记 lower_bound 时说明仅为下限，同时列出 window_count、计时缺测数和实际派发数，禁止当作完整统计。

6. 每次提交后重新 next。缺包、格式、可恢复引用错误和工具失败通常共用一次重试。跨仓或旧轮身份不符直接拒绝。等待上游尝试结束，按 next 派发。advise 有可用输入时可在部分上游缺失时继续，必须披露 incomplete_dependencies。若没有可用上游，工具可能对连续两次格式错误的前置任务再给一次机会。attempt=3 只用完整 reply_template，直接派发时用该任务的 reply_rules 替代通用精简规则。依赖仍受阻时列明未覆盖项。关键争议使用中性 topic 及 yes/no。counter 只复核一轮，传问题和证据，不传投票或诱导性结论。输入变动时停止引用本轮结果，换新目录重新分析。tasks 为空才合并。

    python -I -B "<S>/scripts/run.py" swarm merge "<D>" --root "<R>"
    python -I -B "<S>/scripts/run.py" check "<D>"

7. 主助手回读跨模块调用、异常和资源生命周期，核对双方原始证据。依据 swarm/merged.json 写一份中文交付物，保留证据、反证、适用条件、冲突和未知项。跨语言关系核对协议、目标、调用点和字段，无法证实就标断点。只要视图时只交付视图。完整设计动笔前先读 references/output.md，再执行 scripts/evidence.py outline 和成稿 check。报告、缓存、人工稿和业务文件均不覆盖。禁止执行重构。说明真实派发数、接收数、批次、重试、计时来源、被拒尝试实测耗时 rejected_duration_ms 和限制，不把额度当实测并发。
