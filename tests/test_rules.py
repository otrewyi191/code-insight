"""T05/T06/T09/T11. Offline rule tests; only synthetic strings are analyzed."""
import copy
import difflib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

HOME=Path(__file__).resolve().parents[1]
BASE=Path(os.environ.get("SKILLS_DIR") or HOME/"skills")
for folder in (BASE/"_reverse_core", BASE/"dfx-review"/"scripts"):
    sys.path.insert(0,str(folder))
import dfx
from dfx_rules import load_rules
from dfx_report import markdown

def synthetic(after,before=None):
    old=before or {}
    changes=[]
    for i,path in enumerate(sorted(set(after)|set(old))):
        if after.get(path)==old.get(path): continue
        a=old.get(path,"").splitlines()
        b=after.get(path,"").splitlines()
        added,removed=[],[]
        for op,i1,i2,j1,j2 in difflib.SequenceMatcher(None,a,b).get_opcodes():
            if op!="equal":
                added.extend(range(j1+1,j2+1))
                removed.extend(range(i1+1,i2+1))
        kind="snapshot" if before is None else "delete" if path not in after else "modify" if path in old else "add"
        changes.append(dict(id=f"R-C-{i}",path=path,old_path=path,kind=kind,added=added,removed=removed))
    return dict(repo="R",run_id="qa",before=old,after=after,released={},base=None if before is None else "old",
                target="new",release=None,changes=changes)

def one(data,rule,symbol=None):
    rows=[r for r in data["checks"] if r["rule_id"]=="DFX-"+rule and (symbol is None or r["symbol"]==symbol)]
    if len(rows)!=1: raise AssertionError(f"{rule} @ {symbol} expected one, got {len(rows)}")
    return rows[0]

# Requirement 6.2: every row has concrete source and machine-checkable expected rules.
MATRIX=[
 ("api.py","@app.post('/orders')\ndef create(body):\n    return body\n","SEC-001 SEC-002 SEC-004 AUD-001 UP-003 I18N-001"),
 ("sensitive.py","def profile():\n    return partner.fetchOtherUser()\n","SEC-002 SEC-004 AUD-001 AUD-002 LOG-002"),
 ("V2__orders.sql","ALTER TABLE orders ADD COLUMN status TEXT NOT NULL;\nCREATE UNIQUE INDEX ix ON orders(status);\n","UP-001 UP-003 UP-005 PERF-002"),
 ("application.properties","site.enabled=true\n","UP-002 UP-005"),
 ("client.py","def read():\n    return requests.get(endpoint)\n","SEC-003 REL-001 REL-002 PERF-002 IP-003 LOG-002 OPS-001"),
 ("config.yaml","server:\n  host: 2001:db8::1\n","IP-001 IP-002 IP-003"),
 ("timer.py","@scheduler.job('cron')\ndef run():\n    execute()\n","TIME-003 REL-001 REL-002 LOG-002 OPS-001"),
 ("transfer.py","def unpack(blob):\n    return blob.extractall()\n","SEC-005 PERF-001 I18N-002 SEC-004 AUD-001 REL-002"),
 ("write.py","def persist(row):\n    repository.save(row)\n","REL-001 REL-002 REL-003 PERF-002 LOG-002"),
 ("catch.py","def execute():\n    try:\n        call()\n    except Exception:\n        logger.error('result')\n        return None\n","LOG-001 LOG-002 LOG-003 SEC-004 RET-001"),
 ("menu.vue","<template><button>Synchronize</button></template>","UP-004 UP-002 SEC-002 I18N-001"),
 ("Filter.java","@Aspect\n@Component\npublic class Filter {}\n","EVO-001"),
]
APP="""package demo;
@SpringBootApplication
@EnableAspectJAutoProxy
public class App {}
"""
TAG="""package demo;
@Retention(RetentionPolicy.RUNTIME)
public @interface Audited {}
"""
ASPECT="""package demo;
@Aspect
@Component
class AuditAspect {
    @Around("@annotation(Audited)")
    public Object trace(ProceedingJoinPoint point) throws Throwable {
        Object result = point.proceed();
        audit.record(result);
        return result;
    }
}
"""
JOB="""package demo;
@Component
class Jobs {
    @Audited
    @Scheduled(cron = "0 30 2 * * *", zone = "${site.timezone}")
    public void pull() {
        if (!ready()) return;
        sftp.download(path, target);
        repository.save(result);
        log.debug("completed");
    }
    @Async
    public void later() {
        sftp.download(path, target);
    }
}
"""
CORE={"App.java":APP,"Audited.java":TAG,"AuditAspect.java":ASPECT,"application.properties":"logging.level.root=INFO\n"}
WITH_JOB={**CORE,"Jobs.java":JOB}

