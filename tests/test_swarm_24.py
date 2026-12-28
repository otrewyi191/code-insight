"""Regressions for isolated replies, retries and partial timing observations."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_swarm as base
from swarm_plan import read
from swarm_protocol import IDENTITY, validate_result


def answer(t):
    return dict({k:t[k] for k in IDENTITY},status="ok",unknowns=[],topics={},
                items=[["入口只提交任务","执行终态待核",["E1"],[]]])


class Format24(unittest.TestCase):
    def test_four_fields_and_separate_topics(self):
        r = base.state(2)
        a,b = r.ready()
        x,y = answer(a),answer(b)
        x["topics"]["0"] = dict(topic="是否完成",stance="no")
        y["topics"]["0"] = dict(topic="是否完成",stance="yes")
        base.submit(r,{"0":x,"1":y})
        self.assertEqual(r.results["0"]["findings"][0]["stance"],"no")
        self.assertEqual(r.ready()[0]["module"],"counter")

    def test_item_diagnostics_use_original_offsets(self):
        r = base.state(1)
        t, = r.ready()
        good = answer(t)["items"][0]
        for item, field in (
            (good[:3],"items[1]"), (good+["topic","yes"],"items[1]"),
            (good+good,"items[1]"), (good+good+["topic","no"],"items[1]"),
            (["a","b","E1","E1"],"items[1][2]"),
            (["a","b",["E1"],"E1"],"items[1][3]"),
            (["a","b",["E1","bad"],[]],"items[1][2][1]"),
            (["a","b",["E1"],["bad"]],"items[1][3][0]"),
            (["a","",["E1"],[]],"items[1][1]"),
        ):
            event = r.inspect({"0":dict(answer(t),items=[good,item])})
            self.assertEqual(event["diagnostics"],{"0":[field]},item)
        self.assertFalse(r.rounds)

    def test_bad_topics_and_safe_hints(self):
        r = base.state(1)
        t, = r.ready()
        for topics, field in [
            ({"1":dict(topic="topic",stance="yes")},"topics"),
            ({"0":dict(topic="topic")},"topics[0]"),
            ({"0":dict(topic="topic",stance="maybe")},"topics[0].stance"),
            ({"0":dict(topic="token=DO_NOT_PRINT",stance="yes")},"topics[0].topic"),
        ]:
            event = r.inspect({"0":dict(answer(t),topics=topics)})
            self.assertEqual(event["diagnostics"],{"0":[field]})
            self.assertNotIn("DO_NOT_PRINT",json.dumps(event))

    def test_legacy_compact_archives(self):
        r = base.state(1)
        t, = r.ready()
        obj = answer(t)
        del obj["topics"]
        obj["items"][0].extend(["旧命题","yes"])
        checked = validate_result(t,obj,r.catalogs["R1"],schema="1.2")
        self.assertEqual(checked["findings"][0]["topic"],"旧命题")
        obj["items"][0] = obj["items"][0][:3]
        self.assertEqual(validate_result(t,obj,r.catalogs["R1"],schema="1.2")["status"],"ok")

    def test_five_replies_three_damaged_with_untrusted_braces(self):
        from swarm_transcript import transcript
        r = base.state(5,5)
        raw = [json.dumps(answer(t)) for t in r.ready()]
        raw[0] = raw[0][:-1]
        raw[2] = raw[2].replace('"items":', '"items":{,')
        raw[4] = raw[4][:-1] + ",}"
        data,issues = {},[]
        transcript("\n".join(raw),set(r.tasks),data,issues)
        event = base.submit(r,data)
        self.assertEqual(set(event["results"]),{"1","3"})
        self.assertEqual([p["task_id"] for p in issues],["0","2","4"])
        self.assertEqual([p["line"] for p in issues],[1,3,5])
        self.assertEqual(set(event["errors"]),{"0","2","4"})
        self.assertEqual(len(r.ready()),3)
        for text in (raw[1]+"\n"+raw[1], '{"task_id":"other"}', '{"wrapper":'+raw[1]+'}'):
            with self.assertRaises(ValueError):
                transcript(text,set(r.tasks),{},[])

    def test_partial_timings_include_rejected_and_missing(self):
        r = base.state(3)
        r.receive({"0":answer(r.ready()[0]), "1":"{"},batch=1,sent=3,limited=False,elapsed_ms=100,
                  tokens=0,task_timings={"1":dict(start_ms=5,end_ms=65,elapsed_ms=60),
                                         "2":dict(start_ms=15,end_ms=75,elapsed_ms=60)})
        r.receive({t["task_id"]:answer(t) for t in r.ready()},batch=2,sent=2,limited=False,
                  elapsed_ms=100,tokens=0,task_timings={"1":dict(start_ms=0,end_ms=30,elapsed_ms=30)})
        s = r.merge()["summary"]
        self.assertEqual(s["task_duration_ms"]["missing"],2)
        self.assertEqual(s["worker_to_wall_ratio"],0.75)
        self.assertEqual(s["worker_to_wall_ratio_scope"],"lower_bound")
        self.assertEqual(s["measured_concurrency"],2)
        self.assertEqual(s["measured_concurrency_scope"],"lower_bound")
        self.assertEqual([b["measured_concurrency"] for b in s["batches"]],[2,1])
        self.assertEqual(s["batches"][0]["outside_worker_ms"],"unknown")
        self.assertEqual(s["batches"][0]["window_count"],2)


class Host24(unittest.TestCase):
    setUp = base.HostCLI.setUp
    cli = base.HostCLI.cli
    scan = base.HostCLI.scan

    def run_cli(self, *args, text="", code=0):
        cmd = [sys.executable,"-I","-B",base.KIT/"run.py","swarm",args[0],self.d,*self.roots,*map(str,args[1:])]
        p = subprocess.run(cmd,input=text.encode(),capture_output=True,timeout=45)
        self.assertEqual(p.returncode,code,p.stderr.decode("utf8","replace"))
        return p.stderr.decode("utf8","replace") if code == 2 else json.loads(p.stdout)

    def prepare(self, *opts):
        self.d = self.scan("review","dfx","--commit","HEAD","--host-slots",5,"--path","service/SiteJob.java")
        self.scratch = self.work/"第一批"
        tasks = self.run_cli("next","--exchange",self.scratch,*opts)["tasks"]
        self.assertEqual(len(tasks),3)
        self.packets = [read(Path(t["packet"])) for t in tasks]
        self.keys = [t["task_id"] for t in tasks]
        return tasks

    def raw(self,i):
        t = self.packets[i]
        obj = dict(t["compact_template"],items=[["检查结果 {1}","仅此入口",[t["evidence"][0]["ref"]],[]]])
        return json.dumps(obj,ensure_ascii=False)

    def test_broken_lines_recover_and_retry(self):
        self.prepare()
        a,b,c = self.keys
        raw = "\n".join(["host",self.raw(0)[:-1]+",}",self.raw(1),self.raw(2)[:-1]+",}"])
        args = ["--batch",1,"--transcript","-"]
        preview = self.run_cli("preflight",*args,text=raw,code=1)
        self.assertEqual(preview["accepted"],[b])
        self.assertEqual([p["line"] for p in preview["parse_errors"]],[2,4])
        self.assertFalse((self.d/"swarm/batch-000001.json").exists())
        result = self.run_cli("submit",*args,"--sent",3,"--task-window",a,20,70,text=raw)
        self.assertEqual(result["rejected"],{a:"format",c:"format"})
        self.assertEqual(result["parse_errors"],preview["parse_errors"])
        retry = self.run_cli("next","--exchange",self.work/"第二批")["tasks"]
        self.assertEqual([t["task_id"] for t in retry],[a,c])
        for record,line in zip(retry,[2,4]):
            t = read(Path(record["packet"]))
            self.assertIn("不是合法 JSON",t["correction"]["hint"])
            self.assertIn(f"第 {line} 行",record["dispatch_prompt"])
            self.assertEqual(t["dispatch_prompt"],record["dispatch_prompt"])
            self.assertEqual(t["attempt"],2)
        self.cli("check",self.d)

    def test_unnamed_damage_not_assigned_by_order(self):
        self.prepare()
        raw = "\n".join(['{“secret”: "DO_NOT_PRINT"}',self.raw(2),self.raw(0)])
        data = self.run_cli("submit","--batch",1,"--transcript","-","--sent",3,text=raw)
        self.assertEqual(data["rejected"],{self.keys[1]:"missing"})
        self.assertEqual(data["parse_errors"][0]["line"],1)
        self.assertNotIn("DO_NOT_PRINT",json.dumps(data))
        self.assertNotIn("DO_NOT_PRINT",(self.d/"swarm/batch-000001.json").read_text("utf8"))

    def test_exported_prompt_and_existing_directory(self):
        records = self.prepare()
        for t,rec in zip(self.packets,records):
            self.assertIn("固定 4 个元素",rec["dispatch_prompt"])
            self.assertEqual(t["dispatch_prompt"],rec["dispatch_prompt"])
            self.assertEqual(t["reply_path"],rec["reply"])
            self.assertEqual(t["delivery"],"readonly")
        self.assertIn("全新",self.run_cli("next","--exchange",self.scratch,code=2))
        self.run_cli("next","--worker-output",code=2)
        self.run_cli("next","--exchange",self.project/"bad","--worker-output",code=2)
        self.assertFalse((self.project/"bad").exists())

    def test_capture_measurements_survive_rejection_and_empty_reply(self):
        self.prepare()
        a,b,c = self.keys
        common = ["--exchange",self.scratch,"--batch",1]
        self.run_cli("capture",*common,"--task",a,"--task-window",a,0,45,text=self.raw(0))
        self.run_cli("capture",*common,"--task",b,"--task-window",b,5,60,text=self.raw(1)[:-1])
        result = self.run_cli("capture",*common,"--task",c,"--task-window",c,10,70)
        self.assertFalse(result["has_reply"])
        self.run_cli("submit",*common,"--sent",3,"--task-elapsed",a,45,code=2)
        result = self.run_cli("submit",*common,"--sent",3,"--elapsed-ms",100)
        self.assertEqual(result["rejected"],{b:"format",c:"missing"})
        event = read(self.d/"swarm/batch-000001.json")
        self.assertEqual(set(event["task_timings"]),set(self.keys))
        self.assertEqual(event["task_timings"][c]["elapsed_ms"],60)
        self.cli("check",self.d)

    def test_host_capture_and_scoped_output(self):
        tasks = self.prepare("--worker-output")
        for task,t in zip(tasks,self.packets):
            self.assertEqual(t["delivery"],"single_file")
            self.assertIn(task["reply"],t["dispatch_prompt"])
        a,b,c = self.keys
        common = ["--exchange",self.scratch,"--batch",1]
        self.run_cli("capture",*common,"--task",a,text="~~~json\n"+self.raw(0)+"\n~~~")
        self.run_cli("capture",*common,"--task",a,text=self.raw(0),code=2)
        self.run_cli("capture",*common,"--task",b,text=self.raw(1)[:-1])
        Path(tasks[2]["reply"]).write_text(self.raw(2),encoding="utf8")
        self.run_cli("capture",*common,"--task",c,"--role","worker",text=self.raw(2),code=2)
        result = self.run_cli("submit",*common,"--sent",3)
        self.assertEqual(result["accepted"],[a,c])
        self.assertEqual(result["rejected"],{b:"format"})
        self.assertIn("不是合法 JSON",result["hints"][b])
