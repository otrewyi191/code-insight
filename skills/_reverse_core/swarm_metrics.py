"""Host-supplied observations only. A duration alone cannot establish overlapping execution."""
from statistics import median


UNKNOWN = "unknown"


def parse_timings(durations, windows):
    out = {}
    for entry in [*durations, *windows]:
        key, *raw = entry
        if key in out:
            raise ValueError("同一任务只能提供一种计时数据，不能重复")
        if not all(n.isascii() and n.isdigit() and len(n) <= 16 for n in raw):
            raise ValueError("任务计时必须是非负整数毫秒")
        times = list(map(int, raw))
        if len(times) == 1:
            out[key] = dict(elapsed_ms=times[0])
        else:
            start, end = times
            out[key] = dict(start_ms=start, end_ms=end, elapsed_ms=end-start)
    return out


def validate_timings(timings, keys, sent, accepted):
    if (type(timings) is not dict or not timings.keys() <= keys
            or len(timings.keys() | accepted) > sent):
        raise ValueError("计时任务须属于本批且不能超过实际派发数")
    for item in timings.values():
        if (type(item) is not dict or set(item) not in ({"elapsed_ms"}, {"elapsed_ms", "start_ms", "end_ms"})
                or not all(type(n) is int and 0 <= n < 10**16 for n in item.values())):
            raise ValueError("单任务计时格式错误")
        if "start_ms" in item and not (item["end_ms"] - item["start_ms"] == item["elapsed_ms"] > 0):
            raise ValueError("任务结束时间必须晚于开始时间，且与耗时一致")


def observed_overlap(windows):
    # Half-open intervals. End before start at equal times, so touching windows do not overlap.
    edges = sorted((item[key], step) for item in windows for key, step in (("start_ms", 1), ("end_ms", -1)))
    active = peak = busy = 0
    previous = edges[0][0]
    for stamp, step in edges:
        if active:
            busy += stamp - previous
        active += step
        peak = max(peak, active)
        previous = stamp
    return peak, busy, edges[-1][0] - edges[0][0]


def enrich(summary, partial=False):
    samples = []
    measured = []
    complete = True
    for batch in summary["batches"]:
        times = list(batch["task_timings"].values())
        samples.extend(t["elapsed_ms"] for t in times)
        duration = batch["elapsed_ms"]
        batch.update(measured_concurrency=UNKNOWN, worker_active_ms=UNKNOWN, outside_worker_ms=UNKNOWN)
        windows = [t for t in times if "start_ms" in t]
        full = len(windows) == batch["sent"]
        if partial:
            batch.update(window_count=len(windows), measured_concurrency_scope=UNKNOWN)
        if not batch["sent"]:
            continue
        if not full:
            complete = False
        if not windows or (not partial and not full):
            continue
        peak, busy, span = observed_overlap(windows)
        batch.update(measured_concurrency=peak, worker_active_ms=busy)
        if partial:
            batch["measured_concurrency_scope"] = "complete" if full else "lower_bound"
        measured.append(peak)
        if full and duration != UNKNOWN and duration >= span:
            batch["outside_worker_ms"] = duration - busy
    if measured and (partial or complete):
        summary["measured_concurrency"] = max(measured)
    if partial:
        summary["window_count"] = sum(b["window_count"] for b in summary["batches"])
        summary["measured_concurrency_scope"] = (("complete" if complete else "lower_bound")
                                                  if measured else UNKNOWN)
    samples.sort()
    n = len(samples)
    distribution = dict(count=n, missing=summary["dispatched"]-n)
    if n:
        distribution.update(min=samples[0], max=samples[-1], median=median(samples),
                            p95=samples[(95*n-1)//100], mean=round(sum(samples)/n, 2), total=sum(samples))
    summary["task_duration_ms"] = distribution
    # Aggregate time includes handoff, retries and any serial batches. Never label this speedup.
    wall = summary["elapsed_ms"]
    consistent = all(b["elapsed_ms"] != UNKNOWN and
                     all(t["elapsed_ms"] <= b["elapsed_ms"] for t in b["task_timings"].values())
                     for b in summary["batches"])
    usable = n and (partial or not distribution["missing"]) and consistent and wall
    summary["worker_to_wall_ratio"] = round(sum(samples)/wall, 3) if usable else UNKNOWN
    if partial:
        summary["worker_to_wall_ratio_scope"] = (("lower_bound" if distribution["missing"] else "complete")
                                                  if usable else UNKNOWN)
