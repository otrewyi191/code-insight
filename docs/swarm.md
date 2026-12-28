# Swarm 使用与验收

## 在 CodeAgent 上第一次验收

进入完整包根目录。把下面这段作为一条指令发给 CodeAgent。示例生成器只在新路径内创建虚构源码和本地提交，不运行示例服务。

> 使用当前目录 skills/code-insight/SKILL.md 和其中的 swarm guide。用 python -I -B examples/site_demo.py 在系统临时目录下创建一个全新样例目录，追加 --as-of 2026-12-27。只评审该样例 HEAD 的 service/SiteJob.java，运行 dfx --commit HEAD --path service/SiteJob.java，报告用样例仓库外的新目录。使用 Swarm，本次示例限制并发 3。先确认原生 Explore 可用额度，再按 next 将调用链、实际业务动作、失败与默认日志三个任务同轮发给独立只读子 Agent。收齐并逐项校验 JSON，按需重试、合并和 check。核实提前返回是否记为成功、异步提交能否代表执行完成，以及默认日志能否定位。只交付一份中文评审，列证据、未知项、批次、实际派发和报告位置。只有观测到执行时间重叠才说并行已验证。无工具则主助手串行并注明原因。禁止执行样例业务或修改任何已有工程。

CodeAgent 的环境评估显示原生 Explore 可同轮派发，5 是已观测峰值。从 2.2.0 起默认每批上限 5，允许 1 至 5。可用额度为 3 时一次最多派发 3 项。无需共享任务列表、后台轮询、平台任务编号、嵌套 Agent 或外部模型接口。2.1.0 已完成三路原生试验。新版的离线验证不代表真实工程耗时或宿主实测并发。

## 常用指令

- 自动选择并行方式，解释过去 180 天最值得复核的热点原因。
- 用 Swarm 并发 3 个 Agent 评审本次提交的 DFx，只列新增风险与反证。
- 串行生成订单模块详细设计和 4+1 视图，不派发子任务。

