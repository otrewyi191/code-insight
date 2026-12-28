"""Offline protocol 1.4 regressions. No host, model or business project required."""
import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_swarm as base
import test_swarm_24 as previous
from swarm_host import import_results
from swarm_plan import read
from swarm_protocol import Review, validate_result
from swarm_transcript import transcript


def rows(ref="E1"):
    return [["判断一", "边界一", [ref], []], ['判断二含 "items": [ ]', "边界二", [], [ref]]]


def example(t, flat=False):
    pair = rows()
    return dict(previous.answer(t), items=sum(pair, []) if flat else pair,
                topics={"1":dict(topic="是否完成", stance="no")})


def adjacent(obj):
    # Remove just the two outer brackets, leaving separate adjacent arrays.
    token = json.dumps(obj["items"])
    return json.dumps(obj).replace(token, token[1:-1])


class Protocol25(unittest.TestCase):
    def test_flat_keeps_roles_topics_and_anchors(self):
        r = base.state(1)
        task, = r.ready()
        catalog = r.catalogs["R1"]
        normal = validate_result(task, example(task), catalog)
        obj = example(task, True)
        self.assertEqual(validate_result(task, obj, catalog), normal)
        self.assertEqual(len(obj["items"]), 8)
        self.assertEqual(next(f for f in normal["findings"] if "topic" in f)["evidence"][0]["role"], "counter")
        preview = r.inspect({"0":obj})
        self.assertEqual(preview["repairs"], {"0":"items_brackets"})
        self.assertFalse(r.rounds)
        self.assertEqual(base.submit(r, {"0":obj}), dict(preview, batch=1, sent=1, limited=False,
                         task_timings={}, elapsed_ms="unknown", tokens="unknown", elapsed_source="unknown"))
        self.assertEqual(r.merge()["summary"]["repaired"], 1)

    def test_23_synthetic_tasks_12_bracket_variants(self):
        r = base.state(23, 5)
        while r.ready():
            data, issues = {}, []
            records = []
            for t in r.ready():
                n = int(t["task_id"])
                records.append(adjacent(example(t)) if n < 6 else json.dumps(example(t, n < 12)))
            transcript("\n".join(reversed(records)), set(r.tasks), data, issues)
            self.assertFalse(issues)
            base.submit(r, data)
        s = r.merge()["summary"]
        self.assertEqual((s["repaired"], s["accepted"], s["retries"]), (12, 23, 0))
        replay = Review(r.plan, r.catalogs)
        for event in r.rounds:
            replay.apply(event)
        self.assertEqual(r.merge(), replay.merge())

    def test_no_repair_for_ambiguous_unsafe_or_over_limit(self):
        r = base.state(1)
        task, = r.ready()
        flat = example(task, True)
        for items in (flat["items"][:-1], [rows()[0], *rows()[1]], [sum(rows(), [])],
                      flat["items"]*251, ["a","b","E1",[]], ["token=DO_NOT_PRINT","b",["E1"],[]]):
            obj = dict(flat, items=items, topics={})
            self.assertEqual(r.inspect({"0":obj})["errors"], {"0":"format"})
        obj = dict(flat, items=flat["items"]*250)
        self.assertEqual(r.inspect({"0":obj})["errors"], {})
        for obj, code in [(dict(flat, repo="other"),"invalid_reference"),
                          (dict(flat, items=sum(rows("bogus"), [])),"reference"),
                          (dict(flat, topics={"2":{}}),"format")]:
            event = r.inspect({"0":obj})
            self.assertFalse(event["repairs"])
            self.assertEqual(event["errors"], {"0":code})

    def test_syntax_recovery_is_local_to_items_and_one_line(self):
        r = base.state(2)
        a, b = r.ready()
        obj = example(a)
        raw = adjacent(obj)
        normal = json.dumps(obj)
        flat = json.dumps(example(a, True))
        for text in (raw, raw.replace('"items": [','"items": [['),
                     flat.replace(']], "topics"', ']]], "topics"'),
                     flat.replace(']], "topics"', '], "topics"')):
            data, issues = {}, []
            transcript(text+"\n"+json.dumps(example(b)), set(r.tasks), data, issues)
            self.assertFalse(issues)
            self.assertEqual(r.inspect(data)["repairs"], {"0":"items_brackets"})
            self.assertEqual(r.inspect({"0":text})["results"], r.inspect({"0":normal})["results"])
        for bad in (raw[:-1], raw.replace('"topics":', '"topics"'),
                    raw.replace('], [', '] [', 1), raw.replace('"items":', '"unknowns":'),
                    raw.replace('"items":', '"items": [7, ')):
            self.assertEqual(r.inspect({"0":bad})["errors"], {"0":"format","1":"missing"})
        with self.assertRaises(ValueError):
            transcript(raw[:-1]+', "task_id":"1"}', set(r.tasks), {}, [])

    def test_legacy_schema_and_repair_tampering(self):
        r = base.state(1)
        task, = r.ready()
        old = Review(dict(r.plan, schema="1.3"), r.catalogs)
        self.assertEqual(old.inspect({"0":example(task, True)})["errors"], {"0":"format"})
        self.assertNotIn("repairs", base.submit(old, {"0":example(task)}))
        self.assertNotIn("repaired", old.merge()["summary"])
        event = base.submit(r, {"0":example(task, True)})
        for bad in ({"0":"DO_NOT_PRINT"}, {"other":"items_brackets"}, []):
            with self.assertRaises(ValueError):
                Review(r.plan, r.catalogs).apply(dict(event, repairs=bad))

    def test_synthesis_waits_for_retry_and_cannot_overstate_coverage(self):
        r = base.state(3)
        r.tasks["2"].update(module="advise", depends=["0","1"])
        a, _ = r.ready()
        base.submit(r, {"0":example(a), "1":"{"})
        self.assertEqual([t["task_id"] for t in r.ready()], ["1"])
        base.submit(r, {"1":"{"})
        child, = r.ready()
        self.assertEqual(r.incomplete(child), {"1":"format"})
        event = base.submit(r, {"2":example(child)})
        self.assertEqual(event["results"]["2"]["status"], "partial")
        merged = r.merge()
        self.assertEqual(merged["summary"]["dependency_partial"], 1)
        self.assertEqual(merged["summary"]["dependency_blocked"], 0)
        self.assertEqual(merged["uncovered"][-1]["incomplete_dependencies"], {"1":"format"})
        self.assertEqual(merged["uncovered"][0]["reason"], "format")
        replay = Review(r.plan, r.catalogs)
        for e in r.rounds[:-1]:
            replay.apply(e)
        bad = copy.deepcopy(event)
        bad["results"]["2"].update(status="ok", unknowns=[])
        with self.assertRaises(ValueError):
            replay.apply(bad)

    def test_no_sources_or_old_plan_still_block(self):
        for schema, valid in (("1.3",True), ("1.4",False)):
            r = base.state(3)
            r.schema = schema
            r.tasks["2"].update(module="advise", depends=["0","1"])
            a, b = r.ready()
            blocked = dict(example(b), status="blocked", items=[], topics={}, unknowns=["未核实"])
            base.submit(r, {"0":example(a) if valid else dict(blocked, task_id="0"), "1":blocked})
            self.assertFalse(r.ready())
            self.assertEqual(r.merge()["summary"]["dependency_blocked"], 1)

    def test_no_extra_chance_for_reference_errors_or_unrelated_work(self):
        for module, kinds in (("advise", ("reference","format")), ("advise", ("format","reference")),
                              ("design", ("format","format"))):
            r = base.state(2)
            r.tasks["1"].update(module=module, depends=["0"])
            for kind in kinds:
                obj = dict(example(r.ready()[0]), items=rows("bogus")) if kind == "reference" else "{"
                base.submit(r, {"0":obj})
            self.assertFalse(r.ready())
            self.assertEqual(r.merge()["summary"]["full_format_retries"],0)

    def test_final_attempt_requires_full_reply_and_stops(self):
        r = base.state(2)
        r.tasks["1"].update(module="advise", depends=["0"])
        for _ in range(2):
            base.submit(r, {"0":"{"})
        task, = r.ready()
        self.assertEqual(task["attempt"], 3)
        self.assertEqual(base.submit(r, {"0":example(task)})["errors"], {"0":"format"})
        self.assertFalse(r.ready())
        self.assertEqual(r.merge()["summary"]["dependency_blocked"],1)

    def test_export_rejects_mixed_identities_logs_and_timing_conflicts(self):
        r = base.state(2)
        batch = r.ready()
        raw = json.dumps(example(batch[0]))
        row = dict(task_id="0", result=raw, start_ms=1, end_ms=20)
        for data in ([row,row], [dict(row, task_id="1")], [dict(row, attempt=2)],
                     [dict(row, role="user")], [dict(row, start_ms=True)], [dict(row, end_ms=-10)],
                     [dict(row, duration_ms=1)], [dict(row, result=raw+"\n"+raw)],
                     [dict(row, content=raw)], [{"role":"assistant","content":[{"type":"tool_use"}]}]):
            with self.assertRaises(ValueError):
                import_results(json.dumps(data), batch, {}, [], {})
        with self.assertRaises(ValueError):
            import_results(json.dumps(row), batch, {}, [], {"0":dict(elapsed_ms=4)})


