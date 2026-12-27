"""Black-box tests for the two offline tools (Python 3.9+, no dependencies).

Run with: python -B -m unittest discover -s tests -v
SKILLS_DIR may point to the common parent of code-to-design and log-retention.
All generated files and Git history stay inside disposable temporary directories.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

SKILLS = Path(os.environ.get("SKILLS_DIR") or Path(__file__).resolve().parents[1] / "skills").resolve()
ANALYZE = SKILLS / "code-to-design" / "scripts" / "analyze.py"
LOGS = SKILLS / "log-retention" / "scripts" / "scan_logs.py"
CANARY = "DO_NOT_PRINT_f8514a2c23a6"
GIT = shutil.which("git")

JAVA = """
    package example;
    @RestController
    @RequestMapping("/v1")
    class TaskController {
        @PostMapping("/tasks")
        @Transactional
        public String create(@RequestBody Task body) {
            if (body == null) throw new IllegalArgumentException("DO_NOT_PRINT_f8514a2c23a6");
            return service.save(body);
        }
    }
"""
PYTHON = """
    from pathlib import Path
    Path("module_was_executed").touch()
    from fastapi import APIRouter, FastAPI, HTTPException
    from logging.handlers import RotatingFileHandler
    import requests
    app = FastAPI()
    router = APIRouter(prefix="/scores")
    @router.get("/{task_id}")
    async def fetch(task_id, password="DO_NOT_PRINT_f8514a2c23a6"):
        try:
            return requests.get("https://usr:DO_NOT_PRINT_f8514a2c23a6@internal.example/v1/query?token=DO_NOT_PRINT_f8514a2c23a6", timeout=4)
        except TimeoutError:
            raise HTTPException(status_code=504, detail="DO_NOT_PRINT_f8514a2c23a6")
    app.include_router(router, prefix="/api")
    handler = RotatingFileHandler("service.log", maxBytes=10*1024*1024, backupCount=7)
"""
SCHEMA = """
    CREATE TABLE jobs (id BIGINT PRIMARY KEY, state VARCHAR(16) NOT NULL);
    CREATE TABLE scores (
      job_id BIGINT NOT NULL REFERENCES jobs(id),
      score DECIMAL(10, 2)
    );
    CREATE UNIQUE INDEX score_job ON scores(job_id);
"""
LOGBACK = """
    <configuration>
      <appender name="FILE" class="ch.qos.logback.core.rolling.RollingFileAppender">
        <rollingPolicy class="ch.qos.logback.core.rolling.TimeBasedRollingPolicy">
          <fileNamePattern>service.%d{yyyy-MM-dd}.log.gz</fileNamePattern>
          <maxHistory>30</maxHistory><totalSizeCap>3GB</totalSizeCap>
        </rollingPolicy>
      </appender>
    </configuration>