`swarm` 为默认策略，优先并行处理存在独立证据的任务。`auto` 还会将只有两个轻量候选、每个最多两条证据的复核留给主助手。`serial` 禁止派发。`static` 仅生成机器结果，跳过全部语义任务。没有原生工具或并发为 1 时由主助手串行复核。纯统计、无候选或只有一个任务时不启动多个助手。Python 不调用模型。宿主负责确认可用工具、额度和授权。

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
$replies | ConvertTo-Json -Depth 20 -Compress | python -I -B run.py swarm preflight "../swarm-review" --root "../swarm-site" --batch 1
$replies | ConvertTo-Json -Depth 20 -Compress | python -I -B run.py swarm submit "../swarm-review" --root "../swarm-site" --batch 1 --sent 3
python -I -B run.py swarm next "../swarm-review" --root "../swarm-site"
```

批号取本轮返回值，`--sent` 只计宿主实际发出的任务，串行填 0。若限流加 `--limited`，下批额度减 1，最低为 1。首次 `next` 自动开始计时，翻页和预检不重置。`next_to_submit` 计入等待与中转，多个批次求和不含批间间隔。宿主有实测值时用 `--elapsed-ms` 覆盖。只有能观测实际用量才传 `--tokens`。原始回包的可用示例见[首批记录的 results 字段](../examples/swarm/swarm/batch-000001.json)，其身份和证据仅属于该次运行。

当 `tasks` 为空时再执行下列命令。主助手独立复查关键事实，将结果写在新报告中，例如 `dfx-review.md`。不得覆盖机器产物或已有人工稿。

```powershell
python -I -B run.py swarm merge "../swarm-review" --root "../swarm-site"
python -I -B run.py check "../swarm-review"
```

每次处理多仓任务都要重复传入全部 `--root`。目录通过仓库编号核对。静态分析及复用遵循[原有范围规则](usage.md)。输入变化时当前轮停止，在新报告目录重新取证。旧静态产物可按摘要复用，旧模型结论不会载入下一轮。[原生示例](../examples/swarm/dfx-review.md) 和 [数据契约](../CONTRACT.md) 提供对照。

## 从宿主直接接收回答

在 `swarm next --exchange` 返回的每个任务中，直接复制 `dispatch_prompt` 发给对应子助手。若传入任务对象，则原样附上 `swarm guide` 中的派发规则。子助手只读。宿主能拿到多条原始回答时，一次转交给 `submit`，不用生成 5 份文件，也不用分别提取和转义每个 JSON。

下面的 PowerShell 示例假定宿主已将本批三条原始回答存入字符串数组 `$rawReplies`。不要把未验证的文字插入命令源码。示例的批号和派发数必须替换为实际值。

```powershell
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$rawReplies -join [Environment]::NewLine | python -I -B run.py swarm submit "../swarm-review" --root "../swarm-site" --batch 1 --sent 3 --transcript -
```

使用 Git Bash 时，若已有保存本批回答的文本文件，可直接传文件路径。

```bash
python -I -B run.py swarm preflight "../swarm-review" --root "../swarm-site" --batch 1 --transcript "../host-output.txt"
python -I -B run.py swarm submit "../swarm-review" --root "../swarm-site" --batch 1 --sent 3 --transcript "../host-output.txt"
```

`--transcript` 接受一份或多份 UTF-8 文本，合计最多 8 MiB。每个回答须有独立的完整 JSON 对象，可带围栏和不含花括号的说明文字。解析器按对象读取，保留字符串内的花括号和转义字符。切勿传整份会话、任务包或工具日志。未知、重复或缺失的任务编号、重名键、损坏的 JSON 都会阻止本次写入，便于更正传输。完整对象内的证据、身份和格式仍按任务独立校验。只能转发一次时允许直接 `submit`，它内置相同的校验。脚本不能自行访问宿主内存。宿主只有对话文字且没有转发能力时，仍须由主助手中转精简内容。

### 精简回包

从 `compact_template` 复制五项身份，按实际覆盖填 `status` 和 `unknowns`。例如下方为一条 `items` 数组元素的形状，实际编号必须取自本任务。

```json
["写入发生在校验之后", "只核对了同步入口", ["abcdef123456"], ["fedcba654321"]]
```

第三项为支持，第四项为反证。证据可用本任务的完整清单编号，或直接复制 `evidence.ref`。DFx 通常为 12 位尾码。同一清单编号对应多个位置时按实际版本复制 16 位 ref。精简格式只登记由真实引用得到的已读路径。如需额外记录已读但未引用的路径，请用 `reply_template`。详见[契约](../CONTRACT.md)。

### 单个任务计时

`submit` 可重复接收 `--task-elapsed 任务编号 毫秒`。有确切的开始和结束时刻时，改用 `--task-window 任务编号 起始毫秒 结束毫秒`。同一任务每次只能选一种方式。各任务时间须使用同一时基。没有实测值时省略。以下仅为参数形状，毫秒数为示例。

```bash
python -I -B run.py swarm submit "../swarm-review" --root "../swarm-site" --batch 1 --sent 3 --transcript "../host-output.txt" --task-window "$id1" 10 110 --task-window "$id2" 20 140 --task-window "$id3" 110 210
```

示例的峰值并发为 2，三个任务的工时总计 320 毫秒，至少一个任务在运行的时间合计 200 毫秒。若批次耗时 250 毫秒，则有 50 毫秒未被子助手运行覆盖。不能直接把这 50 毫秒归因于回包中转。只有耗时数据时，工具仍汇总均值、中位数和 p95，峰值并发保持 unknown。

## 大任务和回包排错

主助手可在上述第一批改用以下文件方式。请在工程和报告外选择全新、私有的临时路径。每个 `packet` 指向一个完整任务文件，不必手工翻页。子助手仍然只读，返回一个 JSON 对象。

```powershell
$batchDir = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
python -I -B run.py swarm next "../swarm-review" --root "../swarm-site" --exchange $batchDir
```

宿主将每份原始 JSON 存到对应的 `reply` 路径（`<task_id>.json`）。已有独立回包文件的宿主也可把以下两条命令的 `--exchange $batchDir` 换成多组 `--reply-file 任务编号 文件路径`，不用重新抄写或合并 JSON。一次合计至多 8 MiB。没有自动保存能力时优先使用 `--transcript -`。临时文件包含本机路径，使用后由宿主清理，勿纳入报告或版本管理。

```powershell
python -I -B run.py swarm preflight "../swarm-review" --root "../swarm-site" --batch 1 --exchange $batchDir
python -I -B run.py swarm submit "../swarm-review" --root "../swarm-site" --batch 1 --sent 3 --exchange $batchDir
```

预检通过返回 0，有问题的任务返回 1，无法解析整批输入或命令错误返回 2。前两种结果都有 JSON 输出。预检不写入批次。按 `diagnostics` 检查原始回答，禁止代填身份、篡改证据。不能修复的单项仍随本批一起提交。下一次 `next` 将仅对可恢复的失败项带上 `correction`，并可同时派发其他就绪任务。

| 位置或错误 | 处理方式 |
| --- | --- |
| `json[1,14]` | 检查第 1 行第 14 列。键名和字符串使用英文半角双引号 |
| `reviewed_paths[1]` | 第二个路径超出范围。只列实际回读过的 `allowed_paths`，额外线索写进 `unknowns` |
| `findings[0].evidence[1].line` | 第一条发现的第二个证据行号不匹配。核对同一版本的原始锚点，优先只复制 `ref` 并加 `role` |
| `format` 和身份字段列表 | 回包缺少身份字段。重试时从新任务的 `reply_template` 开始填写 |
| `invalid_reference` | 已填身份与任务冲突，拒绝且不重派，核对是否混用旧轮或外仓结果 |

修正引用、坏格式、遗漏或工具故障合计最多重试一次。重试成功才会解锁依赖，终态失败时看 `uncovered[].blocked_by`。`summary.accepted` 包含有记录的 partial 和 blocked，需同时看实际覆盖范围。只有确认实际执行区间重叠才报告真实并发。

## 独立安装和回退

从 [Releases](https://github.com/otrewyi191/code-insight/releases) 下载完整包或一个专项包。两者都在解压后运行以下命令，目标选择宿主配置的全新技能目录。

```powershell
python -I -B install.py --dest "$HOME\local-skills-2.3"
python -I -B run.py --version
```

完整包保留共享的 `skills/_reverse_core`。独立包把运行时和两份规范放在技能自己的 `scripts/_reverse_core`，所需依赖一并打入。独立设计版和总包主入口同名，避免同时加载。相同内容可重复安装，不同内容会停止。先保留旧目录，再切换助手的技能搜索路径。

只想暂停派发时使用 `--strategy serial`。若需要恢复原版本，将宿主路径切回旧目录，或从 [v2.0.0](https://github.com/otrewyi191/code-insight/releases/tag/v2.0.0) 下载原包，解压到不同目录再安装。新旧报告分开保存。
