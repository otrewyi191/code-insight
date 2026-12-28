"""Offline protocol tests. Only the separate documented native trial used real agents."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "skills/_reverse_core"))
sys.path.insert(0, str(KIT / "examples"))
import site_demo
from swarm_plan import balanced_scenarios, batches, decide, read
from swarm_protocol import IDENTITY, Review, decode, ref_key, validate_result

REF = dict(id="E1", module="design", path="demo.py", line=1, symbol="f",
           version="WORKTREE@fake", side="target")


def tasks(count):
    return [dict(task_id=str(i), repo="R1", run_id="run", scope_id="scope", module="design",
                 subjects=["f"], question="?", evidence_ids=["E1"], depends=[], rules=[]) for i in range(count)]


def state(n=3, width=3):
    return Review(dict(tasks=tasks(n), selected="swarm" if width > 1 else "serial", width=width,
                       options={"strategy": "swarm"}), {"R1": {"E1": [REF]}})


def answer(t, ref=REF, stance="yes"):
    result = {k: t[k] for k in IDENTITY}
    proof = dict(ref, role="support")
    return dict(result, status="ok", reviewed_paths=[ref["path"]], unknowns=[],
                findings=[dict(claim="可复查判断", limits="仅静态", topic="能否提交", stance=stance,
                               evidence=[proof, proof])])


def submit(review, payload, limited=False):
    return review.receive(payload, batch=len(review.rounds)+1,
                          sent=len(review.ready()) if review.width > 1 else 0,
                          elapsed_ms="unknown", tokens="unknown", limited=limited)


class Protocol(unittest.TestCase):
    def test_batch_shapes_and_limits(self):
        for n, sizes in [(0, []), (1, [1]), (3, [3]), (5, [5]), (8, [5, 3])]:
            self.assertEqual(list(map(len, batches(tasks(n), 5))), sizes)
        for invalid in (True, 0, 6):
            with self.assertRaises(ValueError):
                batches(tasks(3), invalid)
        cfg = dict(strategy="auto", host_slots=4, concurrency=5)
        self.assertEqual(decide(cfg, tasks(8))[:2], ("swarm", 4))
        for changes in (dict(strategy="serial"), dict(host_slots=0), dict(concurrency=1)):
            self.assertEqual(decide(dict(cfg, **changes), tasks(3))[0], "serial")
        self.assertEqual(decide(cfg, tasks(1))[0], "serial")
        self.assertEqual(decide(cfg, [])[0], "static")

    def test_dependencies_and_blocked(self):
        r = state(2)
        r.tasks["1"]["depends"] = ["0"]
        self.assertEqual(batches(list(r.tasks.values()), 3), [["0"], ["1"]])
        blocked = dict(answer(r.ready()[0]), findings=[], reviewed_paths=[], status="blocked", unknowns=["缺材料"])
        submit(r, {"0": blocked})
        self.assertFalse(r.ready())
        self.assertEqual(r.merge()["uncovered"][1]["reason"], ["缺材料"])
        self.assertEqual(r.merge()["summary"]["blocked"], 1)
        self.assertEqual(r.merge()["summary"]["retries"], 0)
        r.tasks["0"]["depends"] = ["1"]
        with self.assertRaises(ValueError):
            batches(list(r.tasks.values()), 3)

    def test_retry_once_limit_and_missing(self):
        r = state(5)
        first = r.ready()
        event = submit(r, {"0": answer(first[0]), "1": "{broken"}, limited=True)
        self.assertEqual(event["errors"], {"1": "format", "2": "missing"})
        self.assertEqual(r.width, 2)
        self.assertEqual([t["attempt"] for t in r.ready()], [2, 2])
        submit(r, {"1": answer(first[1]), "2": {"error": "tool"}})
        self.assertEqual(set(r.failed), {"1", "2"})
        submit(r, {t["task_id"]: answer(t) for t in r.ready()})
        self.assertEqual(r.merge()["summary"]["ok"], 3)
        self.assertEqual(r.merge()["summary"]["retries"], 2)
        with self.assertRaises(ValueError):
            r.apply(event)

    def test_deterministic_serial_and_swarm(self):
        results = []
        for width in (1, 3, 5):
            r = state(5, width)
            while r.ready():
                submit(r, {t["task_id"]: answer(t) for t in reversed(r.ready())})
            results.append(r.merge()["findings"])
            self.assertEqual(len(results[-1][0]["evidence"]), 1)
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], results[2])
        with self.assertRaises(ValueError):
            decode('{"same":1,"same":2}')

    def test_conflict_only_one_review(self):
        r = state(2)
        a, b = r.ready()
        submit(r, {"0": answer(a), "1": answer(b, stance="no")})
        counter, = r.ready()
        self.assertEqual(counter["module"], "counter")
        self.assertNotIn("claim", counter)
        submit(r, {counter["task_id"]: answer(counter)})
        self.assertFalse(r.ready())
        self.assertEqual(r.merge()["summary"]["counter_reviews"], 1)
        self.assertEqual(len(r.merge()["findings"]), 2)
        self.assertIn("R1", r.merge()["conflicts"])

    def test_identity_coverage_and_evidence(self):
        r = state()
        t = r.ready()[0]
        def valid(obj):
            return validate_result(t, obj, r.catalogs["R1"])
        for key in IDENTITY:
            with self.assertRaises(ValueError):
                valid(dict(answer(t), **{key: True if key == "attempt" else "other"}))
        for key in REF:
            with self.assertRaises(ValueError):
                valid(answer(t, dict(REF, **{key: "../x.py" if key == "path" else "other"})))
        empty = dict(answer(t), findings=[])
        with self.assertRaises(ValueError):
            valid(empty)
        self.assertEqual(valid(dict(empty, coverage=[dict(REF, role="counter")]))["status"], "ok")
        with self.assertRaises(ValueError):
            valid(dict(answer(t), unknowns=["token=DO_NOT_PRINT_100"]))
        with self.assertRaises(ValueError):
            valid(dict(answer(t), reviewed_paths=["/outside.py"]))
        with self.assertRaises(ValueError):
            valid(dict(answer(t), status="blocked"))

    def test_23_task_recovery_with_valid_second_attempts(self):
        # Protocol simulation only. No host, source code or model throughput is involved.
        for schema, width, expected in (("1.0", 3, 17), ("1.1", 5, 23)):
            plan = dict(tasks=tasks(23), schema=schema, width=width, selected="swarm",
                        options={"strategy":"swarm"})
            plan["tasks"][21]["depends"] = ["18"]
            r = Review(plan, {"R1":{"E1":[REF]}})
            while r.ready():
                payload = {}
                for t in r.ready():
                    k = t["task_id"]
                    obj = answer(t)
                    if t["attempt"] == 1:
                        if k in ("1","2"):
                            obj["reviewed_paths"].append("out-of-scope.xml")
                        elif k in ("3","11","18"):
                            obj = answer(t,dict(REF,line=800))
                        elif k == "8":
                            obj = '{"unknowns":[“invalid”]}'
                    elif schema == "1.1":
                        obj["findings"][0]["evidence"] = [dict(ref=ref_key(REF),role="support")]
                    payload[k] = obj
                submit(r,payload)
            result = r.merge()
            summary = result["summary"]
            self.assertEqual(summary["ok"], expected)
            self.assertEqual(len(result["uncovered"]), 23-expected)
            self.assertEqual(summary["tokens"], "unknown")
            self.assertEqual(summary["elapsed_ms"], "unknown")
            if schema == "1.1":
                self.assertEqual(summary["rejections"],{"reference":5,"format":1})
                self.assertEqual(summary["dependency_blocked"],0)
                self.assertEqual(summary["retries"],6)

    def test_reference_repair_unlocks_dependents(self):
        r = state(3)
        r.tasks["2"]["depends"] = ["0", "1"]
        a, b = r.ready()
        broken = answer(a, dict(REF, line=9))
        broken["reviewed_paths"].append("outside.xml")
        preview = r.inspect({"0": broken, "1": answer(b)})
        self.assertEqual(preview["errors"], {"0": "reference"})
        self.assertIn("reviewed_paths[1]", preview["diagnostics"]["0"])
        self.assertIn("findings[0].evidence[0].line", preview["diagnostics"]["0"])
        self.assertNotIn("outside.xml", json.dumps(preview))
        self.assertEqual(r.ready(), [a,b])
        submit(r, {"0": broken, "1": answer(b)})
        retry, = r.ready()
        self.assertEqual(retry["attempt"], 2)
        fixed = answer(retry)
        fixed["findings"][0]["evidence"] = [{"ref": ref_key(REF), "role": "counter"}]
        submit(r, {"0": fixed})
        self.assertEqual(r.results["0"]["findings"][0]["evidence"], [dict(REF, role="counter")])
        child, = r.ready()
        self.assertEqual(child["task_id"], "2")
        submit(r, {"2": answer(child)})
        summary = r.merge()["summary"]
        self.assertEqual((summary["accepted"], summary["retries"], summary["dependency_blocked"]), (3, 1, 0))
        self.assertEqual(summary["rejections"], {"reference": 1})

    def test_reference_retry_limit_and_uncovered_chain(self):
        r = state(2)
        r.tasks["1"]["depends"] = ["0"]
        for n in (1, 2):
            t, = r.ready()
            self.assertEqual(t["attempt"], n)
            bad = answer(t, dict(REF,id="other"))
            bad["findings"][0]["evidence"].append(dict(ref="untrusted",role="support"))
            event = submit(r, {"0":bad})
            self.assertIn("findings[0].evidence[0].id", event["diagnostics"]["0"])
            self.assertIn("findings[0].evidence[2].ref", event["diagnostics"]["0"])
        result = r.merge()
        self.assertEqual(result["summary"]["failed"], 1)
        self.assertEqual(result["summary"]["dependency_blocked"], 1)
        self.assertEqual(result["uncovered"][1]["blocked_by"], ["0"])
        self.assertEqual(result["findings"], [])

    def test_ambiguous_sides_and_identity(self):
        r = state(1)
        t, = r.ready()
        parent = dict(REF, side="base", version="before", line=8)
        r.catalogs["R1"]["E1"].append(parent)
        self.assertNotEqual(ref_key(parent),ref_key(REF))
        forged = answer(t, dict(parent, ref=ref_key(REF)))
        self.assertEqual(r.inspect({"0":forged})["errors"],{"0":"reference"})
        bad = answer(t, dict(REF, line=8))
        self.assertIn("findings[0].evidence[0].line",r.inspect({"0":bad})["diagnostics"]["0"])
        bad["findings"][0]["evidence"] = [dict(ref=ref_key(REF), role="support", line=8)]
        self.assertEqual(r.inspect({"0":bad})["errors"], {"0":"reference"})
        valid = dict(answer(t), findings=[], coverage=[dict(ref=ref_key(parent),role="counter")])
        missing = {k:v for k,v in valid.items() if k not in IDENTITY}
        self.assertEqual(r.inspect({"0":missing})["diagnostics"]["0"], list(IDENTITY))
        bad = dict(missing, repo="other")
        self.assertEqual(r.inspect({"0":bad})["errors"], {"0":"invalid_reference"})
        self.assertEqual(r.inspect({"0":valid})["results"]["0"]["coverage"],[dict(parent,role="counter")])

    def test_balanced_groups_preserve_scenarios(self):
        checks = [dict(scenario_id=str(i),n=n) for i in range(24) for n in range(9 if i<12 else 1)]
        groups = balanced_scenarios(checks)
        self.assertEqual(list(map(len,groups)), [10]*12)
        self.assertEqual(sum(len({row["scenario_id"] for row in g}) for g in groups),24)
        self.assertEqual(groups,balanced_scenarios(checks))

    def test_no_recursive_or_unplanned_round(self):
        r = state(2, 1)
        with self.assertRaises(ValueError):
            submit(r, {"1": answer(r.ready()[0])})
        with self.assertRaises(ValueError):
            r.merge()
        with self.assertRaises(ValueError):
            r.receive({}, batch=1, sent=1, elapsed_ms=0, tokens=0, limited=False)


class HostCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="协作 空间 ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.project = site_demo.build(self.work / "业务 示例")
        self.roots = ["--root", self.project]

    def cli(self, *args, payload=None, fail=False):
        proc = subprocess.run([sys.executable, "-I", "-B", str(KIT/"run.py"), *map(str, args)],
                              input=json.dumps(payload, ensure_ascii=False).encode(), capture_output=True,
                              cwd=self.work, timeout=90)
        self.assertEqual(bool(proc.returncode), fail, proc.stderr.decode("utf8", "replace"))
        if not fail and args[0] != "merge":
            return json.loads(proc.stdout)

    def scan(self, name, *args):
        out = self.work / name
        self.cli(*args, *self.roots, "--out", out)
        return out

    def test_exchange_preflight_clock_and_repair(self):
        d = self.scan("本轮评审", "dfx", "--commit", "HEAD", "--host-slots", 5,
                      "--path", "service/SiteJob.java")
        self.assertEqual(read(d/"swarm/plan.json")["options"]["concurrency"], 5)
        scratch = self.work/"临时交接"
        args = [d, *self.roots, "--exchange", scratch]
        self.cli("swarm", "next", d, *self.roots, "--exchange", self.project/"bad", fail=True)
        self.assertFalse((self.project/"bad").exists())
        batch = self.cli("swarm", "next", *args, "--limit", 1)
        self.assertEqual(len(batch["tasks"]),3)
        self.cli("swarm", "next", *args, fail=True)
        start = d/"swarm/start-000001.json"
        stamp = start.read_bytes()
        self.cli("swarm", "next", d, *self.roots)
        self.assertEqual(start.read_bytes(),stamp)
        for rec in batch["tasks"]:
            task = read(Path(rec["packet"]))
            self.assertIsNone(task["next_offset"])
            self.assertTrue(all(ref["ref"] for ref in task["evidence"]))
            good = dict(task["reply_template"], reviewed_paths=[task["evidence"][0]["path"]],
                        coverage=[dict(ref=task["evidence"][0]["ref"], role="support")])
            Path(rec["reply"]).write_text(json.dumps(good),encoding="utf-8-sig")
        last = batch["tasks"][-1]
        key = last["task_id"]
        Path(last["reply"]).write_text('{"unknowns":[“bad”]}',encoding="utf8")
        before = {p.name:p.read_bytes() for p in (d/"swarm").iterdir()}
        args += ["--batch",1]
        cmd = [sys.executable, "-I", "-B", KIT/"run.py", "swarm","preflight", *map(str,args)]
        check = subprocess.run(cmd, capture_output=True, timeout=30)
        self.assertEqual(check.returncode,1,check.stderr)
        self.assertEqual(json.loads(check.stdout)["diagnostics"][key],["json[1,14]"])
        self.assertEqual(before,{p.name:p.read_bytes() for p in (d/"swarm").iterdir()})
        submitted = self.cli("swarm","submit",*args,"--sent",3,"--tokens",21)
        self.assertIsInstance(submitted["elapsed_ms"],int)
        self.assertEqual(submitted["elapsed_source"],"next_to_submit")
        self.assertEqual(len(submitted["accepted"]),2)
        retry, = self.cli("swarm","next",d,*self.roots)["tasks"]
        self.assertEqual(retry["correction"]["error"],"format")
        self.assertEqual(retry["correction"]["fields"],["json[1,14]"])
        self.assertIn("第 14 列",retry["correction"]["hint"])
        f = self.work/"宿主 原始回包.json"
        f.write_text(json.dumps(answer(retry,retry["evidence"][0])),encoding="utf8")
        second = [d,*self.roots,"--reply-file",key,f,"--batch",2]
        self.assertTrue(self.cli("swarm","preflight",*second)["valid"])
        self.cli("swarm","preflight",*second,"--reply-file",key,f,fail=True)
        self.cli("swarm","preflight",d,*self.roots,"--batch",2,"--reply-file",key,d/"run.json",fail=True)
        self.cli("swarm","submit",*second,"--sent",1,"--elapsed-ms",79,"--tokens",10)
        summary = self.cli("swarm","merge",d,*self.roots)["summary"]
        self.assertEqual(summary["accepted"],3)
        self.assertEqual(summary["elapsed_ms"],submitted["elapsed_ms"]+79)
        self.assertEqual(summary["tokens"],31)
        self.assertEqual(summary["batches"][1]["elapsed_source"],"host")
        self.cli("check",d)
        start.write_text("{}",encoding="utf8")
        self.cli("check",d,fail=True)

    def test_static_and_outline(self):
        d = self.scan("设计提纲","full","--strategy","static","--host-slots",5)
        self.assertEqual(read(d/"swarm/plan.json")["tasks"],[])
        self.assertEqual(self.cli("swarm","next",d,*self.roots)["tasks"],[])
        self.assertFalse((d/"swarm/start-000001.json").exists())
        self.cli("check",d)
        script = [sys.executable, "-I","-B", KIT/"skills/code-insight/scripts/evidence.py"]
        draft = subprocess.check_output([*script,"outline",d],timeout=30).decode("utf8")
        self.assertEqual(draft.count("\n## "),8)
        self.assertEqual(draft.count("\n### "),5)
        self.assertIn("erDiagram",draft)
        self.assertFalse((d/"design.md").exists())
        (d/"design.md").write_text(draft,encoding="utf8")
        check = subprocess.run([*script,"check",d],capture_output=True,timeout=30)
        self.assertEqual(check.returncode,1)
        self.assertIn("请完成提纲中所有待填写项",json.loads(check.stdout)["errors"])

    def test_real_round_replay_and_tamper(self):
        d = self.scan("dfx", "--ask", "强制并行评审本次提交的 DFx，并发 5", "--host-slots", 3,
                      "--path", "service/SiteJob.java")
        plan = read(d/"swarm/plan.json")
        self.assertEqual(plan["options"]["concurrency"], 5)
        self.assertEqual(plan["width"], 3)
        self.assertEqual({t["module"] for t in plan["tasks"]}, {"dfx"})
        self.cli("swarm", "next", d, *self.roots, "--role", "worker", fail=True)
        queue = self.cli("swarm", "next", d, *self.roots)
        self.assertEqual(len(queue["tasks"]), 3)
        key = queue["tasks"][0]["task_id"]
        page = self.cli("swarm", "next", d, *self.roots, "--task", key, "--offset", 1, "--limit", 1)
        self.assertEqual(page["tasks"][0]["evidence"], queue["tasks"][0]["evidence"][1:2])
        replies = {t["task_id"]: answer(t, t["evidence"][0]) for t in queue["tasks"]}
        args = ["swarm", "submit", d, *self.roots, "--batch", 1, "--sent", 3]
        self.assertEqual(self.cli(*args, payload=replies)["rejected"], {})
        self.cli(*args, fail=True, payload=replies)
        result = self.cli("swarm", "merge", d, *self.roots)
        self.assertEqual(result["summary"]["dispatched"], 3)
        self.cli("check", d)
        self.cli("swarm", "merge", d, *self.roots, fail=True)
        self.cli("merge", d, "--out", self.work/"copy")
        self.cli("check", self.work/"copy")
        path = d/"swarm/batch-000001.json"
        original = read(path)
        first = next(iter(original["results"].values()))
        first["findings"][0]["evidence"][0]["line"] = 999999
        path.write_text(json.dumps(original), encoding="utf8")
        self.cli("check", d, fail=True)

    def test_invalidated_worktree_and_index(self):
        for flag in ["--worktree", "--staged"]:
            target = self.project/"service/SiteJob.java"
            def change(n):
                target.write_bytes(target.read_bytes()+f"\nclass Extra{n} {{}}\n".encode())
                if flag == "--staged":
                    subprocess.run(["git", "-C", str(self.project), "add", "service/SiteJob.java"], check=True)
            change(1)
            d = self.scan(flag[2:], "dfx", flag)
            self.cli("swarm", "next", d, *self.roots)
            change(2)
            self.cli("swarm", "next", d, *self.roots, fail=True)

    def test_multirepo_scope_and_fallback(self):
        other = self.work/"no git"
        other.mkdir()
        (other/"entry.py").write_text("@app.get('/x')\ndef x(): return 1\n", encoding="utf8")
        self.roots += ["--root", other]
        d = self.scan("multiple", "design", "--scope", "all")
        plan = read(d/"swarm/plan.json")
        self.assertEqual(len(plan["records"]), 2)
        self.assertEqual(plan["selected"], "serial")
        self.assertEqual(plan["options"]["strategy"], "swarm")
        self.assertEqual(self.cli("swarm", "next", d, *self.roots)["dispatch"], "main")
        self.cli("swarm", "next", d, "--root", other, fail=True)
        self.cli("check", d)

    def test_history_and_baselines(self):
        d = self.scan("history", "--ask", "自动解释热点原因", "--host-slots", 3)
        self.assertEqual(read(d/"swarm/plan.json")["options"]["strategy"], "auto")
        self.assertFalse((d/"trace.json").exists())
        rows = self.cli("swarm", "next", d, *self.roots)["tasks"]
        self.assertTrue(rows)
        for r in rows[0]["evidence"]:
            self.assertRegex(r["version"], "^[a-f0-9]{40,64}$")
        d = self.scan("regression", "--ask", "串行评审DFx", "--commit", "audit-removed", "--host-slots", 5)
        plan = read(d/"swarm/plan.json")
        self.assertEqual(plan["selected"], "serial")
        t = self.cli("swarm", "next", d, *self.roots)["tasks"][0]
        self.assertTrue(any(e["side"] == "base" and e["version"] == read(d/"run.json")["base"]
                            for e in t["evidence"]))
        self.cli("check", KIT/"examples/submit")

    def test_link_escape_and_write_boundary(self):
        self.cli("quality", *self.roots, "--out", self.project/"bad", fail=True)
        self.assertFalse((self.project/"bad").exists())
        d = self.scan("coverage", "dfx", "--commit", "HEAD")
        try:
            (d/"swarm/foreign").symlink_to(d/"run.json")
        except OSError:
            self.skipTest("Symlinks unavailable to this account")
        self.cli("check", d, fail=True)

    def test_partial_submission_preserves_valid_siblings(self):
        r = state()
        a, b, c = r.ready()
        event = submit(r, {"0": answer(a), "1": dict(answer(b), repo="R2"),
                           "2": dict(answer(c), unknowns=["token=DO_NOT_PRINT_abc"])})
        self.assertNotIn("DO_NOT_PRINT", json.dumps(event))
        self.assertEqual(event["errors"]["1"], "invalid_reference")
        self.assertEqual([t["task_id"] for t in r.ready()], ["2"])
        t, = r.ready()
        submit(r, {"2": answer(t)})
        self.assertEqual(r.merge()["summary"]["ok"], 2)

    def test_checked_in_native_trial(self):
        trial = KIT / "examples/swarm"
        self.cli("check", trial)
        obj = read(trial/"swarm/merged.json")
        self.assertEqual(obj["summary"]["dispatched"], 3)
        self.assertEqual(obj["summary"]["partial"], 2)
        self.assertFalse(obj["execution_allowed"])
        self.assertEqual(len(obj["findings"]), 3)
