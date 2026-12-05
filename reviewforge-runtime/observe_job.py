"""Observe a prepared job locally and atomically refresh its overnight report."""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def observe(job, hours):
    manifest = read(job / "job.json")
    scope = Path(manifest["scope_directory"])
    started = time.time()
    report = job / f"overnight-{int(started)}-{os.getpid()}.json"
    baseline = None
    while True:
        now = time.time()
        row = {"scope": manifest["scope_binding"], "monitor_pid": os.getpid(),
               "started_utc": datetime.fromtimestamp(started, timezone.utc).isoformat(),
               "observed_utc": datetime.fromtimestamp(now, timezone.utc).isoformat(),
               "monitor_elapsed_seconds": round(now - started),
               "monitor_finished": now >= started + hours * 3600}
        try:
            state = read(scope / "autonomous_state.json")
            usage = state.get("observed_token_usage")
            if baseline is None:
                baseline = usage
            row.update(scientific_status=state["status"], unresolved=state.get("unresolved"),
                       cumulative_usage=usage, usage_at_monitor_start=baseline)
            runs = list((job / "standalone_runs").glob("*/status.json"))
            if runs:
                latest = max(runs, key=lambda path: path.stat().st_mtime)
                row["worker_checkpoint"] = str(latest)
                row["worker_status"] = read(latest).get("status")
            if state["status"] == "model_review_passed":
                from standalone_launcher import plan
                result = plan(job)
                row["delivery_status"] = result["status"]
                if result["status"] == "COMPLETED":
                    row["verified_outputs"] = result["outputs"]
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            row["inspection_error"] = type(exc).__name__
        temp = report.with_suffix(".tmp")
        temp.write_text(json.dumps(row, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, report)
        if row["monitor_finished"]:
            break
        time.sleep(min(60, max(0, started + hours * 3600 - time.time())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job", type=Path)
    parser.add_argument("--hours", type=float, default=8)
    args = parser.parse_args()
    observe(args.job.resolve(), args.hours)
