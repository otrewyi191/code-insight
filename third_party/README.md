# 来源、许可与整合记录

材料获取于 2026-12-27。核心流程和脚本在 skills 目录中独立运行。下列快照供追溯及二次开发，不会被安装器复制、不会被扫描器执行。上游文本中提到的命令、路径和依赖仅描述原始项目，不是运行本包的步骤。

| 来源 | 许可标记 | 本包如何使用 |
|---|---|---|
| [describe-design](https://github.com/posit-dev/skills/blob/main/posit-dev/describe-design/SKILL.md) | MIT | 以入口、组件、配置与存储组织文档，附稳定符号引用。取消固定的大纲确认。 |
| [project-handover-skill](https://github.com/ShouZhuo0413/project-handover-skill/blob/main/SKILL.md) | MIT | 整合 Spring API、Mapper、异常场景、事务、可靠性核对，去除 Confluence 等外部依赖。 |
| [code-doc-pipeline](https://github.com/nikolajflojgaard/code-doc-pipeline/blob/main/SKILL.md) | MIT | 重新实现 Python AST、分层清单、图表初稿和检查流程，移除外部 Python 包依赖。 |
| [arc4plus1](https://tokeny-ai.com/skills/arc4plus1?lng=en) | MIT | 使用 4+1 逻辑、开发、过程、物理、场景视图。重写缺失证据和合并规则。 |
| [production-architecture-guardian](https://github.com/dankofly/production-architecture-guardian/blob/master/SKILL.md) | Apache-2.0 | 提取 DFx、可验证性和数值来源的检查思路，不运行上游审查与改造脚本。 |
| [schematic](https://github.com/blader/schematic/blob/main/SKILL.md) | MIT | 自动选取本地比较基线，额外考虑未提交文件和未跟踪文件，不查询外网 PR。 |
| [reverse-engineer](https://github.com/vumc/aiup-spec-driven-skills/blob/main/aiup-core/skills/reverse-engineer/SKILL.md) | 未核实再分发许可 | 参考用例、替代流程与实体模型的公开功能说明。自行编写追踪规则和数据分析器。 |
| [181-java-observability-logging](https://github.com/jabrena/plinth/blob/main/skills/181-java-observability-logging/SKILL.md) | Apache-2.0 | 仅提取 Java 日志核对方向，移除编译与配置修改。 |
| [python-logging](https://github.com/octrow/octrow-skills/blob/main/plugins/python-logging/skills/python-logging/SKILL.md) | MIT | 独立实现 AST 轮转识别与容量核查，不替换原有日志实现。 |
| [observability](https://github.com/anmolnagpal/devops-skills/blob/main/skills/observability/SKILL.md) | MIT | 把集中留存、平台监控和采集责任与应用内轮转分开。 |

## 快照范围

共取得 10 份技能主指令，另取部分技术参考资料。9 份附带 MIT 或 Apache-2.0 标识的主指令以原字节保存，另加 .txt 后缀以避免安装器识别为可用 Skill。未附第三方服务器、可执行脚本、构建产物或完整仓库。

arc4plus1 取自 Tokeny 分发包，其中 package.json 与主指令声明 MIT，作者字段为 OpenClaw Community。包内未附独立许可文本，此处补入标准 MIT 许可文本和原包署名。AIUP reverse-engineer 的公开指令和仓库中未找到明确的再分发许可，清单保留其地址和校验值，未附原文。

[sources.json](sources.json) 记录下载地址和 SHA-256。分支内容可能更新，校验值以获取时的字节为准。

## 2.0.0 继承的材料版本

本版沿用 1.0.0 的材料快照并独立重写调度、规则、统计和报告，未装入上游执行代码。历史清单未记录 Git commit 的来源，按获取分支、日期、主文件 SHA-256 标识确切内容。不能据分支名推断上游最新版本。未确认许可的项目仍然不附原文。

| 来源 | 版本或当时分支 | 主材料 SHA-256 |
|---|---|---|
| describe-design | main | e7043498bf6b279d08ba9afff8b586e4291e08f902dcb9f934c6bf1481209bb1 |
| project-handover-skill | main | 1dc21648eb06c0e59965a0c4d7bb91e3fffa20e5477d3cad65245ee9831ecc56 |
| code-doc-pipeline | main | ba0b3d7ee2feee864fe2cd6c7b13d80a3335d6c89a11465e241cb22a86f1ff5e |
| arc4plus1 | 1.1.0 | e8656814b91ec9217f6524b880d4faf16954a5edeabc0c0647a53a64a274bdb4 |
| production-architecture-guardian | master | 29415cd4855c1ead27907cd475fd008d6acdd8548cbd26ca9bc9a6ff7972f739 |
| schematic | main | 7ee4fa2db4154ee01bece5dfe619cbe32b255e9ee762d2bbdd6a9e6d84d490d6 |
| reverse-engineer | main | c0e36c9b35afd630562058ea575ef8ebc0a216566a781a8e445f1db851cb729f |
| 181-java-observability-logging | main | 4281691b9f6b04f3bc724208f7ce5213970204c6ce9aed6adf8a37d4bdcd587d |
| python-logging | main | a4899f9325829d3d11d4aa37c2cb9cbd5a80f673e889d1bed3cad5122fc1e666 |
| observability | main | bd3ac7dbed39fb9a14b0d2c42d9a4f805023a99017e5e97739a5875fb148c3a4 |
