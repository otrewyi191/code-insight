"""Build the full distribution and its six self-contained skills from a Git checkout."""
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
TEMPLATES = ROOT / "tools/templates"
INPUTS = (
    "run.py", "install.py", "README.md", "README.en.md", "CHANGELOG.md",
    "CONTRACT.md", "TEST-REPORT.md", "skills", "examples", "docs", "tests", "third_party",
)
HISTORY = ("clones.py", "evolution.py", "history.py", "methods.py", "quality.py")
# The design-only variant retains the main skill's name, but has its own instructions.
# Values are (default mode, first report to read, dependencies from code-health).
SKILLS = {
    "code-insight": ("design", "design-draft.md", ()),
    "code-health": ("quality", "code-health.md", ()),
    "hotspot-analysis": ("hotspots", "hotspots.md", HISTORY),
    "refactor-advisor": ("advise", "refactor-plan.md",
                         HISTORY + ("coupling.py", "opportunities.py", "priority.json")),
    "dfx-review": ("dfx", "dfx.json", HISTORY),
    "log-retention": ("logs", "log-retention.md", ()),
}


def sources():
    # Include edits to tracked files, never a developer's untracked reports or caches.
    paths = subprocess.check_output(["git", "ls-files", "-z", "--", *INPUTS], cwd=ROOT)
    files = {}
    for name in paths.decode("utf-8").split("\0"):
        if not name:
            continue
        path = ROOT / name
        if (path.is_symlink() or not path.is_file() or path.resolve() != path.absolute()
                or "__pycache__" in path.parts or path.suffix in {".pyc", ".zip"}):
            raise ValueError(f"Unexpected distribution input: {name}")
        files[name] = path.read_bytes()
    return files


def check_skill(name, files):
    prefix = f"skills/{name}/"
    text = files[prefix + "SKILL.md"].decode("utf-8")
    front = text.split("---\n", 2)
    if len(front) != 3 or front[0] or not front[2].strip():
        raise ValueError(f"Invalid SKILL.md for {name}")
    if (f"name: {name}" not in front[1].splitlines()
            or not re.search(r"^description: \S.{0,1023}$", front[1], re.MULTILINE)):
        raise ValueError(f"Check name and description for {name}")
    for entry in ("scripts/run.py", "agents/openai.yaml"):
        if not files.get(prefix + entry):
            raise ValueError(f"Missing {prefix}{entry}")


def manifest(files):
    return "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                   for name, data in sorted(files.items())).encode("utf-8")


def archive(folder, files):
    # Stable order, timestamp, permissions and path separators across checkouts.
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as z:
        for name, data in sorted({**files, "SHA256SUMS.txt": manifest(files)}.items()):
            info = zipfile.ZipInfo(f"{folder}/{name}")
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return output.getvalue()


def standalone(files, name, version):
    mode, report, dependencies = SKILLS[name]
    prefix = f"skills/{name}/"
    core = prefix + "scripts/_reverse_core/"
    result = {k: v for k, v in files.items() if k.startswith(prefix) or
              k in {"VERSION", "run.py", "install.py", "examples/site_demo.py",
                    "third_party/sources.json", "third_party/README.md"} or
              (k.startswith("third_party/") and k.endswith("/LICENSE.txt"))}
    for k, data in files.items():
        if k.startswith("skills/_reverse_core/"):
            result[core + k.removeprefix("skills/_reverse_core/")] = data
    for filename in dependencies:
        source = "code-health/scripts/" + filename
        result[core + "deps/" + source] = files["skills/" + source]
    if name == "code-insight":
        result[prefix + "SKILL.md"] = (TEMPLATES / "design.md").read_bytes()
        result[prefix + "agents/openai.yaml"] = (TEMPLATES / "design.yaml").read_bytes()
    readme = (TEMPLATES / "standalone.md").read_text(encoding="utf-8")
    result["README.md"] = readme.format(version=version, skill=name, mode=mode, report=report).encode()
    result["third_party/README.md"] = (
        "> 本专项只附许可和来源清单，快照路径以完整包为准。\n\n".encode()
        + files["third_party/README.md"]
    )
    check_skill(name, result)
    return result


def build():
    files = sources()
    files["VERSION"] = files["skills/_reverse_core/VERSION"]
    version = files["VERSION"].decode("ascii").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("VERSION must contain X.Y.Z")
    skills = {k.split("/")[1] for k in files if k.startswith("skills/") and k.endswith("/SKILL.md")}
    if skills != SKILLS.keys():
        raise ValueError(f"Skill list differs from packaging configuration: {sorted(skills)}")
    for src in json.loads(files["third_party/sources.json"]):
        if src.get("snapshot"):
            data = files["third_party/" + src["snapshot"]]
            if hashlib.sha256(data).hexdigest() != src["sha256"]:
                raise ValueError(f"Changed third-party snapshot: {src['snapshot']}")
    for skill in SKILLS:
        check_skill(skill, files)
        package = "code-insight-design" if skill == "code-insight" else skill
        folder = f"{package}-{version}"
        files[f"packages/{folder}.zip"] = archive(folder, standalone(files, skill, version))

    folder = f"code-insight-{version}"
    package = archive(folder, files)
    outputs = {folder + ".zip": package, "code-insight.zip": package}
    outputs.update({k: v for k, v in files.items() if k.startswith("packages/")})
    (DIST / "packages").mkdir(exist_ok=True, parents=True)
    for name, data in outputs.items():
        (DIST / name).write_bytes(data)
    checksums = manifest(outputs)
    (DIST / "SHA256SUMS.txt").write_bytes(checksums)
    print(checksums.decode(), end="")


if __name__ == "__main__":
    build()
