# Code Insight

[中文说明](README.md) · [Builds](https://github.com/otrewyi191/code-insight/actions/workflows/skills.yml) · [Releases](https://github.com/otrewyi191/code-insight/releases)

Code Insight reads Java and Python source, configuration and local Git history. It produces Chinese design drafts, 4+1 views, change reviews, hotspot rankings, log retention checks and refactoring suggestions. The [site sync review](examples/submit/dfx-review.md) shows how a scheduled task can report success after skipping a download.

## Swarm reviews

Since 2.1.0, the default strategy is `swarm`. A capable host dispatches independent read-only agents in batches of up to five, capped by the host’s declared capacity. The main assistant verifies their evidence and writes one report. Use `--strategy auto` for lightweight work or `--strategy serial` to disable delegation. Use `--strategy static` for machine evidence only. As of 2.2.0, `swarm next --exchange` exports complete task files, `swarm preflight` identifies invalid fields without recording a result, and `swarm submit` can import host-captured JSON directly. From 2.3.0, copy the exported `dispatch_prompt` into each assignment. Workers can cite unique inventory IDs or DFx suffixes using `compact_template`. Forward raw answers with `swarm submit --transcript -`. Add `--task-elapsed ID MS` for durations, or `--task-window ID START_MS END_MS` for measured overlap. Starting with 2.4.0, each compact item has exactly four fields. Optional positions are stored separately in `topics`. Forward one reply per line to isolate malformed JSON. The optional `swarm capture` host callback stores one reply and its observed timing in the private exchange directory. Read-only workers remain the default. Use `--worker-output` only where the host enforces write-once access to the assigned reply file. Incomplete observations yield labeled lower bounds for peak concurrency and worker time relative to wall time. Recoverable reference errors get one retry. Batch time includes handoff unless the host supplies a measurement. Rankings alone need no agent. Without a native tool the main assistant reviews sequentially. Python by itself prepares a plan and never launches an agent. See the [host protocol](docs/swarm.md) and [recorded Codex trial](examples/swarm/dfx-review.md).

Version 2.5.0 keeps the four-field format and groups unambiguous flat items before validating all evidence. Check `repairs` for corrections. A host without callbacks can pass an explicit batch export of final answers via `--host-results`. A text-only host without export or forwarding still requires manual relay. Pass measured windows for every attempt, including rejected answers. Check `untimed_rejections` before submission and `summary.rejected_duration_ms` after merging. Advisory reviews can proceed with incomplete inputs and must disclose the gaps. If none of the upstream results are usable, a prerequisite that failed twice on formatting can receive one final full-template attempt.

## Quick start

Use Python 3.9 or newer (3.12 recommended) and Git for history and diffs. The CLI runs offline with the Python standard library. It does not build or execute the target project. Review the evidence before drawing conclusions about runtime behavior.

Download the ZIP from a successful [workflow run](https://github.com/otrewyi191/code-insight/actions/workflows/skills.yml?query=branch%3Amain) under **Artifacts**, or clone the repository. Work outside the target project. In the directory containing `run.py`, create a synthetic repository and review its latest commit. Both paths should be new. On Windows, use `python` or `py -3` in place of `python3`.

```bash
python3 -I -B examples/site_demo.py "../ci-sample"
python3 -I -B run.py dfx --root "../ci-sample" --commit HEAD --out "../ci-submit"
python3 -I -B run.py check "../ci-submit"
```

Open `../ci-submit/index.md` and follow the evidence in `dfx.md`. Use `run.py --help` for other modes, including `design`, `views`, `quality`, `hotspots`, `advise`, `hot-dfx`, `logs` and `full`. See the [Chinese guide](docs/usage.md) and [report contract](CONTRACT.md).

## Install the skills

Choose the skills directory configured in your assistant. For example, run the following command for Codex.

```bash
python3 -I -B install.py --dest "$HOME/.agents/skills"
```

The installer copies all six skills and their shared runtime. Back up conflicting installations outside the skills directory before upgrading. To install one skill, unpack its archive under `packages/` in the built distribution and run that archive's installer. The standalone design skill and the full dispatcher share the same name.

## Build from a Git checkout

```bash
python3 -B -m unittest discover -s tests -v
python3 -I -B tools/build.py
python3 -I -B tests/verify_packages.py --archive dist/code-insight.zip
```

Every push and pull request runs tests, builds the ZIP and verifies the installed entry points. The versioned ZIP includes all six standalone archives. A tag matching `v` plus [VERSION](skills/_reverse_core/VERSION) publishes the verified package, the stable filename `code-insight.zip` and checksums to GitHub Releases. See [third-party sources and licenses](third_party/README.md).
