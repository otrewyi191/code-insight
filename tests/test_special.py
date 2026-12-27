"""T06, T07, T08. Offline unit probes, no target code is imported or run."""
import importlib.util
import json
import os
from datetime import datetime
from pathlib import Path
import tempfile
import unittest


BASE = Path(os.environ.get("SKILLS_DIR") or Path(__file__).resolve().parents[1] / "skills")


def module(name, file):
    source = importlib.util.spec_from_file_location(name, file)
    result = importlib.util.module_from_spec(source)
    source.loader.exec_module(result)
    return result


checks = module("probe_special", BASE / "dfx-review/scripts/special.py")
logs = module("probe_logs", BASE / "log-retention/scripts/scan_logs.py")
CANARY = "PRIVATE_TEST_835886d0"


def fixture(after, before=None, released=None):
    before = before or {}
    changes = [dict(id=f"C-{i}", path=p, old_path=p, kind="modify" if p in before else "add",
                    added=list(range(1, len(after[p].splitlines())+1)),
                    removed=list(range(1, len(before.get(p, "").splitlines())+1)))
               for i, p in enumerate(sorted(after)) if after[p] != before.get(p)]
    for i, p in enumerate(sorted(set(before)-set(after)), len(changes)):
        changes.append(dict(id=f"C-{i}", path=p, old_path=p, kind="delete", added=[],
                            removed=list(range(1, len(before[p].splitlines())+1))))
    return dict(run_id="T", repo="D", base="dev", target="head", release="pub" if released else None,
                before=before, after=after, released=released or {}, changes=changes)