class RuleTests(unittest.TestCase):
    def analyze(self,ctx,dims=None,rules_dir=None):
        result=dfx.analyze(ctx,dims,rules_dir)
        self.assertTrue(dfx.validate(result))
        for e in result["evidence"].values():
            files=ctx[{"base":"before","target":"after","release":"released"}[e["side"]]]
            self.assertIn(e["path"],files)
            self.assertLessEqual(1,e["line"])
            self.assertLessEqual(e["line"],len(files[e["path"]].splitlines()))
        return result
    def test_T05_trigger_paths(self):
        for p,code,expected in MATRIX:
            with self.subTest(p=p):
                d=self.analyze(synthetic({p:code},{}))
                actual={r["rule_id"] for r in d["checks"]}
                self.assertLessEqual({"DFX-"+k for k in expected.split()},actual)
        d=self.analyze(synthetic({},{"V1__old.sql":"CREATE TABLE history (id INTEGER);"}))
        self.assertIn("旧路径移除",one(d,"EVO-002")["attribution"])
        self.assertTrue(all(e["version"]=="old" for e in d["evidence"].values()))

    def test_T05_identity_dedup_and_language_boundaries(self):
        args={"web.py":"from rules import persist\n@app.post('/submit')\ndef start():\n    persist()\n    persist()\n",
              "rules.py":"def persist():\n    repository.save(row)\n",
              "Other.java":"class Other {\n public void persist() { sftp.download(file); }\n}"}
        d=self.analyze(synthetic(args,{}))
        check=one(d,"REL-003","start")
        self.assertEqual(len(check["change_ids"]),2)
        self.assertFalse(any(d["evidence"][e]["path"]=="Other.java" for e in check["evidence_ids"]))
        self.assertFalse(any(c["symbol"]=="persist" and c["path"]=="rules.py" for c in d["checks"]))
        self.assertEqual(len(d["checks"]),len({(r["scenario_id"],r["rule_id"]) for r in d["checks"]}))

    def test_T05_exclusions_and_unknown(self):
        before={"a.py":"def run():\n    sftp.download(x)\n"}
        self.assertFalse(self.analyze(synthetic({"a.py":"# comment\n"+before["a.py"],"tests/t.py":"sftp.download(x)\n","editor.json":'{"fontSize":10}'},before))["checks"])
        d=self.analyze(synthetic(WITH_JOB),["audit"])
        self.assertTrue(all(r["attribution"]=="无法归因" and r["dimension"]=="audit" for r in d["checks"]))
        self.assertFalse(d["special"])
        self.assertEqual(d["summary"]["unknown"],sum(r["status"]==dfx.UNKNOWN for r in d["checks"]))
        self.assertFalse(any(r["rule_id"]=="DFX-AUD-001" and r["path"].endswith(".properties") for r in d["checks"]))

    def test_T05_removed_guard_and_narrowed_handler(self):
        old={"a.py":"@app.put('/x')\ndef change():\n    validate(row)\n    try:\n        save(row)\n    except Exception:\n        log.error('event')\n"}
        new={"a.py":old["a.py"].replace("    validate(row)\n","").replace("except Exception","except KeyError")}
        d=self.analyze(synthetic(new,old))
        self.assertTrue(one(d,"SEC-001")["counter_ids"])
        self.assertIn("捕获",one(d,"EVO-002")["observed_control"])
        self.assertTrue(all(d["evidence"][i]["version"]=="old" for i in one(d,"SEC-001")["counter_ids"]))

    def test_T06_cut_and_missing_loader(self):
        d=self.analyze(synthetic(WITH_JOB,CORE),["audit"])
        positive=one(d,"AUD-001","Jobs.pull")
        negative=one(d,"AUD-001","Jobs.later")
        self.assertEqual(positive["status"],dfx.OK)
        self.assertLessEqual({"App.java","Jobs.java","AuditAspect.java","Audited.java"},{d["evidence"][i]["path"] for i in positive["support_ids"]})
        self.assertEqual(negative["status"],dfx.FAIL)
        self.assertIn("异步",negative["observed_control"])
        self.assertTrue(negative["counter_ids"])
        for p,remove in (("App.java","@EnableAspectJAutoProxy"),("AuditAspect.java","@Component"),
                         ("Jobs.java","@Component"),("Audited.java","@Retention(RetentionPolicy.RUNTIME)")):
            with self.subTest(p=p):
                fixture={**WITH_JOB,p:WITH_JOB[p].replace(remove,"")}
                r=one(self.analyze(synthetic(fixture,{}),["audit"]),"AUD-001","Jobs.pull")
                self.assertEqual(r["status"],dfx.UNKNOWN)

    def test_T06_old_new_and_common_reverse(self):
        removed={**WITH_JOB,"Jobs.java":JOB.replace("    @Audited\n","")}
        reg=one(self.analyze(synthetic(removed,WITH_JOB)),"AUD-001","Jobs.pull")
        self.assertEqual(reg["attribution"],"已有机制退化")
        self.assertTrue(reg["baseline_evidence_ids"])
        fixed=one(self.analyze(synthetic(WITH_JOB,removed)),"AUD-001","Jobs.pull")
        self.assertEqual(fixed["attribution"],"已补齐")
        condition={**WITH_JOB,"AuditAspect.java":ASPECT.replace("@Component","@Profile(\"stage\")\n@Component")}
        d=self.analyze(synthetic(condition,WITH_JOB),["audit"])
        self.assertEqual(one(d,"AUD-001","Jobs.pull")["status"],dfx.UNKNOWN)
        self.assertTrue(any("公共策略反查" in s["scope_reasons"] for s in d["scenarios"]))

    def test_T06_levels_and_retention(self):
        d=self.analyze(synthetic(WITH_JOB,CORE),["diagnosis","retention"])
        r=one(d,"LOG-001","Jobs.pull")
        self.assertEqual(r["status"],dfx.FAIL)
        self.assertIn("INFO",r["observed_control"])
        self.assertIn("沿用基线",r["root_version"])
        self.assertTrue(one(d,"LOG-002","Jobs.pull")["diagnostic"]["branch_ids"])
        self.assertIn("提前返回",one(d,"LOG-002","Jobs.pull")["observed_control"])
        self.assertEqual(one(d,"RET-001","Jobs.pull")["status"],dfx.UNKNOWN)
        d=self.analyze(synthetic({**WITH_JOB,"application.properties":"logging.level.root=DEBUG\n"},WITH_JOB),["diagnosis"])
        self.assertEqual(one(d,"LOG-001","Jobs.pull")["attribution"],"已补齐")
        d=self.analyze(synthetic({**WITH_JOB,"application.properties":"logging.level.root=INFO\nlogging.level.demo=DEBUG\n"},CORE),["diagnosis"])
        self.assertEqual(one(d,"LOG-001","Jobs.pull")["status"],dfx.UNKNOWN)

    def test_precise_message_write_and_retention_signals(self):
        from dfx_index import Source, labels
        ordinary = """class Transfer {
  void receive() {
    String message = "consumer.subscribe()";
    response.setStatus(200);
    log.info("FTP started");
  }
}"""
        facts = labels("Transfer.java","java",ordinary.splitlines())
        self.assertTrue("log" in facts and not {"message","write"} & facts)
        data = self.analyze(synthetic({"Transfer.java":ordinary}),["diagnosis","retention"])
        self.assertNotIn("DFX-RET-001",{r["rule_id"] for r in data["checks"]})
        for text in ("@KafkaListener", "consumer.subscribe(topic)", "kafkaTemplate.send(message)"):
            self.assertIn("message",labels("Job.java","java",[text]))
        text = """/* Copyright
  Example */
class Job {
  @Scheduled
  void work() {
    response.setStatus(200);
    entity.setStatus(OK);
    repository.save(entity);
  }
}"""
        method = Source("Job.java",text,"target").by_symbol["Job.work"]
        self.assertEqual(method.actual(),6)
        self.assertEqual(method.fact_line("schedule"),4)
        self.assertEqual(method.fact_line("write"),7)
        self.assertIn("write",labels("Job.java","java",["reply.setStatus(200); repository.save(row);"]))
        self.assertIn("logconfig",labels("logback.xml","config",["<root level='INFO'/>"]))
        self.assertNotIn("logconfig",labels("catalog.xml","config",["<name>Demo</name>"]))

    def test_T09_registry(self):
        src=load_rules()[0]
        item=copy.deepcopy(src["DFX-SEC-004"])
        item.update(id="ORG-PRIV-001",trigger=["file"],exclude=["async"],version="1.5.0")
        patch=dict(id="DFX-SEC-005",action="override",version="2.1.0",severity="中")
        disable={"id":"DFX-RET-001","action":"disable"}
        with tempfile.TemporaryDirectory(prefix="自定义 规则 ") as tmp:
            p=Path(tmp)/"company.json"
            p.write_text(json.dumps([patch,disable,item]),"utf8")
            d=self.analyze(synthetic(WITH_JOB,CORE),None,tmp)
            self.assertEqual(one(d,"SEC-005","Jobs.pull")["risk"],"中")
            self.assertIn("DFX-RET-001",d["disabled_rules"])
            self.assertNotEqual(d["rule_hash"],load_rules()[3])
            self.assertTrue(any(r["rule_id"]==item["id"] and r["status"]==dfx.NO for r in d["checks"]))
            for invalid in [[patch,patch],[item,item],[disable,disable],[{"id":"ORG-INCOMPLETE"}],
                            [{**patch,"severity":"unknown"}],[{**patch,"version":"1.0.0"}],
                            [{**item,"indicator":"["}],[{**item,"trigger":["no-such-fact"]}],
                            [{**patch,"dimension":"audit"}],[{**patch,"extra":""}]]:
                p.write_text(json.dumps(invalid),"utf8")
                with self.assertRaises(ValueError): load_rules(tmp)

    def test_T11_privacy_and_report_protection(self):
        token="TEST_DO_NOT_STORE_73E1"
        ctx=synthetic({"application.properties":"site.password="+token+"\nlogging.level.root=INFO\n",
                       "orders.py":"@app.post('/test')\ndef log_action():\n    logger.debug('"+token+"')\n"}, {})
        with tempfile.TemporaryDirectory() as tmp:
            report=dfx.review(ctx,tmp)
            self.assertEqual(json.loads((Path(tmp)/"dfx.json").read_text("utf8")),report)
            self.assertFalse(any(token in p.read_text("utf8") for p in Path(tmp).iterdir()))
            with self.assertRaises(FileExistsError): dfx.review(ctx,tmp)

    def test_T12_deterministic(self):
        a=self.analyze(synthetic(WITH_JOB,CORE))
        b=self.analyze(synthetic(WITH_JOB,CORE))
        self.assertEqual(a,b)
        self.assertEqual(markdown(a),markdown(b))
        a["checks"][0]["evidence_ids"].append("not-real")
        with self.assertRaises(ValueError): dfx.validate(a)

if __name__=="__main__":
    unittest.main()
