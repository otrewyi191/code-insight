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
from swarm_plan import batches, decide, read
from swarm_protocol import IDENTITY, Review, decode, validate_result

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