class Special(unittest.TestCase):
    def check_links(self, report, ctx):
        evidence = {e["id"]: e for e in report["evidence"]}
        self.assertEqual(len(evidence), len(report["evidence"]))
        for item in report["findings"] + report.get("upgrade_matrix", []):
            for ref in item["evidence_ids"]:
                row = evidence[ref]
                files = ctx[dict(base="before", release="released", target="after")[row["side"]]]
                self.assertIn(row["path"], files)
                self.assertTrue(1 <= row["line"] <= len(files[row["path"]].splitlines()))
        self.assertNotIn(CANARY, json.dumps(report, ensure_ascii=False))
        self.assertNotIn(CANARY, checks.markdown(report))

    def test_T06_layers_and_static_limits(self):
        files = {
            "service/logback-prod.xml": """<configuration><appender name="A" class="x.RollingFileAppender">
                <rollingPolicy><fileNamePattern>x.%d{yyyy-MM-dd}.gz</fileNamePattern><maxHistory>7</maxHistory>
                <totalSizeCap>1GB</totalSizeCap></rollingPolicy></appender><root><appender-ref ref="A"/></root></configuration>""",
            "logs/log4j2.xml": """<Configuration><Appenders><RollingFile name="File" filePattern="x.%d{yyyy-MM-dd}.gz">
                <Policies><SizeBasedTriggeringPolicy size="5MB"/></Policies><DefaultRolloverStrategy max="7">
                <Delete><IfLastModified age="30d"/></Delete></DefaultRolloverStrategy></RollingFile></Appenders></Configuration>""",
            "worker/logging.py": """from logging.handlers import RotatingFileHandler as Rot
from logging.handlers import TimedRotatingFileHandler
x = Rot("x", maxBytes=123, backupCount=5)
y = TimedRotatingFileHandler("y", when="midnight", backupCount=4)
""",
            "compose.yaml": "services:\n  api:\n    logging:\n      driver: json-file\n      options:\n        max-size: 100m\n        max-file: 5\n        compress: true",
            "node/journald.conf": "MaxRetentionSec=7day\nSystemMaxUse=1G\n",
            "node/logrotate.d/jobs": "daily\nrotate 4\ncompress\n",
            "service/application.properties": "logging.logback.rollingpolicy.max-file-size=20MB\npassword="+CANARY,
            "node/kubelet.yaml": "containerLogMaxSize: 20Mi\ncontainerLogMaxFiles: 4",
            "logs/transfer.sql": "DELETE FROM audit_events WHERE time < NOW() - INTERVAL '90 days';",
            "loki.yaml": "limits_config:\n  retention_period: 744h\ncompactor:\n  retention_enabled: true",
            "ilm.json": '{"policy":{"phases":{"delete":{"min_age":"30d","actions":{"delete":{}}}}}}',
            "worker/streams.py": "x=logging.StreamHandler(sys.stdout)\nsecret = '"+CANARY+"'",
        }
        with tempfile.TemporaryDirectory(prefix="老化 样例") as tmp:
            out = Path(tmp)
            report = logs.review(fixture(files), out)
            self.assertEqual(report, json.loads((out/"log-retention.json").read_text("utf8")))
            self.assertEqual({p["layer"] for p in report["policies"]}, {"应用", "主机", "容器", "集中平台", "审计数据"})
            raw = {r["kind"]: r for r in report["findings"]}
            self.assertEqual(raw["Logback"]["settings"]["同一文件内引用"], "有")
            self.assertEqual(raw["Logback"]["environment"], "prod")
            self.assertEqual(raw["Log4j2"]["settings"]["iflastmodified.age"], "30d")
            self.assertEqual(raw["索引生命周期"]["settings"]["delete.min_age"], "30d")
            self.assertEqual(raw["审计清理线索"]["settings"]["interval"], "90 days")
            self.assertIn("控制台输出", raw)
            self.assertIn("Spring 日志属性", raw)
            self.assertIn("logrotate", raw)
            self.assertEqual(raw["容器驱动"]["settings"]["driver"], "json-file")
            self.assertEqual(report["summary"]["remote_retention"], "策略线索待核")
            policies = {r["id"]: r for r in report["policies"]}
            self.assertIn("738 字节", policies[raw["Python RotatingFileHandler"]["id"]]["estimate"])
            self.assertEqual("待核", policies[raw["Python TimedRotatingFileHandler"]["id"]]["retention"])
            for path in out.iterdir():
                self.assertNotIn(CANARY, path.read_text("utf8"))
            with self.assertRaises(FileExistsError):
                logs.review(fixture(files), out)
            remote = logs.review(fixture({"logs.yml": "agent: fluentd"}), out/"second")
            self.assertEqual(remote["summary"]["remote_retention"], checks.UNKNOWN)

    def test_T07_upgrade_evidence(self):
        release = {"db/V1.sql": "CREATE TABLE job (id BIGINT NOT NULL);",
                   "application.properties": "policy.old=1\npolicy.enabled=true\npolicy.password="+CANARY}
        after = {"db/V1.sql": release["db/V1.sql"],
                 "db/V2__field.sql": "ALTER TABLE job ADD state VARCHAR(12) NOT NULL;\nCREATE UNIQUE INDEX ix ON job(id, state);",
                 "application.properties": "policy.new=1\npolicy.enabled=false\npolicy.password=***",
                 "api.proto": "message Job { string id = 1; }"}
        ctx = fixture(after, release, release)
        report = checks.analyze(ctx, ["upgrade"])
        self.check_links(report, ctx)
        self.assertEqual((report["development_base"], report["release"]), ("dev", "pub"))
        self.assertTrue(all(row["rule_id"].startswith("DFX-UP-") for row in report["findings"]))
        scenes = {row["scenario"]: row for row in report["upgrade_matrix"]}
        self.assertTrue({"全新安装", "相邻版本升级", "跨版本升级", "大数据量", "历史配置缺失",
                         "新旧版本混合运行", "升级中断", "失败恢复", "版本回退"} <= set(scenes))
        self.assertIn("缺少前端证据", scenes["界面与用户习惯"]["observed_control"])
        self.assertIn("非空约束", checks.markdown(report))
        self.assertTrue(any(e["side"] == "release" and e["config_key"] == "policy.old" for e in report["evidence"]))
        self.assertIn("缺少", scenes["版本回退"]["observed_control"])
        self.assertTrue(all(row["status"] == checks.UNKNOWN for row in scenes.values()))

    def test_T07_upgrade_missing_release_and_rollback(self):
        ctx = fixture({"schema.sql": "CREATE TABLE records(id INT);", "ui/menu.vue": "<button>New</button>"},
                      {"db/rollback.sql": "DROP TABLE records;"})
        report = checks.analyze(ctx, ["upgrade"])
        self.check_links(report, ctx)
        self.assertIsNone(report["release"])
        self.assertIn("缺少相应发布版证据", checks.markdown(report))
        self.assertTrue(any(e["side"] == "base" and e["path"] == "db/rollback.sql" for e in report["evidence"]))
        self.assertTrue({"DFX-UP-004", "DFX-UP-005"} <= {r["rule_id"] for r in report["findings"]})

    def test_T08_ipv6(self):
        eq = ["2001:db8::1", "2001:0db8:0000:0000:0000:0000:0000:0001", "2001:DB8::1"]
        self.assertEqual(len({checks.endpoint_key(x) for x in eq}), 1)
        v4, mapped = "192.0.2.1", "::ffff:192.0.2.1"
        self.assertEqual(checks.address(v4)["family"], 4)
        self.assertTrue(checks.address(mapped)["mapped"])
        self.assertNotEqual(checks.endpoint_key(v4), checks.endpoint_key(mapped))
        self.assertEqual(checks.endpoint_key(v4), checks.endpoint_key(mapped, mapped_equal=True))
        self.assertTrue(checks.address("::1")["loopback"])
        self.assertTrue(checks.address("::")["unspecified"])
        self.assertNotEqual(checks.endpoint_key("fe80::1%eth0"), checks.endpoint_key("fe80::1%eth1"))
        self.assertEqual(checks.address("https://[fe80::1%25eth0]/")["zone"], "eth0")
        for value, form, port in [("[2001:db8::1]:8080", "endpoint", 8080),
                                  ("https://[2001:db8::1]:8443", "url", 8443)]:
            out = checks.address(value)
            self.assertEqual((out["kind"], out["host"], out["port"]), (form, eq[0], port))
        self.assertEqual(checks.address("2001:db8::/64")["prefix"], 64)
        self.assertEqual(checks.address("example.invalid")["kind"], "domain")
        self.assertTrue(checks.connection("ssh-direct", "user@2001:db8::1"))
        self.assertTrue(checks.connection("sftp-path", "user@[2001:db8::1]:/dir"))
        self.assertTrue(checks.connection("scp-path", "[2001:db8::1]:x"))
        self.assertFalse(checks.connection("uri", "ssh://2001:db8::1:22"))
        self.assertTrue(checks.connection("uri", "ssh://[2001:db8::1]:22"))
        self.assertFalse(checks.connection("host-argument", "[2001:db8::1]"))
        self.assertTrue(checks.connection("host-argument", "2001:db8::1"))
        self.assertFalse(checks.connection("endpoint", "[[2001:db8::1]]:22"))
        self.assertFalse(checks.connection("endpoint", "2001:db8::1:22"))

    def test_T08_sites_and_scopes(self):
        files = {"agent.py": 'def go(a):\n    return a.split(":")\n\ndef other():\n    s.connect("::1")',
                 "app.properties": "remote.host=2001:db8::1\nsite.timezone=UTC",
                 "sync.sh": "ssh user@2001:db8::1\nsftp user@[2001:db8::1]:path",
                 "db/V2.sql": "ALTER TABLE t ADD host VARCHAR(12);",
                 "tests/a.py": 's.connect("::")'}
        ctx = fixture(files)
        report = checks.analyze(ctx, ["ipv6"])
        self.check_links(report, ctx)
        self.assertTrue({r["rule_id"] for r in report["findings"]} == {"DFX-IP-001", "DFX-IP-002", "DFX-IP-003"})
        output = checks.markdown(report)
        self.assertIn("ssh-direct", output)
        self.assertIn("sftp-path", output)
        self.assertNotIn("2001:db8", output)
        self.assertNotIn("tests/a.py", output)
        self.assertNotIn("upgrade_matrix", report)
        ctx["changes"] = [dict(kind="snapshot", id="C-1", path="agent.py", added=[1, 2], removed=[])]
        ctx["symbol"] = "go"
        self.assertEqual({e["line"] for e in checks.analyze(ctx, ["ipv6"])["evidence"]}, {2})
        ctx["changes"][0]["kind"] = "format"
        self.assertEqual(checks.analyze(ctx), {"evidence": [], "findings": []})

    def test_T08_language(self):
        en = "key1=Where {0} at {1}\nkey2=Error {0}\nkey3=Only EN\nref=ok"
        zh = "key1={1} 在 {0}\nkey2=错误 {1}\nref=好"
        files = {"resources/messages_en.properties": en, "resources/messages_zh_CN.properties": zh,
                 "git/i18n/en/msg.json": '{"key":{"step":"%s %d"}}',
                 "git/i18n/zh/msg.json": '{"key":{"step":"%s %s"}}',
                 "single/greeting_zh.properties": "k=你好", "files.py": "x = open('x', encoding='utf-8')"}
        ctx = fixture(files)
        report = checks.analyze(ctx, ["globalization"])
        self.check_links(report, ctx)
        self.assertEqual(len([row for row in report["findings"] if row["status"] == "未满足"]), 2)
        self.assertIn("未解析到同名资源键", checks.markdown(report))
        self.assertIn("2 组资源键", checks.markdown(report))
        self.assertIn("缺少唯一中英文配对文件", checks.markdown(report))
        self.assertTrue(any(r["rule_id"] == "DFX-I18N-002" for r in report["findings"]))

    def test_T08_clocks(self):
        zone = "Europe/Berlin"
        self.assertEqual(checks.civil_time(datetime(2025, 1, 1), "NoSuchZone")["state"], "unknown")
        gap = checks.civil_time(datetime(2025, 3, 30, 2, 30), zone)
        if gap["state"] == "unknown":
            self.skipTest("No local zoneinfo database")
        self.assertEqual((gap["state"], gap["occurrences"], gap["day_hours"]), ("gap", 0, 23))
        fold = checks.civil_time(datetime(2025, 10, 26, 2, 30), zone)
        self.assertEqual((fold["state"], fold["occurrences"], fold["day_hours"]), ("fold", 2, 25))
        self.assertEqual(checks.civil_time(datetime(2024, 2, 29), zone)["day_hours"], 24)
        ctx = fixture({"Job.java": '@Scheduled(cron = "0 30 2 * * *", zone = "$' + '{site.timezone}")\npublic void run(){}',
                       "application.properties": "site.timezone=Europe/Berlin\nsite.password="+CANARY})
        report = checks.analyze(ctx, ["globalization"])
        self.check_links(report, ctx)
        sample = report["calendar_samples"][0]
        self.assertEqual(sample["days"]["gap"], 1)
        self.assertEqual(sample["days"]["fold"], 1)
        self.assertEqual(len(sample["evidence_ids"]), 2)
        self.assertNotIn("Europe/Berlin", checks.markdown(report))


if __name__ == "__main__":
    unittest.main()
