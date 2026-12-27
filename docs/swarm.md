# Swarm 使用与验收

## 在 CodeAgent 上第一次验收

进入完整包根目录。把下面这段作为一条指令发给 CodeAgent。示例生成器只在新路径内创建虚构源码和本地提交，不运行示例服务。

> 使用当前目录 skills/code-insight/SKILL.md 和其中的 swarm guide。用 python -I -B examples/site_demo.py 在系统临时目录下创建一个全新样例目录，追加 --as-of 2026-12-27。只评审该样例 HEAD 的 service/SiteJob.java，运行 dfx --commit HEAD --path service/SiteJob.java，报告用样例仓库外的新目录。默认 Swarm，并发 3。先确认原生 Explore 可用额度，再按 next 将调用链、实际业务动作、失败与默认日志三个任务同轮发给独立只读子 Agent。收齐并逐项校验 JSON，按需重试、合并和 check。核实提前返回是否记为成功、异步提交能否代表执行完成，以及默认日志能否定位。只交付一份中文评审，列证据、未知项、批次、实际派发和报告位置。只有观测到执行时间重叠才说并行已验证。无工具则主助手串行并注明原因。禁止执行样例业务或修改任何已有工程。

CodeAgent 的环境评估显示原生 Explore 可同轮派发，5 是已观测峰值。工具默认一次 3 项，允许 1 至 5。无需共享任务列表、后台轮询、平台任务编号、嵌套 Agent 或外部模型接口。此版本已在 Codex 实测，尚未在公司 CodeAgent 复测。

## 常用指令

- 自动选择并行方式，解释过去 180 天最值得复核的热点原因。
- 用 Swarm 并发 3 个 Agent 评审本次提交的 DFx，只列新增风险与反证。
- 串行生成订单模块详细设计和 4+1 视图，不派发子任务。

`swarm` 为默认策略，优先并行处理存在独立证据的任务。`auto` 还会将只有两个轻量候选、每个最多两条证据的复核留给主助手。`serial` 禁止派发。没有原生工具或并发为 1 时由主助手串行复核。纯统计、无候选或只有一个任务时不启动多个助手。Python 不调用模型。宿主负责确认可用工具、额度和授权。

## 工具如何交接

以完整包为例。安装后把 `run.py` 换成技能目录的 `scripts/run.py`。Windows 使用 `python`，Linux 也可以用 `python3`。用户不需要手工传递回包。下面的命令供宿主集成与排查使用。

```powershell
python -I -B run.py swarm guide
python -I -B examples/site_demo.py "../swarm-site" --as-of 2026-12-27
python -I -B run.py dfx --root "../swarm-site" --commit HEAD --path service/SiteJob.java --host-slots 3 --out "../swarm-review"
python -I -B run.py swarm next "../swarm-review" --root "../swarm-site"
```

- `--host-slots` 表示实际可用的独立助手数，缺省 0。不要仅凭用户要求就宣称宿主有工具。`--strategy` 和 `--concurrency` 显式参数优先。热点榜单仅在要求原因或设置 `--explain` 时安排语义任务。
- `next` 返回 `batch`、`dispatch`、`tasks`。主助手按任务读出自己的包，原生派发使用 `native`，主助手亲自处理使用 `main`。当某项 `next_offset` 非空，用相同命令追加 `--task <task_id> --offset <next_offset>` 分页，默认 60 项。分页不增加派发次数。
- `submit` 从标准输入读取 UTF-8 JSON 对象。键为任务编号，值为对应只读回包。以下命令假设宿主已在内存变量 `$replies` 中按编号组织好真实回包。不要在命令字符串中执行子助手文本。

```powershell
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$replies | ConvertTo-Json -Depth 20 -Compress | python -I -B run.py swarm submit "../swarm-review" --root "../swarm-site" --batch 1 --sent 3
python -I -B run.py swarm next "../swarm-review" --root "../swarm-site"
```

批号取本轮返回值，`--sent` 只计宿主实际发出的任务，串行填 0。若限流加 `--limited`，下批额度减 1，最低为 1。可选 `--tokens`、`--elapsed-ms`，无法观察请省略。原始回包的可用示例见[首批记录的 results 字段](../examples/swarm/swarm/batch-000001.json)，其身份和证据仅属于该次运行。

当 `tasks` 为空时再执行下列命令。主助手独立复查关键事实，将结果写在新报告中，例如 `dfx-review.md`。不得覆盖机器产物或已有人工稿。

```powershell
python -I -B run.py swarm merge "../swarm-review" --root "../swarm-site"
python -I -B run.py check "../swarm-review"
```

每次处理多仓任务都要重复传入全部 `--root`。目录通过仓库编号核对。静态分析及复用遵循[原有范围规则](usage.md)。输入变化时当前轮停止，在新报告目录重新取证。旧静态产物可按摘要复用，旧模型结论不会载入下一轮。[原生示例](../examples/swarm/dfx-review.md) 和 [数据契约](../CONTRACT.md) 提供对照。

## 独立安装和回退

从 [Releases](https://github.com/otrewyi191/code-insight/releases) 下载完整包或一个专项包。两者都在解压后运行以下命令，目标选择宿主配置的全新技能目录。

```powershell
python -I -B install.py --dest "$HOME\local-skills-2.1"
python -I -B run.py --version
```

完整包保留共享的 `skills/_reverse_core`。独立包把运行时和两份规范放在技能自己的 `scripts/_reverse_core`，所需依赖一并打入。独立设计版和总包主入口同名，避免同时加载。相同内容可重复安装，不同内容会停止。先保留旧目录，再切换助手的技能搜索路径。

只想暂停派发时使用 `--strategy serial`。若需要恢复原版本，将宿主路径切回旧目录，或从 [v2.0.0](https://github.com/otrewyi191/code-insight/releases/tag/v2.0.0) 下载原包，解压到不同目录再安装。新旧报告分开保存。
