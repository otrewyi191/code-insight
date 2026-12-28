---
name: refactor-advisor
description: 结合 Java、Python 的两类热点与结构证据提出可验证的小步重构建议，输出收益与风险分开的 P0 至 P3 任务清单，并能复用已有报告重新排序。只分析和建议，不执行重构。
---

# 重构建议

## 默认使用 Swarm 复核

收到 `role=worker` 时禁止调度，工程与报告只读。默认回传 JSON，只有 `single_file` 模式且宿主已隔离单文件权限时才可一次新建 `reply_path`。主助手在取证前执行一次 `python -I -B "<本技能绝对目录>/scripts/run.py" swarm guide`，按返回的共享规范操作。默认 `swarm`，每批最多 5 项，受宿主实际额度限制。将实际原生子助手额度作为 `--host-slots 0..5` 追加到下方所选分析命令，未提供工具则填 0 并串行说明原因。工程外新建报告，取证一次。纯统计或仅取证（`--strategy static`）直接结束，标明未做语义复核。有语义任务时用 `swarm next`，大任务优先用 `--exchange` 导出完整任务。原样附上 `dispatch_prompt` 或 guide 中的派发规则。优先用 `compact_template`，每条判断独立用方括号包住四个元素，争议命题另放 `topics`。若 `attempt=3`，只用完整 `reply_template`。只读 Explore 有宿主回调时用 `swarm capture` 接收原始回答并记录耗时。无回调时用 `--host-results` 读取宿主导出的本批最终回答。同轮派发，原始文本可直接用 `swarm submit --transcript -` 一次交接，可复用文件先 `swarm preflight` 再 `swarm submit`，记录每次尝试的实测耗时，包含损坏或缺失的回答，循环至无任务再 `swarm merge`。主助手核对证据后统一交付。用户可以指定自动、串行或并发数。

将 S 替换为本技能目录，R 为授权工程，D 为新报告目录。使用现有 Python 3.9+ 和本地 Git，Windows 可用 `python`。独立包内置所需静态和历史分析模块，不依赖其他安装目录。

```bash
python -I -B "<S>/scripts/run.py" advise --root "<R>" --out "<D>" --days 90
python -I -B "<S>/scripts/run.py" advise --root "<R>" --out "<另一新目录>" --days 90 --reuse "<D>" --policy "<优先级配置.json>"
```

1. 默认先统计过去 180 天最多 1,500 个本地提交，两榜各取前 15 个文件。只复核入榜对象。无可靠历史时允许在指定范围仅依据静态事实提议，明确缺失的频次和联动数据。用户提供历史报告时保持同一参数，用 `--reuse` 校验后复用。不得将上次结论直接视作当前事实。
2. 优先检查两榜首位和叠加结构疑点的对象。读 `refactor-plan.md` 和 `refactor-tasks.json` 的 `focus`。按 `evidence_ids` 回查 `hotspots.json`、`code-health.json`。每个重点对象尽量抽查 2–5 个不同提交，核对双侧行号和当时路径。只看到少量样本时说明数量。
3. 按 [任务契约和复核模板](references/tasks.md) 判别频繁变化的真实原因、联动机制、可能的反证、下一次类同需求的修改范围，区分合理增长与值得改的痛点。对可疑但低频的严重问题单列风险。证据不足可列观察项。
4. 保留机器清单，模型复核结果另写 D 下的 `refactor-review.md`，沿用场景、问题和任务编号。不要为得分杜撰业务损失、故障、节省工时或预计收益率。不修改工程、生成或运行测试、提交、部署或创建 MR，不向外上传。所有任务仅允许交给下游评估。
