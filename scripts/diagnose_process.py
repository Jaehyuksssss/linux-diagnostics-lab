#!/usr/bin/env python3
"""Record a bounded, read-only observation of a Linux process."""

import argparse
import csv
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time


PROC = Path("/proc")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def read_stat(path):
    raw = path.read_text(encoding="utf-8", errors="replace")
    # comm can contain spaces and parentheses. Numeric fields follow the last ')'.
    fields = raw.rpartition(")")[2].split()
    return {
        "state": fields[0],
        "cpu_ticks": int(fields[11]) + int(fields[12]),
        "threads": int(fields[17]),
        "start_ticks": int(fields[19]),
        "rss_pages": int(fields[21]),
    }


def observe(path, pid, count, interval, output, clock_ticks, page_size):
    first = read_stat(path)
    if first["state"] == "Z":
        raise ValueError("process is already a zombie")
    output.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=f"pid-{pid}-", dir=output))
    started = utc_now()
    start_time = time.monotonic()
    previous_time = previous = None
    recorded = 0
    peak_rss = peak_cpu = None
    status = "completed"
    detail = None
    print(f"Recording to {run}", flush=True)

    columns = ("timestamp_utc", "elapsed_s", "state", "cpu_pct_one_core", "rss_mib", "threads")
    with (run / "samples.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        try:
            for index in range(count):
                if index:
                    time.sleep(max(0, start_time + index * interval - time.monotonic()))
                current = read_stat(path) if index else first
                if current["start_ticks"] != first["start_ticks"]:
                    status = "pid_reused"
                    break
                if current["state"] == "Z":
                    status = "process_exited"
                    break
                now = time.monotonic()
                rss = current["rss_pages"] * page_size / (1024 * 1024)
                cpu = None
                if previous is not None and now > previous_time:
                    cpu = round(100 * (current["cpu_ticks"] - previous["cpu_ticks"]) /
                                (clock_ticks * (now - previous_time)), 2)
                    peak_cpu = cpu if peak_cpu is None else max(peak_cpu, cpu)
                rss = round(rss, 3)
                peak_rss = rss if peak_rss is None else max(peak_rss, rss)
                writer.writerow((utc_now(), round(now - start_time, 3), current["state"],
                                 cpu, rss, current["threads"]))
                stream.flush()
                previous_time, previous = now, current
                recorded += 1
        except FileNotFoundError:
            status = "process_exited"
        except KeyboardInterrupt:
            status = "interrupted"
        except (OSError, ValueError, IndexError) as exc:
            status = "sampling_error"
            detail = str(exc)

    summary = {
        "pid": pid,
        "process_start_ticks": first["start_ticks"],
        "started_utc": started,
        "finished_utc": utc_now(),
        "interval_seconds": interval,
        "samples_requested": count,
        "samples_recorded": recorded,
        "status": status,
        "peak_rss_mib": peak_rss,
        "peak_cpu_pct_one_core": peak_cpu,
    }
    if detail:
        summary["error"] = detail
    (run / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{status}: {recorded}/{count} samples")
    return 1 if status == "sampling_error" else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid", type=int, help="process ID in the current PID namespace")
    parser.add_argument("-n", "--samples", type=int, default=10)
    parser.add_argument("-i", "--interval", type=float, default=2, help="seconds between samples")
    parser.add_argument("-o", "--output", type=Path, default=Path("diagnostics"))
    args = parser.parse_args()
    if args.pid < 1 or not 1 <= args.samples <= 3600:
        parser.error("PID must be positive and --samples must be 1–3600")
    if not math.isfinite(args.interval) or not 0.2 <= args.interval <= 60:
        parser.error("--interval must be 0.2–60 seconds")
    if sys.platform != "linux" or not PROC.is_dir():
        parser.error("Linux with /proc is required")
    try:
        return observe(PROC / str(args.pid) / "stat", args.pid, args.samples,
                       args.interval, args.output, os.sysconf("SC_CLK_TCK"),
                       os.sysconf("SC_PAGE_SIZE"))
    except FileNotFoundError as exc:
        print(f"Path unavailable: {exc.filename}", file=sys.stderr)
    except (OSError, ValueError, IndexError) as exc:
        print(f"Cannot collect process metrics: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
