#!/usr/bin/env python3
"""T13. Generate disposable Java + Python sources and measure the design CLI.

python3 -I -B tests/benchmark.py
python3 -I -B tests/benchmark.py --pairs 8 --output smoke.json

There is no Git history, build, test of a business service, model invocation or network I/O.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

HOME = Path(__file__).resolve().parents[1]
RUN = HOME / "run.py"
METHODS = 11


def java_record(i):
    body = [
        "package sample.orders;",
        f"public class OrderRule{i} {{",
        "    private final int accepted = 10;",
        "    private final int deferred = 20;",
    ]
    for j in range(METHODS):
        body.extend([
            f"    public int check{j}(int amount, int count) {{",
            "        if (count <= 0) {",
            "            throw new IllegalArgumentException();",
            "        }",
            f"        int limit = count * {10 + (i*3+j) % 90};",
            "        if (amount > limit) {",
            "            return deferred;",
            "        }",
            "        return accepted;",
            "    }",
        ])
    body.append("}")
    return "\n".join(body)+"\n"


def py_record(i):
    body = [
        f"class InvoiceRule{i}:",
        "    fee = 10",
        "    overhead = 2",
    ]
    for j in range(METHODS):
        body.extend([
            f"    def price_{j}(self, amount, count):",
            "        if count <= 0:",
            "            raise ValueError()",
            f"        threshold = {1 + (i*7+j) % 50}",
            "        unit = self.fee",
            "        if count < threshold:",
            "            unit += self.overhead",
            "        total = amount + unit * count",
            "        return total",
        ])
    return "\n".join(body)+"\n"


def checksum(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load(p):
    return json.loads(p.read_text("utf8"))


def verify(condition, message):
    if not condition:
        raise AssertionError(message)


def generate(src, pairs):
    stats = {}
    for lang, folder, name, ext, builder in (
            ("Java", "orders", "OrderRule", ".java", java_record),
            ("Python", "invoice", "invoice_rule_", ".py", py_record)):
        dest = src/folder
        dest.mkdir(parents=True)
        size = lines = 0
        for index in range(pairs):
            data = builder(index).encode("utf8")
            lines += data.count(b"\n")
            size += len(data)
            (dest/f"{name}{index}{ext}").write_bytes(data)
        stats[lang] = dict(files=pairs, lines=lines, bytes=size)
    return stats


def run(pairs):
    results = []
    with tempfile.TemporaryDirectory(prefix="代码规模 T13 ") as scratch:
        root = Path(scratch)
        src = root/"project"
        sizes = generate(src, pairs)
        files = pairs*2

        def command(label, *args):
            args = [str(a) for a in args]
            argv = [sys.executable, "-I", "-B", str(RUN), *args]
            peak = user = system = None
            begin = time.perf_counter()
            if hasattr(os, "wait4") and sys.platform in ("linux", "darwin"):
                # Per-process rusage avoids cumulative RUSAGE_CHILDREN high water marks.
                with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
                    with subprocess.Popen(argv, cwd=root, stdout=stdout, stderr=stderr) as process:
                        _, status, usage = os.wait4(process.pid, 0)
                        process.returncode = os.waitstatus_to_exitcode(status)
                        code = process.returncode
                    peak = round(usage.ru_maxrss / (1024 if sys.platform == "linux" else 1024**2), 2)
                    user, system = round(usage.ru_utime, 3), round(usage.ru_stime, 3)
                    stdout.seek(0)
                    stderr.seek(0)
                    output, error = stdout.read(), stderr.read()
            else:
                process = subprocess.run(argv, cwd=root, capture_output=True, timeout=900)
                code, output, error = process.returncode, process.stdout, process.stderr
            seconds = round(time.perf_counter()-begin, 3)
            if code:
                raise RuntimeError(label + " 执行失败 " + error.decode("utf8", "replace")[:400])
            results.append(dict(operation=label, arguments=args, seconds=seconds, peak_rss_mib=peak,
                                user_cpu_seconds=user, system_cpu_seconds=system))
            return [json.loads(line) for line in output.splitlines() if line.strip()]

        def design(folder, *args):
            command(folder, "design", "--scope", "all", "--root", "project", "--out", folder, *args)
            module = load(root/folder/"run.json")["modules"]
            status = {k: v["status"] for k, v in module.items()}
            verify(all(v == "skipped" for k, v in status.items() if k != "design"), "意外执行其他任务")
            inv = load(root/folder/"inventory.json")
            verify(not inv["skipped"], "样例解析异常")
            results[-1].update(design=status["design"], indexed=len(inv["files"]), evidence=inv["total"],
                               output_bytes=sum(p.stat().st_size for p in (root/folder).iterdir() if p.is_file()))
            return status["design"], inv

        state, cold = design("cold")
        verify(state == "ran" and len(cold["files"]) == files, "全量文件计数错误")
        verify(cold["total"] > files, "未提取结构证据")
        validated = command("check-cold", "check", "cold")[0]
        verify(validated["status"] == "ok", "全量报告校验失败")
        state, hit = design("reuse", "--reuse", "cold")
        verify(state == "reused" and hit["total"] == cold["total"], "未复用相同输入")
        verify(checksum(root/"cold/evidence.jsonl") == checksum(root/"reuse/evidence.jsonl"), "复用数据有变化")
        first = "invoice/invoice_rule_0.py"
        # One extra decision, in a file created above. No target code is executed.
        with (src/first).open("ab") as f:
            f.write(b"    def rollover(self, value):\n        if value < 0:\n            raise ValueError()\n        return value\n")
        state, updated = design("delta", "--reuse", "reuse")
        verify(state == "ran" and updated["reused_files"] == files-1, "增量解析复用文件数错误")
        verify(updated["total"] > cold["total"], "未提取变更证据")
        results[-1].update(reused_files=updated["reused_files"], recomputed=files-updated["reused_files"])
        diff = {v["path"]: v["sha256"] for v in cold["files"]}
        verify([v["path"] for v in updated["files"] if diff.get(v["path"]) != v["sha256"]] == [first],
               "非预期文件内容变化")
        evidence = "delta/evidence.jsonl"
        limit = 7
        page_a = command("page-first", "page", evidence, "--limit", limit)
        page_b = command("page-next", "page", evidence, "--offset", page_a[-1]["next_offset"], "--limit", limit)
        page_z = command("page-last", "page", evidence, "--offset", updated["total"]-1, "--limit", limit)
        verify(len(page_a) == len(page_b) == limit+1 and page_b[-1]["next_offset"] == limit*2,
               "分页游标错误")
        verify(len(set(e["id"] for e in page_a[:-1]+page_b[:-1])) == limit*2, "分页重复")
        verify(len(page_z) == 2 and not page_z[-1]["has_more"] and page_z[-1]["next_offset"] is None,
               "末页判断错误")
        for module in ("orders", "invoice"):
            state, part = design(module, "--reuse", "delta", "--path", module)
            verify(len(part["files"]) == pairs and state == "ran", "模块范围不符")
        command("merge", "merge", "orders", "invoice", "--out", "combined")
        summary = command("check-merged", "check", "combined")[0]
        verify(summary["reports"] == 2, "合并后未检出两个来源")
        verify(len(load(root/"combined/collection.json")["reports"]) == 2, "合并结果来源清单不一致")
        return dict(test="T13", status="passed", platform=platform.system(), machine=platform.machine(),
                    python=platform.python_version(), sample=sizes, files=files,
                    lines=sum(x["lines"] for x in sizes.values()), methods_per_class=METHODS,
                    command=f"python3 -I -B tests/benchmark.py --pairs {pairs}",
                    conditions="隔离临时目录，重复结构的 Java 与 Python 类。无 Git 历史、外部服务、真实项目、构建和模型。"
                               "预热状态未控制，每项运行一次，耗时含新建进程及文件读写。"
                               "峰值为 wait4 的分析进程 ru_maxrss 换算 MiB，不相加。平台不支持时为 null。",
                    limits="仅验证纯设计模式，复用仍读取输入并核对摘要。增量样本在一份虚构 Python 文件末尾增加 4 行。"
                           "合并验证同一仓库下互不依赖的两个模块。不能外推出复杂仓库、全量 DFx 或模型耗时。",
                    steps=results)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pairs", type=int, default=1100, help="每种语言文件数，至少 1")
    ap.add_argument("--output", type=Path, help="新建 JSON 文件，不覆盖原报告，默认打印到 stdout")
    args = ap.parse_args()
    if args.pairs < 1 or args.output and args.output.exists():
        ap.error("请给正数及未占用的目标文件名。")
    report = run(args.pairs)
    content = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        with args.output.open("x", encoding="utf8") as f:
            f.write(content+"\n")
    else:
        print(content)