"""


class OfflineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="reverse-design-")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.project = self.work / "mixed project 示例"
        self.project.mkdir()
        self.out = self.work / "reports"
        # Prevent an outer checkout, developer hooks, signing or previous Git
        # environment from affecting results (including when run inside CI).
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CEILING_DIRECTORIES=str(self.work), GIT_TERMINAL_PROMPT="0")

    def put(self, path, body):
        dest = self.project / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
        return dest

    def tool(self, *flags, script=ANALYZE, out=None, fail=False):
        self.assertTrue(script.is_file(), f"Check SKILLS_DIR. Missing {script}")
        cmd = [sys.executable, "-I", "-B", str(script), "--root", str(self.project),
               "--out", str(out or self.out), *flags]
        result = subprocess.run(cmd, cwd=self.project, env=self.env, capture_output=True, timeout=60)
        if fail:
            self.assertNotEqual(result.returncode, 0, "Existing output should be protected")
        else:
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertNotIn(CANARY.encode(), result.stdout + result.stderr)

    def git(self, *args):
        result = subprocess.run([GIT, *args], cwd=self.project, env=self.env, timeout=30,
                                capture_output=True, check=True)
        return result.stdout.decode("utf-8", "replace").strip()

    def load(self, file="inventory.json", out=None):
        return json.loads(((out or self.out) / file).read_text(encoding="utf-8"))

    def rows(self):
        return [json.loads(line) for line in
                (self.out / "evidence.jsonl").read_text(encoding="utf-8").splitlines()]

    def assert_redacted(self):
        for f in self.out.iterdir():
            if f.is_file():
                self.assertNotIn(CANARY.encode(), f.read_bytes(), str(f))
        self.assertFalse((self.project / "module_was_executed").exists())

    def mixed_project(self):
        self.put("java/TaskController.java", JAVA)
        self.put("python/scores.py", PYTHON)
        self.put("resources/logback-spring.xml", LOGBACK)
        self.put("db/V1.sql", SCHEMA)
        self.put("deploy.yaml", "kind: Deployment\nspec:\n  replicas: 2\n")
        self.put("application.properties", "db.password=" + CANARY + "\nclient.timeout=30\n")

    def test_snapshot_java_python_sql_and_dfx(self):
        self.mixed_project()
        before = {f: f.read_bytes() for f in self.project.rglob("*") if f.is_file()}
        self.tool()
        self.assertEqual(before, {f: f.read_bytes() for f in self.project.rglob("*") if f.is_file()})
        inv, rows = self.load(), self.rows()
        self.assertIsNone(inv["context"]["head"])
        self.assertEqual(inv["context"]["scope"], "all")
        self.assertEqual(inv["total"], len(rows))
        self.assertEqual(len(set(r["id"] for r in rows)), len(rows))
        for r in rows:
            self.assertTrue((self.project / r["path"]).is_file())
            self.assertGreaterEqual(r["line"], 1)
        endpoints = {(r["verb"], r["route"]) for r in rows if r["kind"] == "endpoint"}
        self.assertIn(("POST", "/v1/tasks"), endpoints)
        self.assertIn(("GET", "/api/scores/{task_id}"), endpoints)
        self.assertTrue(any(r["kind"] == "external" and r["route"] == "/v1/query" for r in rows))
        self.assertTrue(any(r["kind"] == "relation" and r["owner"] == "scores"
                            and r["target"] == "jobs" for r in rows))
        self.assertTrue(any(r["kind"] == "index" and r["name"] == "score_job" for r in rows))
        self.assertTrue(any(r["kind"] == "exception" and r["name"] == "TimeoutError" for r in rows))
        self.assertTrue(any(r["kind"] == "exception" and r["name"] == "IllegalArgumentException" for r in rows))
        self.assertTrue(any(r["kind"] == "dfx" and r["name"] == "Transactional" for r in rows))
        self.assertTrue(any(r["kind"] == "dfx" and r["path"].endswith(".py") for r in rows))
        draft = (self.out / "design-draft.md").read_text(encoding="utf-8")
        for term in ("逻辑视图", "过程视图", "开发视图", "物理视图", "场景视图", "classDiagram",
                     "sequenceDiagram", "erDiagram", "log-retention.md"):
            self.assertIn(term, draft)
        logs = self.load("log-retention.json")
        self.assertEqual(inv["logs"]["summary"], logs["summary"])
        self.assert_redacted()

    def test_standalone_log_archive_and_no_overwrite(self):
        self.put("logback.xml", LOGBACK)
        self.put("worker.py", PYTHON)
        self.tool(script=LOGS)
        data = self.load("log-retention.json")
        found = {r["kind"]: r["settings"] for r in data["findings"]}
        self.assertEqual(str(found["Logback"]["maxHistory"]), "30")
        self.assertEqual(found["Logback"]["totalSizeCap"], "3GB")
        self.assertEqual(str(found["Python RotatingFileHandler"]["backupCount"]), "7")
        self.assertEqual(str(found["Python RotatingFileHandler"]["maxBytes"]), str(10*1024*1024))
        self.assertTrue((self.out / "log-retention.md").is_file())
        self.assert_redacted()
        self.tool(script=LOGS, fail=True)
        self.assertEqual(data, self.load("log-retention.json"))

    def test_disabled_logs_and_protected_output(self):
        self.put("run.py", PYTHON)
        self.tool("--logs", "off")
        for name in ("log-retention.md", "log-retention.json"):
            self.assertFalse((self.out / name).exists())
        saved = {p: p.read_bytes() for p in self.out.iterdir() if p.is_file()}
        self.tool(fail=True)
        self.assertEqual(saved, {p: p.read_bytes() for p in self.out.iterdir() if p.is_file()})
        self.tool(out=self.project, fail=True)
        self.assert_redacted()

    def test_fallback_when_optional_skill_missing(self):
        self.put("service.py", PYTHON)
        self.tool("--logs", str(self.work / "not-installed"))
        self.assertTrue(self.load()["counts"]["endpoint"])
        self.assertNotIn("summary", self.load()["logs"])
        self.assertFalse((self.out / "log-retention.json").exists())

    def test_parse_failure_sensitive_paths_and_limits(self):
        self.put("invalid.py", "def bad(" + CANARY + ":\n")
        self.put("valid.py", "def run(): pass\n")
        self.put("credentials.json", '{"password":"' + CANARY + '"}')
        self.put(".venv/vendor.py", "def excluded(): pass\n")
        self.put("huge.py", "#" + "a" * (1024*1024))
        self.put("bin.py", "").write_bytes(b"\x00\xff")
        self.tool("--max-mib", "1")
        inv = self.load()
        files = {f["path"] for f in inv["files"]}
        skipped = {s["path"] for s in inv["skipped"]}
        self.assertIn("valid.py", files)
        self.assertTrue({"huge.py", "bin.py", "invalid.py"}.issubset(skipped))
        self.assertTrue({"credentials.json", ".venv/vendor.py"}.isdisjoint(files | skipped))
        self.assert_redacted()

    def test_symlinks_are_not_scanned(self):
        target = self.work / "outside.py"
        target.write_text("def avoid_outside(): pass\n", encoding="utf-8")
        try:
            (self.project / "link.py").symlink_to(target)
            (self.project / "loop").symlink_to(self.project, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable to this account")
        self.tool()
        self.assertEqual(self.load()["files"], [])
        self.assertEqual(self.load("log-retention.json")["summary"]["scanned_files"], 0)

    @unittest.skipUnless(GIT, "Git is not installed")
    def test_git_committed_staged_unstaged_deleted_untracked(self):
        self.git("init", "-q")
        self.git("config", "user.name", "Offline Test")
        self.git("config", "user.email", "offline@example.invalid")
        self.git("config", "core.autocrlf", "false")
        for name in ("committed.py", "unstaged.py", "removed.py", "unchanged.py"):
            self.put(name, "def baseline(): pass")
        self.git("add", ".")
        self.git("commit", "-qm", "fixture base")
        self.git("branch", "-M", "main")
        base = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "feature/demo")
        self.put("committed.py", PYTHON)
        self.git("add", "committed.py")
        self.git("commit", "-qm", "branch change")
        self.put("staged.java", JAVA)
        self.git("add", "staged.java")
        self.put("unstaged.py", "def after(): pass")
        (self.project / "removed.py").unlink()
        self.put("untracked file.py", "def local(): pass")
        self.put("credentials.json", "{}")
        before = self.git("status", "--porcelain")
        self.tool("--scope", "changes", "--base", "main", "--logs", "off")
        inv = self.load()
        ctx = inv["context"]
        self.assertEqual(ctx["merge_base"], base)
        self.assertEqual(ctx["scope"], "changes")
        self.assertEqual(ctx["changes"], {"committed.py": "M", "staged.java": "A",
                                        "unstaged.py": "M", "removed.py": "D",
                                        "untracked file.py": "?"})
        self.assertIn("unchanged.py", {f["path"] for f in inv["files"]})
        self.assertGreaterEqual(inv["focus_counts"]["endpoint"], 2)
        auto = self.work / "auto"
        self.tool("--logs", "off", out=auto)
        self.assertEqual(self.load(out=auto)["context"]["changes"], ctx["changes"])
        self.assertEqual(before, self.git("status", "--porcelain"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
