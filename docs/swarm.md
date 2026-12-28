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

以完整包为例。安装后把 `run.py` 换成技能目录的 `scripts/run.py`。Windows 使用 `python`，Linux 也可以用 `python3`。主助手根据宿主可用的回调、导出或文本转发能力选择交接方式。下面的命令供宿主集成与排查使用。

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

## 选择回包交接方式

执行 `swarm next --exchange` 时请给出工程和报告之外、尚不存在的私有目录。每批换新目录。命令的 `tasks[].dispatch_prompt` 与对应 `<task_id>.task.json` 里的 `dispatch_prompt` 完全相同。将本次指令原样交给相应子助手，重试不要沿用第一轮指令。

| 宿主具备的能力 | 推荐路径 |
| --- | --- |
| 只读 Explore，有原始回答回调 | 每次返回时让宿主调用 `swarm capture`，批末以 `--exchange` 预检和提交 |
| 能限制 worker 只新建一个指定文件 | 明确使用 `next --exchange 目录 --worker-output`，按 `reply_path` 交接 |
| 无回调，可导出最终回答数组或 JSONL | `--host-results` 直接导入本批回答和可用的实测时间 |
| 能提供整批文本或文件 | 用 `--transcript` 直接读取一行一个 JSON 的回答 |
| 只有对话文本，无法导出或转发 | 主助手仍需中转一次。保持 `compact_template`，不逐项重写为完整证据 |

### 只读 Explore 配合宿主回调

以下是宿主集成示例。只有宿主能将子助手返回值作为字符串交给回调时才可自动执行。Skill 不读取宿主会话、剪贴板或内部缓存。宿主应在派发时保存本次任务编号和开始时间。完成、失败或超时时，从同一时钟读取结束时间。用 Python 参数列表和标准输入转发，不把回答拼接进命令。

```python
import subprocess
import sys

def capture_response(launcher, report, root, exchange, batch, task_id, raw_text, start_ms, end_ms):
    args = [sys.executable, "-I", "-B", str(launcher), "swarm", "capture", str(report),
            "--root", str(root), "--batch", str(batch), "--exchange", str(exchange),
            "--task", task_id]
    if start_ms is not None and end_ms is not None:
        args.extend(["--task-window", task_id, str(start_ms), str(end_ms)])
    return subprocess.run(args, input=(raw_text or "").encode("utf-8"), check=True,
                          capture_output=True)
```

一份回答调用一次。无正文时必须提供任务编号和实测时间。只有时长时改用 `--task-elapsed 任务编号 毫秒`。回调只暂存，`validated=false` 表示仍需校验。不要向同一文件重复写入。所有回调结束后再执行同批 `preflight` 和 `submit --exchange`，不重复传入已登记的计时。确认 `--sent` 包含已派发但回包损坏或缺失的尝试。

### 只读 Explore 没有完成回调

如果宿主已经提供本批最终回答文件或数据流，主助手可以直接交给 `--host-results`，不必重写正文。参数可重复，每批合计最多 8 MiB，文件位于工程和报告之外。传 `-` 表示标准输入。只使用宿主明确提供的最终结果，禁止传入整份会话、内部缓存或工具调用日志。

```bash
python -I -B run.py swarm preflight "../swarm-review" --root "../swarm-site" --batch 1 --sent 3 --host-results "../answers.jsonl"
python -I -B run.py swarm submit "../swarm-review" --root "../swarm-site" --batch 1 --sent 3 --host-results "../answers.jsonl"
```

可以直接使用 JSON 数组，元素为原始回答字符串或已解析的回包对象。也可以使用一行一个结果的 JSONL，或传入单个结果文件。宿主封装的最终记录支持 `result` 或 `content`，二选一，正文可以是原文、对象或单个 text 块。保留原始回答中的五项身份。下面仅展示宿主封装的形状，实际使用时原文由宿主导出。第二条演示回答截断，第三条演示超时。

