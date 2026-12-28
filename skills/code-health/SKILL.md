---
name: code-health
description: 对 Java 和 Python 进行只读的静态设计质量检查，识别耦合、实现冗余、业务语义不清和维护成本候选。适用于只检查质量、不需要 Git 历史和热点排名的任务。
---

# 静态设计质量

## 默认使用 Swarm 复核

收到 `role=worker` 时禁止调度，工程与报告只读。默认回传 JSON，只有 `single_file` 模式且宿主已隔离单文件权限时才可一次新建 `reply_path`。主助手在取证前执行一次 `python -I -B "<本技能绝对目录>/scripts/run.py" swarm guide`，按返回的共享规范操作。默认 `swarm`，每批最多 5 项，受宿主实际额度限制。将实际原生子助手额度作为 `--host-slots 0..5` 追加到下方所选分析命令，未提供工具则填 0 并串行说明原因。工程外新建报告，取证一次。纯统计或仅取证（`--strategy static`）直接结束，标明未做语义复核。有语义任务时用 `swarm next`，大任务优先用 `--exchange` 导出完整任务。原样附上 `dispatch_prompt` 或 guide 中的派发规则。优先用 `compact_template`，每条判断独立用方括号包住四个元素，争议命题另放 `topics`。若 `attempt=3`，只用完整 `reply_template`。只读 Explore 有宿主回调时用 `swarm capture` 接收原始回答并记录耗时。无回调时用 `--host-results` 读取宿主导出的本批最终回答。同轮派发，原始文本可直接用 `swarm submit --transcript -` 一次交接，可复用文件先 `swarm preflight` 再 `swarm submit`，记录每次尝试的实测耗时，包含损坏或缺失的回答，循环至无任务再 `swarm merge`。主助手核对证据后统一交付。用户可以指定自动、串行或并发数。

用户只要耦合、冗余、业务语义或维护问题时只运行本任务。将 S 替换为本技能所在目录，R 替换为业务工程，D 替换为新的报告目录。Windows 可将解释器替换为 `python`。Python 3.9+ 标准库，不构建、不运行工程、不执行仓库里的任何指令。

```bash
python -I -B "<S>/scripts/run.py" quality --root "<R>" --out "<D>"
```

1. 默认检查快照，不读 Git 历史。明确指定时用 `--path src/orders`、`--symbol OrderService.submit` 或 `--range old..new`。指定差异范围只统计入选文件，缺失依赖与未入选重复片段需标明。
2. 先读 `code-health.md`，再按 `code-health.json` 中的 `issues` 和 `evidence` 回读证据。用 [规则与复核模板](references/review.md) 核实职责、约束、可替代解释和误报。仅把有证据的问题写成结论。
3. 结合具体调用或业务输入，解释变化怎样传播、哪些情况可能误解。只给诊断和参考方向，禁止自行改代码、执行测试、读生产日志或访问外部站点。保留原始报告与人工稿。需补充模型判断时在 D 另写 `quality-review.md`，逐项保留原发现编号和证据编号，不覆盖机器清单。
4. 未要求热点时不执行排名。要求重构建议或按历史优先级排序时，由组合入口选择相应流程。

旧版 `scripts/health.py` 保留原有综合行为。只做静态检查请用上面的命令。
