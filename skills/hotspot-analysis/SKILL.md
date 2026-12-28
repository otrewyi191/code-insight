---
name: hotspot-analysis
description: 只读分析本地 Git 中 Java、Python 及相关配置的新增需求扩展信号、存量修改热点、共同变更和复杂度趋势。适合只要两榜和联动或只统计近期频繁修改的位置。
---

# 历史热点

## 默认使用 Swarm 复核

收到 `role=worker` 时禁止调度，工程与报告只读。默认回传 JSON，只有 `single_file` 模式且宿主已隔离单文件权限时才可一次新建 `reply_path`。主助手在取证前执行一次 `python -I -B "<本技能绝对目录>/scripts/run.py" swarm guide`，按返回的共享规范操作。默认 `swarm`，每批最多 5 项，受宿主实际额度限制。将实际原生子助手额度作为 `--host-slots 0..5` 追加到下方所选分析命令，未提供工具则填 0 并串行说明原因。工程外新建报告，取证一次。纯统计或仅取证（`--strategy static`）直接结束，标明未做语义复核。有语义任务时用 `swarm next`，大任务优先用 `--exchange` 导出完整任务。原样附上 `dispatch_prompt` 或 guide 中的派发规则。优先用 `compact_template`，每条判断独立用方括号包住四个元素，争议命题另放 `topics`。若 `attempt=3`，只用完整 `reply_template`。只读 Explore 有宿主回调时用 `swarm capture` 接收原始回答并记录耗时。无回调时用 `--host-results` 读取宿主导出的本批最终回答。同轮派发，原始文本可直接用 `swarm submit --transcript -` 一次交接，可复用文件先 `swarm preflight` 再 `swarm submit`，记录每次尝试的实测耗时，包含损坏或缺失的回答，循环至无任务再 `swarm merge`。主助手核对证据后统一交付。用户可以指定自动、串行或并发数。

只运行本地 Git 历史与双侧符号分析。禁止调用全量静态体检、设计绘图、DFx、日志老化和重构建议。使用 Python 3.9+ 标准库与已有 Git。将 S 替换为技能目录，R 为授权工程，D 为新的报告目录。Windows 可用 `python`。

```bash
python -I -B "<S>/scripts/run.py" hotspots --root "<R>" --out "<D>" --days 180 --limit 1500 --top 15
```

1. 用户指定分支、范围或对象时，追加 `--rev main`、`--range v1..v2`、`--path src/orders` 或 `--symbol OrderService.submit` 等对应参数。不能把一个提交当成一个需求。不得执行工作区脚本、切换分支、拉取远端或修改 Git。
2. 阅读 `hotspots.md` 与 `run.json`，核对窗口、截断、排除及实际执行模块。按 [统计口径和模板](references/statistics.md) 区分新文件、存量扩展和既有规则修改。对重合文件分别给两类变化的位置与证据。
3. 需要解释时按 `hotspots.json` 中 `evidence` 的提交号、路径与双侧位置回读获准的对象，保留样本量、版本、类和方法。无历史或部分降级时说明证据范围，不外推。只保留脱敏统计和必要相对路径。
4. 输出两榜及联动，区分共同演进和待核实的业务耦合。未要求深度诊断时结束。