```jsonl
{"task_id":"本批编号一","attempt":1,"start_ms":10,"end_ms":110,"result":"宿主返回的完整 JSON 文本"}
{"task_id":"本批编号二","attempt":1,"start_ms":20,"end_ms":140,"result":"{\"task_id\":\"本批编号二\",\"items\":["}
{"task_id":"本批编号三","attempt":1,"duration_ms":100,"result":null}
```

外层记录必须合法。时间可来自宿主的 `start_ms` 与 `end_ms`、`duration_ms` 或 `elapsed_ms`，也可从命令行补充，禁止重复。当回答残缺到无法辨认任务或为空时，宿主须提供 `task_id`。若同时有内外编号，必须一致。`parse_errors.source` 是本批导出记录的顺序号，行列在该条回答原文内计数。只提供界面文本且无法转发的宿主仍需主助手中转，沿用 `--transcript` 即可，不要手工重写为上述封装。

### 可选的单文件写入

`--worker-output` 仅用于宿主能将写权限隔离到本任务 `reply_path` 的情况。参数只生成授权范围说明，不能改变宿主权限。业务仓、报告、其他回答和任务文件保持只读，目标文件须一次新建，不允许覆盖或修改已有文件。只读 Explore 请用前面的回调或文本方式。临时文件含本机路径和未经核实的回答，由宿主在本批完成后清理。

### 逐行交接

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

`--transcript` 接受一份或多份 UTF-8 文本，合计最多 8 MiB。建议一行一个 JSON，左花括号放行首，先写 task_id。允许完整的多行对象、代码围栏和不含花括号的说明文字。发生语法错误后从下一条行首对象恢复解析。`parse_errors` 列出来源序号、行和列。能从已解析的前缀识别任务时该项记 format，无法归属则将未收到回答的任务记 missing。其他合法任务可直接入库。完整对象的任务编号缺失、重复、非本批或出现重名键仍会阻止写入。仅提交回答正文，禁止传整份会话或工具日志。

### 精简回包

用 `compact_template` 的五项身份和本次实际证据编号替换下列示例。每个 items 条目固定四项。命题以从 0 开始的条目序号关联，没有争议时保留空 topics 或省略该字段。

```json
{
  "task_id": "本次任务编号",
  "repo": "本次仓库编号",
  "run_id": "本次运行编号",
  "scope_id": "本次范围编号",
  "attempt": 1,
  "status": "partial",
  "items": [
    ["入口只提交后台任务", "尚未核实执行终态", ["abcdef123456"], []],
    ["提前返回时没有写入", "只核对同步入口", ["fedcba654321"], ["aabbccddeeff"]]
  ],
  "topics": {"0": {"topic": "任务是否完成", "stance": "unknown"}},
  "unknowns": ["缺少后台任务执行记录"]
}
```

第 3、4 项都是编号数组，即使仅一个编号也必须加方括号。无反证必须保留 `[]`。禁止把两条判断放在同一条目。证据可用本任务清单完整编号或直接复制 `evidence.ref`。历史多位置时复制所选位置的 16 位 ref。精简格式只登记实际引用的路径。需额外声明已读路径时用 `reply_template`。详见[契约](../CONTRACT.md)。

### 自动修正与汇总任务

当 `items` 恰好是重复的“字符串、字符串、数组、数组”时，工具按每四项一组还原。单行回答中，若每条判断都有独立的方括号而外层数组括号缺失，也可以识别。`repairs` 显示自动修正并通过校验的任务，`summary.repaired` 是成功修正的回包数。无需为这些任务重派。混合嵌套、缺项或证据越界仍列入错误。任务编号、证据和命题都不会由工具猜填。

`advise` 等待上游完成必要重试。只要有可用的上游结果，主助手就按 `next` 继续派发汇总任务。上游覆盖不足时只允许报告 partial 或 blocked，`incomplete_dependencies` 和 `uncovered` 列出受影响的任务与原因。若全部上游都不可用，连续两次因格式失败的前置任务可能获得第三次完整回包机会。该次仅按 `reply_template` 和本次专用的 `dispatch_prompt` 作答，切勿沿用精简格式。

