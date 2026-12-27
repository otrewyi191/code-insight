# 站点同步的三路复核

**成功记录不能证明已导入。** 若统计报表把切面中的成功直接计作完成，就会把站点停用造成的跳过也计入成功。先确认业务要统计的终态，再决定是否调整审计字段。

本次只评审虚构工程 `site-sync` 的 `service/SiteJob.java` 相对第一父提交的变更。主助手按 [静态判定](dfx.json) 的两个方法场景和 48 个适用组合分组。没有运行 Spring、SFTP 或数据库。

| 同一批的任务 | 结论与原始位置 | 待补材料 |
| --- | --- | --- |
| 001，入口与绑定 | `SiteJob.java` 第 9、26 行和 `AuditAspect.java` 第 8 行显示，定时方法标有审计注解，异步方法没有匹配该切点。异步提交成功无法证明下载完成。 | 异步调用方、代理路径、执行主体和终态事件 |
| 002，实际动作 | `SiteJob.java` 第 12 行可在第 18 行保存之前正常返回。`AuditAspect.java` 第 12 行对正常返回记录成功。即使调用了保存，也仍需核实提交时点。 | 调度代理是否生效、事务提交与审计落地顺序 |
| 003，失败定位 | `application.properties` 第 1 行沿用 INFO。`SiteJob.java` 第 19、21、29 行的方法内日志为 DEBUG。同步异常被包装后抛出，切面可能另有失败记录。异步下载失败会跳过完成日志。 | 生产日志覆盖配置、全局异常处理、集中检索与留存策略 |

**建议验收**　用同一个任务编号分别核实跳过、提交完成、失败三种终态，再检查异步入口能否追到最终结果。复用已有审计机制。若还缺少定位信息，再补充脱敏的阶段、原因分类和处理量。

## 可复查的运行记录

[取证清单](run.json) · [计划](swarm/plan.json) · [同批回包](swarm/batch-000001.json) · [合并与覆盖](swarm/merged.json) · [机器评审](dfx.md)

Codex 主助手用完整包的 `skills/code-insight/scripts/run.py` 取证一次，同轮向三个独立上下文交付各自的任务包。调度器两次同时显示三个 worker 处于 running 状态，观察到执行区间重叠。三份回包均在第一次尝试通过本地校验，覆盖状态为完成 1 项、部分 2 项、阻塞 0 项。没有可核实的精确耗时、Token 或并发峰值数据。这次记录只证明 Codex 在该场景下的表现。

用 `python -I -B run.py check examples/swarm` 校验随包记录。下列命令在新目录重建同一场景。运行编号和仓库编号随新路径变化，不能直接提交旧回包。

```bash
python -I -B examples/site_demo.py "../swarm-site" --as-of 2026-12-27
python -I -B skills/code-insight/scripts/run.py dfx --root "../swarm-site" --commit HEAD --path service/SiteJob.java --host-slots 3 --out "../swarm-review"
python -I -B skills/code-insight/scripts/run.py swarm next "../swarm-review" --root "../swarm-site"
```

另外以 `--commit format-only`、`--commit audit-removed`、`--commit audit-restored` 各自重跑 DFx，去掉路径过滤并换用新报告目录。分别得到 0 个检查、`DFX-AUD-001` 已有机制退化、同一规则已补齐。删除与恢复两次均保留基线证据。
