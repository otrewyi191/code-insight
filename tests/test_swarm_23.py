"""Offline 2.3 protocol and CLI regressions on generated inputs only."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_swarm as base
from swarm_io import transcript
from swarm_metrics import parse_timings
from swarm_protocol import IDENTITY, Review, display_ref, ref_key, reference_index, reference_names, validate_result
from swarm_plan import read

EID = "R-0123456789-E-abcdef123456"
ANCHOR = dict(base.REF, module="dfx", id=EID)
TAIL = EID[-12:]


def compact(task, ref):
    return dict({k:task[k] for k in IDENTITY}, status="ok", unknowns=[],
                items=[["静态判断", "仅当前入口", [ref], []]], topics={"0":dict(topic="是否有终态", stance="yes")})


class Protocol23(unittest.TestCase):
    def test_ids_tail_and_legacy_digest_normalize_to_same_anchor(self):
        task = dict(base.state(1).ready()[0], evidence_ids=[EID])
        catalog = {EID:[ANCHOR]}
        index = reference_index(task, catalog)
        self.assertEqual(display_ref(ANCHOR, reference_names(index,catalog)), TAIL)
        for ref in (TAIL, EID, ref_key(ANCHOR)):
            checked = validate_result(task,compact(task,ref),catalog)
            self.assertEqual(checked["reviewed_paths"],["demo.py"])
            self.assertEqual(checked["findings"][0]["evidence"], [dict(ANCHOR,role="support")])
            self.assertEqual(checked["findings"][0]["stance"],"yes")
        obj = base.answer(task, ANCHOR)
        obj["findings"][0]["evidence"] = [dict(id=EID,role="counter")]
        self.assertEqual(validate_result(task,obj,catalog)["findings"][0]["evidence"][0]["role"],"counter")
        # Two inventory identifiers share a tail, even though only one belongs to this task.
        other = EID.replace("-E-","-EX-")
        catalog[other] = [dict(ANCHOR,id=other)]
        for invalid in (TAIL, other, "123456", 123456, "R-9876543210-E-"+TAIL):
            with self.assertRaises(ValueError):
                validate_result(task,compact(task,invalid),catalog)
        self.assertEqual(display_ref(ANCHOR, reference_names(index,catalog)),EID)

    def test_ambiguous_anchor_and_compact_restrictions(self):
        task = dict(base.state(1).ready()[0],evidence_ids=[EID])
        prior = dict(ANCHOR,side="base",version="older",line=9,path="previous.py")
        catalog = {EID:[ANCHOR,prior]}
        for invalid in (TAIL,EID):
            with self.assertRaises(ValueError):
                validate_result(task,compact(task,invalid),catalog)
        obj = compact(task,ref_key(ANCHOR))
        obj["items"][0][3] = [ref_key(prior)]
        checked = validate_result(task,obj,catalog)
        self.assertEqual(checked["reviewed_paths"],["demo.py","previous.py"])
        self.assertIn(dict(prior,role="counter"),checked["findings"][0]["evidence"])
        for change in (dict(repo="other"),dict(reviewed_paths=[]),dict(items=[["a","b",[]]]),
                       dict(unknowns=["token=DO_NOT_PRINT"]),dict(items=[["a","b","ref"]]),
                       dict(items=[],coverage=["bogus"]),dict(items=[],findings=[])):
            with self.assertRaises(ValueError):
                validate_result(task,dict(obj,**change),catalog)

    def test_transcript_whole_objects_only(self):
        obj = compact(base.state(1).ready()[0],"E1")
        obj["items"][0][0] = '判断中有 {括号} 和 "转义"'
        raw = json.dumps(obj,ensure_ascii=False)
        out = {}
        transcript("host note\n~~~json\n"+raw+"\n~~~",{"0"},out)
        self.assertEqual(out,{"0":obj})
        for text in ("none", raw + raw, '{"other":'+raw+'}', '{"task_id":"0","task_id":"0"}',
                     '{"task_id":"foreign"}', '{"broken": ' + raw, raw+" {broken"):
            with self.assertRaises(ValueError):
                transcript(text,{"0"},{})

    def test_overlap_and_duration_coverage(self):
        def summarize(timings):
            r = base.state()
            replies = {t["task_id"]:base.answer(t) for t in r.ready()}
            r.receive(replies,batch=1,sent=3,limited=False,elapsed_ms=250,tokens="unknown",task_timings=timings)
            return r.merge()["summary"]
        windows = parse_timings([], [("0","10","110"),("1","20","140"),("2","110","210")])
        s = summarize(windows)
        self.assertEqual(s["measured_concurrency"],2)
        self.assertEqual(s["batches"][0]["worker_active_ms"],200)
        self.assertEqual(s["batches"][0]["outside_worker_ms"],50)
        self.assertEqual(s["worker_to_wall_ratio"],1.28)
        self.assertEqual(s["task_duration_ms"]["median"],100)
        self.assertEqual(s["task_duration_ms"]["p95"],120)
        s = summarize(parse_timings([("0","20"),("2","30")],[]))
        self.assertEqual(s["task_duration_ms"]["missing"],1)
        self.assertEqual(s["worker_to_wall_ratio"],0.2)
        self.assertEqual(s["worker_to_wall_ratio_scope"],"lower_bound")
        self.assertEqual(s["measured_concurrency"],"unknown")
        s = summarize({k:dict(elapsed_ms=80) for k in windows})
        self.assertEqual(s["worker_to_wall_ratio"],0.96)
        self.assertEqual(s["measured_concurrency"],"unknown")
        self.assertEqual(s["batches"][0]["outside_worker_ms"],"unknown")

    def test_no_fabricated_or_duplicate_measurements(self):
        for data in ({"x":{"elapsed_ms":3}}, {"1":{"elapsed_ms":True}}, {"0":{"elapsed_ms":-2}},
                     {"1":dict(elapsed_ms=10,start_ms=10,end_ms=32)}):
            r = base.state()
            with self.assertRaises(ValueError):
                r.receive({}, batch=1,sent=3,limited=False,elapsed_ms=40,tokens=0,task_timings=data)
        with self.assertRaises(ValueError):
            parse_timings([("1","0")],[("1","100","101")])
        with self.assertRaises(ValueError):
            parse_timings([("1","-9")],[])

    def test_timed_retries_are_separate_attempts(self):
        r = base.state(2)
        a,b = r.ready()
        r.receive({"0":base.answer(a),"1":"{"},batch=1,sent=2,limited=False,elapsed_ms=100,tokens=0,
                  task_timings={"0":dict(elapsed_ms=60),"1":dict(elapsed_ms=52)})
        r.receive({"1":base.answer(r.ready()[0])},batch=2,sent=1,limited=False,elapsed_ms=70,tokens=0,
                  task_timings={"1":dict(elapsed_ms=48)})
        s = r.merge()["summary"]
        self.assertEqual(s["task_duration_ms"]["count"],3)
        self.assertEqual([b["task_timings"]["1"]["elapsed_ms"] for b in s["batches"]],[52,48])
        self.assertEqual(s["accepted"],2)
        self.assertEqual(s["measured_concurrency"],"unknown")


class Host23(unittest.TestCase):
    setUp = base.HostCLI.setUp
    cli = base.HostCLI.cli
    scan = base.HostCLI.scan

    def test_raw_batch_compact_and_clock_replay(self):
        d = self.scan("dispatch","dfx","--commit","HEAD","--host-slots",5,"--path","service/SiteJob.java")
        self.assertEqual(read(d/"swarm/plan.json")["schema"],"1.3")
        batch = self.cli("swarm","next",d,*self.roots,"--exchange",self.work/"交换")
        guide = subprocess.check_output([sys.executable,"-I","-B",base.KIT/"run.py","swarm","guide"]).decode("utf8")
        self.assertEqual(len(batch["tasks"]),3)
        answers = []
        timing = []
        for i, rec in enumerate(batch["tasks"]):
            t = read(Path(rec["packet"]))
            self.assertIn(t["reply_rules"],guide)
            self.assertIn(t["reply_rules"],rec["dispatch_prompt"])
            row = t["evidence"][0]
            self.assertEqual(row["ref"],row["id"][-12:])
            obj = t["compact_template"]
            if i == 0:
                obj.update(coverage=[row["id"]])
            else:
                obj.update(items=[["证据 {完整}","仅静态",[row["ref"]],[]]])
            answers.append(json.dumps(obj,ensure_ascii=False))
            timing += ["--task-window",t["task_id"],str(i*10),str(100+i*10)]
        transcript_file = self.work/"原始文本.txt"
        raw = "\n".join("agent response\n~~~json\n"+a+"\n~~~" for a in reversed(answers))
        transcript_file.write_text(raw,encoding="utf-8-sig")
        args = [d,*self.roots,"--batch",1]
        self.cli("swarm","submit",*args,"--sent",3,"--transcript",transcript_file,
                 "--task-elapsed","wrong",100,fail=True)
        self.assertFalse((d/"swarm/batch-000001.json").exists())
        cmd = [sys.executable,"-I","-B",base.KIT/"run.py","swarm","preflight",*map(str,args),"--transcript","-"]
        proc = subprocess.run(cmd,input=raw.encode(),capture_output=True,timeout=30)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["valid"])
        self.cli("swarm","submit",*args,"--sent",3,"--transcript",transcript_file,"--elapsed-ms",150,*timing)
        s = self.cli("swarm","merge",d,*self.roots)["summary"]
        self.assertEqual((s["accepted"],s["measured_concurrency"],s["worker_to_wall_ratio"]),(3,3,2))
        self.assertNotIn("agent response",(d/"swarm/batch-000001.json").read_text("utf8"))
        self.cli("check",d)
        record = read(d/"swarm/batch-000001.json")
        record["task_timings"][t["task_id"]]["elapsed_ms"] = 101
        (d/"swarm/batch-000001.json").write_text(json.dumps(record),encoding="utf8")
        self.cli("check",d,fail=True)

    def test_model_declaration_and_mixed_dependency_locations(self):
        model = "/* Copyright\n class Order {}\n*/\npackage demo;\n@RecordInfo(\n name=\"Order\")\npublic class Order {}\n"
        self.project = self.work/"models"
        self.project.mkdir()
        self.roots = ["--root",self.project]
        (self.project/"Order.java").write_text(model,encoding="utf8")
        for i in range(12):
            (self.project/f"Client{i}.java").write_text(f"package demo;\nclass Client{i} {{ Order value; }}",encoding="utf8")
        svc = self.project/"service"
        svc.mkdir()
        (svc/"OrderService.java").write_text("/* JDBC */\npackage svc;\nimport javax.sql.DataSource;\nclass OrderService {}",encoding="utf8")
        (svc/"billing.py").write_text('# header\n\nimport requests\n', encoding="utf8")
        d = self.scan("locations","quality","--scope","all")
        issues = read(d/"code-health.json")["issues"]
        self.assertEqual([x["line"] for x in issues if x["kind"]=="coupling" and x["path"]=="Order.java"],[7])
        self.assertEqual([x["line"] for x in issues if x["kind"]=="mixed"],[3,3])
        sys.path.insert(0,str(base.KIT/"skills/dfx-review/scripts"))
        from dfx_index import Source
        self.assertEqual(Source("Order.java",model,"target").by_symbol["<file>"].actual(),7)

    @unittest.skipUnless(sys.version_info >= (3,12),"SyntaxWarning starts with Python 3.12")
    def test_ast_escape_warning_aggregated_without_source(self):
        target = self.work/"python"
        target.mkdir()
        (target/"escape.py").write_text('pattern = "\\d+"\n',encoding="utf8")
        d = self.work/"warnings"
        cmd = [sys.executable,"-I","-B",base.KIT/"run.py","full","--root",target,"--scope","all","--out",d]
        proc = subprocess.run(cmd,capture_output=True,timeout=40)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertNotIn(b"SyntaxWarning",proc.stderr)
        self.assertEqual(sum("无效转义" in note for note in read(d/"run.json")["notes"]),1)