### 单个任务计时

派发时以任务号记录时间，回答到达、损坏或超时时先登记结束时刻，再解析正文。`preflight` 和 `submit` 都可重复接收 `--task-elapsed 任务编号 毫秒`。有确切的开始和结束时刻时，改用 `--task-window 任务编号 起始毫秒 结束毫秒`。同一任务每次只能选一种方式。各任务时间须使用同一时基。没有实测值时省略。以下仅为参数形状，毫秒数为示例。

```bash
python -I -B run.py swarm submit "../swarm-review" --root "../swarm-site" --batch 1 --sent 3 --transcript "../host-output.txt" --task-window "$id1" 10 110 --task-window "$id2" 20 140 --task-window "$id3" 110 210
```

预检不保存计时，提交时须重复传入相同的实测参数。若 `untimed_rejections` 非空，检查哪些任务实际派发过，补上已有的观测记录。未派发或没有观测值时不要填零。合并后 `summary.rejected_duration_ms` 单列被拒或缺包尝试的实测总耗时、样本数和缺测数。重试单独计时。

示例的峰值并发为 2，三个任务的工时总计 320 毫秒，至少一个任务在运行的时间合计 200 毫秒。若批次耗时 250 毫秒，则有 50 毫秒未被子助手运行覆盖。不能直接把这 50 毫秒归因于回包中转。有部分时间窗时也能计算实测并发下限。看 `window_count` 和 `measured_concurrency_scope` 确认覆盖范围。窗口不全时 `outside_worker_ms` 保留 unknown。只有耗时数据时工具仍汇总均值、中位数和 p95。总时长已知但任务计时不全时，`worker_to_wall_ratio_scope` 为 lower_bound，不能将工时比视作实际提速倍数。

## 大任务和回包排错

主助手可在上述第一批改用以下文件方式。请在工程和报告外选择全新、私有的临时路径。每个 `packet` 指向完整任务文件，不必手工翻页。下例默认子助手只读。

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
| `items[1][3]` | 第二项反证必须为数组，单个编号也要加方括号。查看 `hints`，重试时将包含同样的说明 |
| `findings[0].evidence[1].line` | 第一条发现的第二个证据行号不匹配。核对同一版本的原始锚点，优先只复制 `ref` 并加 `role` |
| `format` 和身份字段列表 | 回包缺少身份字段。重试时从新任务的 `reply_template` 开始填写 |
| `invalid_reference` | 已填身份与任务冲突，拒绝且不重派，核对是否混用旧轮或外仓结果 |

修正引用、坏格式、遗漏或工具故障通常共用一次重试。仅上述汇总所需的前置任务可能触发第三次完整回包。若汇总仍无可用输入，查看 `uncovered[].blocked_by`。`summary.accepted` 包含有记录的 partial 和 blocked，需同时看实际覆盖范围。只有确认实际执行区间重叠才报告真实并发。

## 独立安装和回退

从 [Releases](https://github.com/otrewyi191/code-insight/releases) 下载完整包或一个专项包。两者都在解压后运行以下命令，目标选择宿主配置的全新技能目录。

```powershell
python -I -B install.py --dest "$HOME\local-skills-2.5"
python -I -B run.py --version
```

完整包保留共享的 `skills/_reverse_core`。独立包把运行时和两份规范放在技能自己的 `scripts/_reverse_core`，所需依赖一并打入。独立设计版和总包主入口同名，避免同时加载。相同内容可重复安装，不同内容会停止。先保留旧目录，再切换助手的技能搜索路径。

只想暂停派发时使用 `--strategy serial`。若需要恢复原版本，将宿主路径切回旧目录，或从 [v2.0.0](https://github.com/otrewyi191/code-insight/releases/tag/v2.0.0) 下载原包，解压到不同目录再安装。新旧报告分开保存。
