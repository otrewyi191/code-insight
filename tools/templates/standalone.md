# Code Insight {version} · {skill}

本包可单独解压运行。仅需 Python 3.9+ 标准库，历史和版本差异需本地 Git。无需安装第三方库、运行目标项目或联网。目录用引号包围，Windows 可将 python3 换为 python。只读分析，选择工程外全新的报告路径。

语义复核默认 Swarm，每批最多 5 项，受宿主额度限制。大任务可用 `swarm next --exchange`，派发时原样附上 `dispatch_prompt`。只读 Explore 可由宿主回调用 `swarm capture` 接收。无回调时可用 `--host-results` 读取宿主导出的本批最终回答。精简回包每项固定 4 个元素，独立用方括号包住，命题单放 `topics`。若 `attempt=3`，只用完整 `reply_template`。宿主原始文本也可直接交给 `swarm submit --transcript -`。可复用的文件先用 `swarm preflight` 检查。仅需机器结果可加 `--strategy static`。用 `python -I -B run.py swarm guide` 阅读宿主派发流程。只有主助手可以调用原生子 Agent，单独运行脚本只取证和准备计划。无工具时主助手串行回读。

```bash
python3 -I -B run.py {mode} --root "../project" --out "../report"
python3 -I -B run.py check "../report"
python3 -I -B run.py --help
```

先读 `index.md` 与 `{report}`。若使用本地助手，复制 `skills/{skill}` 整个目录，或运行 `python3 -I -B install.py --dest "../local-skills"`。完整说明见 [独立工作流](skills/{skill}/SKILL.md)。默认参数为 180 天、最多 1,500 条历史、每榜 15 项、单文件 2 MiB。仅运行所选任务需要的模块。可用 `--reuse` 指定同版本报告或 `--cache` 指定工程外目录。已有目录不覆盖。

生成虚构样例可执行 `python3 -I -B examples/site_demo.py "../synthetic"`，这只在全新目录创建本地样例 Git 仓库。正式分析时不要运行目标源码、登录环境、写入生产数据或执行重构。模型负责语义复核，命令行只产出静态材料。运行所需依赖已置于本目录内，保留原层次。[来源与许可](third_party/README.md)中的原始快照位置以完整工具包为准。