class Host25(unittest.TestCase):
    setUp = base.HostCLI.setUp
    cli = base.HostCLI.cli
    scan = base.HostCLI.scan
    prepare = previous.Host24.prepare
    raw = previous.Host24.raw
    run_cli = previous.Host24.run_cli

    def test_single_dependency_full_format_rescue_in_generated_full_plan(self):
        self.d = self.scan("review","full","--commit","HEAD","--host-slots",5)
        plan = read(self.d/"swarm/plan.json")
        parent = next(t["depends"][0] for t in plan["tasks"] if t["module"]=="advise" and len(t["depends"])==1)
        for number in range(1, 12):
            batch = self.run_cli("next","--exchange",self.work/f"batch-{number}")
            if not batch["tasks"]:
                break
            payload = {}
            for rec in batch["tasks"]:
                task = read(Path(rec["packet"]))
                key = task["task_id"]
                if key == parent and task["attempt"] < 3:
                    payload[key] = "{"
                    continue
                if key == parent:
                    self.assertEqual(task["attempt"],3)
                    self.assertIsNone(task["compact_template"])
                    self.assertIn("仅用完整 reply_template", task["dispatch_prompt"])
                e = task["evidence"][0]
                payload[key] = dict(task["reply_template"],reviewed_paths=[e["path"]],
                                    coverage=[dict(ref=e["ref"],role="support")])
            self.run_cli("submit","--batch",number,"--sent",len(payload),text=json.dumps(payload))
        s = self.run_cli("merge")["summary"]
        self.assertEqual((s["full_format_retries"],s["retries"],s["dependency_blocked"]), (1,2,0))
        self.assertEqual(s["accepted"], len(plan["tasks"]))
        self.cli("check",self.d)

    def test_two_examples_and_exchange_diagnostics(self):
        tasks = self.prepare()
        for i, (t, record) in enumerate(zip(self.packets, tasks)):
            for text in (t["dispatch_prompt"],Path(t["read_once"][0]).read_text("utf8")):
                demo, _ = json.JSONDecoder().raw_decode(text.split('"items":',1)[1])
                self.assertEqual(list(map(len, demo)), [4,4])
            pair = rows(t["evidence"][0]["ref"])
            obj = dict(t["compact_template"],items=sum(pair,[]) if i == 0 else pair)
            path = Path(record["reply"])
            path.write_text(adjacent(obj) if i == 1 else json.dumps(obj), encoding="utf8")
        args = ["--exchange",self.scratch,"--batch",1]
        preview = self.run_cli("preflight",*args)
        self.assertEqual(set(preview["repairs"]),set(self.keys[:2]))
        self.assertTrue(all("已自动修正" in v for v in preview["repairs"].values()))
        submitted = self.run_cli("submit",*args,"--sent",3)
        self.assertEqual(submitted["repairs"],preview["repairs"])
        self.assertEqual(self.run_cli("merge")["summary"]["repaired"],2)
        self.cli("check",self.d)

    def test_callback_free_jsonl_with_bad_and_empty_results(self):
        self.prepare()
        a,b,c = self.keys
        file = self.work/"最终回答.jsonl"
        exported = [dict(task_id=c, attempt=1, result=None, duration_ms=42),
                    dict(type="result",task_id=b, result=self.raw(1)[:-1],start_ms=15,end_ms=55),
                    dict(role="assistant",content=[dict(type="text",text=self.raw(0))],start_ms=10,end_ms=50)]
        file.write_text("\n".join(json.dumps(o) for o in exported),encoding="utf-8-sig")
        args = ["--host-results",file,"--batch",1,"--sent",3]
        self.run_cli("submit",*args,"--task-elapsed",b,5,code=2)
        p = self.run_cli("preflight",*args,code=1)
        self.assertEqual(p["timed_tasks"],sorted(self.keys))
        self.assertEqual(p["untimed_rejections"],[])
        self.assertEqual(p["parse_errors"][0]["source"],2)
        self.assertFalse((self.d/"swarm/batch-000001.json").exists())
        result = self.run_cli("submit",*args,"--elapsed-ms",120)
        self.assertEqual(result["rejected"],{b:"format",c:"missing"})
        retry = self.run_cli("next","--exchange",self.work/"第二批")["tasks"]
        self.assertIn("每个条目需要用 [ ]",retry[0]["dispatch_prompt"])
        responses = [json.loads(self.raw(i)) for i in [1,2]]
        for obj in responses:
            obj["attempt"] = 2
        self.run_cli("submit","--batch",2,"--sent",2,"--host-results","-","--elapsed-ms",100,
                     "--task-elapsed",b,41,"--task-elapsed",c,50,text=json.dumps(responses))
        s = self.run_cli("merge")["summary"]
        self.assertEqual(s["rejected_duration_ms"],dict(count=2,missing=0,total=82))
        self.assertEqual(s["task_duration_ms"]["missing"],0)
        self.assertEqual(s["task_duration_ms"]["count"],5)
        self.assertEqual(s["batches"][0]["timed_rejections"],[b,c])
        self.cli("check",self.d)

    def test_transcript_preflight_highlights_missing_observations(self):
        self.prepare()
        a,b,c = self.keys
        raw = "\n".join([self.raw(1)[:-1],self.raw(0)])
        args = ["--batch",1,"--sent",3,"--transcript","-","--task-window",a,0,80,"--task-window",b,5,77]
        preview = self.run_cli("preflight",*args,text=raw,code=1)
        self.assertEqual(preview["untimed_rejections"],[c])
        result = self.run_cli("submit",*args,"--task-window",c,4,70,text=raw)
        self.assertEqual(result["untimed_rejections"],[])
        self.assertEqual(set(read(self.d/"swarm/batch-000001.json")["task_timings"]),set(self.keys))
        self.cli("check",self.d)
