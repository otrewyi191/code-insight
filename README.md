# Code Insight

[![Build Skill ZIP](https://github.com/otrewyi191/code-insight/actions/workflows/skills.yml/badge.svg?branch=main)](https://github.com/otrewyi191/code-insight/actions/workflows/skills.yml)
[English](README.en.md) · [使用手册](docs/usage.md) · [评审示例](examples/submit/dfx-review.md) · [数据契约](CONTRACT.md) · [变更记录](CHANGELOG.md)

Code Insight 从 Java 和 Python 源码、配置及本地 Git 历史提取证据，生成中文设计初稿、4+1 架构视图、变更评审和重构建议。可以直接用 Python 运行，也可以把六个 Skill 安装给编程助手。

## 默认用 Swarm 复核

从 2.1.0 起，主助手先取证一次，再将独立的语义问题交给宿主原生子 Agent，收齐回包、核验证据并交付一份中文报告。用户只需描述任务。参见[三路复核实录](examples/swarm/dfx-review.md)，其中一个站点关闭时会跳过导入，切面仍可能记为成功。

| 策略 | 可以直接发给助手的指令 |
| --- | --- |
| 自动选择 | 自动选择并行方式，解释最近 180 天订单模块的热点原因。 |
| 默认 Swarm | 用 Swarm 评审本次提交的 DFx，核对调用链、实际业务动作与失败日志。 |
| 强制串行 | 串行逆向生成订单模块的详细设计和 4+1 视图，不派发子任务。 |
| 仅取证 | 对本次提交做完整分析，跳过语义复核。 |

默认每批最多 5 项，实际并发上限取用户设置与宿主可用名额的较小值。单任务、并发 1 或无原生工具时由主助手串行回读。只看热点榜单时直接返回统计。单独运行 Python 只会取证并准备计划。公司 CodeAgent 需由主助手使用原生 Agent 工具同轮派发 Explore 子助手。参见 [CodeAgent 验收指令和命令行协议](docs/swarm.md)。

### 2.5.0 如何交接回包

1. 用 `swarm next --exchange` 导出全新批次目录。命令输出和每个任务文件都带 `dispatch_prompt`，原样派发。精简格式仍是四项一组，派发示例给出两个完整条目。工具能识别无歧义的平铺条目，按原顺序分组后核验证据。查看 `repairs` 确认自动修正记录。
2. 只读 Explore 优先使用宿主完成回调，调用 `swarm capture` 接收单份原始回答。没有回调时用 `--host-results` 读取宿主导出的本批最终回答，或用 `--transcript` 逐行交接。只有会话文字且无法转发时，主助手仍须中转。语法损坏的回包独立报错，合法任务照常提交。支持严格隔离单文件权限的宿主还可显式启用 `--worker-output`。
3. 即使回包损坏或缺失，也可提交真实的 `--task-window` 或 `--task-elapsed`。预检时看 `untimed_rejections`，提交时一并传入时间窗，合并后看 `summary.rejected_duration_ms`。
4. 汇总复核等待上游重试结束。仍有可用输入时按部分覆盖交付，同时列出上游缺口。若没有可用上游，连续两次格式失败的前置任务可用完整模板再试一次。详见[交接示例和指标解释](docs/swarm.md)。

只需要机器清单时可执行 `python -I -B run.py full --strategy static --root "../project" --out "../report"`。要生成完整设计，先读[交付规范](skills/code-insight/references/output.md)，在取证之后用 `python -I -B skills/code-insight/scripts/evidence.py outline "../report"` 查看本次章节和图表要求。成稿用同一脚本的 `check` 命令校验。

## 下载与安装

- **最新构建**　登录 GitHub，打开 [Build Skill ZIP](https://github.com/otrewyi191/code-insight/actions/workflows/skills.yml?query=branch%3Amain)，选择最近一次成功的 `main` 推送，在 **Artifacts** 下载 `code-insight-<版本>.zip`。运行摘要包含下载链接和 SHA-256。
- **正式版**　[下载完整安装包 code-insight.zip](https://github.com/otrewyi191/code-insight/releases/latest/download/code-insight.zip)。[Releases](https://github.com/otrewyi191/code-insight/releases) 还提供版本包、六个独立专项包和 `SHA256SUMS.txt`。
- **源码**　也可以直接克隆仓库。源码包含所有运行脚本。六个独立 ZIP 在构建时生成，随完整安装包放在 `packages/` 中。

将工具解压或克隆到待分析项目之外，进入包含 `run.py` 和 `install.py` 的目录。需要 Python 3.9+，推荐 3.12。差异与热点分析还需要本地 Git。脚本只用标准库，无需 API Key、JDK 或业务依赖。

Windows 可在下载目录用 Python 标准库解压到新目录，支持带盘符和空格的路径。

```powershell
python -I -B -m zipfile -e ".\code-insight.zip" ".\insight-2.5"
Set-Location ".\insight-2.5\code-insight-2.5.0"
python -I -B run.py --version
```

### 安装给编程助手

将目标换成助手使用的技能目录。例如，在用户目录下安装给 Codex 使用。

**Windows PowerShell**

```powershell
python -I -B install.py --dest "$HOME\.agents\skills"
```

**Linux / macOS**

```bash
python3 -I -B install.py --dest "$HOME/.agents/skills"
```

安装器保留同版本文件，发现不同内容会停止。升级前请将旧目录移出技能路径并备份。完整包需要共享目录 `_reverse_core`，请用安装器一起复制。只需一个专项时，先解压 `packages/` 下对应的 ZIP，再运行其中的 `install.py`。独立设计版和完整主技能同名，请二选一。

让助手读取 [code-insight 的指令](skills/code-insight/SKILL.md)，然后试试“评审当前分支相对 main 的 DFx，只列新增风险、证据位置和待确认项”。

## 用示例工程试跑

命令行可直接运行。下面的命令创建一个虚构的 Java / Python 项目和本地 Git 历史，评审最近一次提交并校验报告。请使用尚不存在的示例和输出目录。在 Windows 上可将 `python3` 换为 `python` 或 `py -3`。

```bash
python3 -I -B examples/site_demo.py "../ci-sample"
python3 -I -B run.py dfx --root "../ci-sample" --commit HEAD --out "../ci-submit"
python3 -I -B run.py check "../ci-submit"
```

打开 `../ci-submit/index.md` 查看摘要，按 `dfx.md` 中的规则编号核对证据。`run.json` 记录实际基线、范围和跳过项。省略 `--out` 时，终端 JSON 的 `out` 字段指向新报告。

### 选择分析模式

| 想回答的问题 | 模式 | 技能与示例 |
| --- | --- | --- |
| 入口如何连接服务、表和异常处理？ | `design`、`views` | [设计与 4+1 视图](examples/result/design.md) |
| 哪些代码存在耦合或重复？ | `quality` | [静态质量报告](examples/benefit/code-health.md) |
| 新增和存量修改分别集中在哪些文件？ | `hotspots` | [Git 热点两榜](examples/benefit/hotspots.md) |
| 哪些重构值得优先复核？ | `advise` | [重构建议](examples/benefit/refactor-plan.md) · [任务 JSON](examples/benefit/refactor-tasks.json) |
| 变更或热点有哪些 DFx 风险？ | `dfx`、`hot-dfx` | [评审报告](examples/submit/dfx.md) · [11 个维度、33 条内置规则](skills/dfx-review/references/rules.md) |
| 日志在哪一层轮转和清理？ | `logs` | [留存报告](examples/site-review/log-retention.md) |

用 `full` 组合全部能力。替换项目路径后，可直接运行以下命令。

```bash
python3 -I -B run.py dfx --root "../service" --base main --rev HEAD
python3 -I -B run.py dfx --root "../service" --worktree --dimension audit,diagnosis
python3 -I -B run.py hotspots --root "../service" --days 180 --top 15
python3 -I -B run.py full --root "../service" --scope all
```

脚本只读分析目标，不执行目标代码、不主动联网、不自动重构。设计意图、运行时配置和业务影响仍需复核。模型调用由宿主管理，请确认代码和报告的访问权限。详见[使用手册](docs/usage.md)、[数据契约](CONTRACT.md)和[原版验收记录](TEST-REPORT.md)。

## 构建与发布

[GitHub Actions 工作流](https://github.com/otrewyi191/code-insight/blob/main/.github/workflows/skills.yml) 在每次推送、拉取请求更新和手动运行时执行测试，校验示例，构建总包和六个独立包，再解压并验证安装后的入口。全部通过后上传当次构建的 ZIP。一次推送包含多个提交时，构建该次推送的最终版本。

在 Git 克隆目录中复现构建。脚本读取 Git 已跟踪文件的当前内容，新增的源码需先用 `git add` 纳入跟踪。

```bash
git clone https://github.com/otrewyi191/code-insight.git
cd code-insight
python3 -B -m unittest discover -s tests -v
python3 -I -B tools/build.py
python3 -I -B tests/verify_packages.py --archive dist/code-insight.zip
```

`dist/` 包含相同内容的版本包和 `code-insight.zip`，以及外部校验清单。每个 ZIP 内另有逐文件校验清单。生成物无需提交。

正式发布时更新 [VERSION](skills/_reverse_core/VERSION) 和 [CHANGELOG.md](CHANGELOG.md)，提交并推送，再推送与版本号一致的新标签。例如发布 `2.5.0` 时执行以下命令。

```bash
git tag -a v2.5.0 -m "Code Insight 2.5.0"
git push origin v2.5.0
```

仅版本标签触发发布。工作流会检查标签、复核 ZIP 摘要并生成发布说明。第三方材料的来源、校验值和许可见[来源与署名](third_party/README.md)。
