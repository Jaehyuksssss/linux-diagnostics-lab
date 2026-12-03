#!/usr/bin/env python3
r"""analyze_schedule.py - 로그 타임스탬프로 스케줄링 패턴을 정량화한다 (보너스 과제 보조 도구).

표준 라이브러리만 사용. 로그 한 줄에서 (시각, 스레드/워커 이름, 진행률 또는 완료 여부) 를 뽑아
  * 실행 순서(스레드 전환 시퀀스)와 전환 횟수
  * 스레드별 연속 실행 구간(버스트) 길이의 평균/표준편차  -> 균일하면 타임 슬라이스(RR) 의심
  * 한 작업이 끝나기 전에 다른 작업이 끼어드는지(선점 여부)  -> 끼어들지 않으면 FCFS 의심
  * 스레드별 점유 비율의 편차                             -> 한쪽으로 쏠리면 Priority 의심
를 출력한다. 결론은 사람이 내린다. 이 스크립트는 근거 수치를 만들 뿐이다.

사용법:
  scripts/analyze_schedule.py docs/evidence/scheduling/normal-app.log
  scripts/analyze_schedule.py app.log --ts-re '\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[.,]\d+)\]' --thr-re '\[(Thread-[^\]]+|Worker-[^\]]+)\]'

기본 정규식은 문서 예시 형식 "[2025-12-30 14:00:00.100] [Thread-A] ... (20%)" 에 맞춰져 있다.
실제 바이너리의 로그 형식이 다르면 --ts-re / --thr-re / --done-re 로 맞춘다.
"""
from __future__ import annotations

import argparse
import re
import statistics
import sys
from dataclasses import dataclass
from datetime import datetime

DEFAULT_TS_RE = r"\[(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:[.,]\d+)?)\]"
DEFAULT_THR_RE = r"\[((?:Thread|Worker|worker|thread)[-_ ]?[^\]\s]+)\]"
DEFAULT_PROG_RE = r"\((\d{1,3})%\)"
DEFAULT_DONE_RE = r"(?i)\b(?:100%|completed|finished|done)\b"
TS_FORMATS = ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S,%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S")


@dataclass(frozen=True)
class Event:
    ts: datetime
    thread: str
    progress: int | None
    done: bool


def parse_ts(raw: str) -> datetime | None:
    raw = re.sub(r"([.,]\d{6})\d+$", r"\1", raw)  # strptime 은 소수점 6자리까지만 받는다
    for fmt in TS_FORMATS:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def parse_events(lines: list[str], ts_re: str, thr_re: str, prog_re: str, done_re: str) -> list[Event]:
    ts_pat, thr_pat, prog_pat, done_pat = re.compile(ts_re), re.compile(thr_re), re.compile(prog_re), re.compile(done_re)
    events: list[Event] = []
    for line in lines:
        ts_m, thr_m = ts_pat.search(line), thr_pat.search(line)
        if not ts_m or not thr_m:
            continue
        ts = parse_ts(ts_m.group(1))
        if ts is None:
            continue
        prog_m = prog_pat.search(line)
        progress = int(prog_m.group(1)) if prog_m else None
        events.append(Event(ts, thr_m.group(1), progress, bool(done_pat.search(line)) or progress == 100))
    return events


def bursts(events: list[Event]) -> list[tuple[str, int, float]]:
    """연속으로 같은 스레드가 기록한 구간을 (스레드, 줄 수, 점유 ms) 로 묶는다.

    점유 ms 는 "이 스레드의 첫 기록 ~ 다음 스레드의 첫 기록" 이다. 즉 CPU 를 쥐고 있던 시간(타임 슬라이스)
    에 해당한다. 마지막 버스트는 다음 스레드가 없으므로 자기 마지막 기록까지로 잰다.
    """
    if not events:
        return []
    groups: list[tuple[str, int, datetime]] = []  # (thread, lines, start_ts)
    start, count = events[0], 1
    for prev, cur in zip(events, events[1:]):
        if cur.thread == prev.thread:
            count += 1
            continue
        groups.append((start.thread, count, start.ts))
        start, count = cur, 1
    groups.append((start.thread, count, start.ts))
    ends = [g[2] for g in groups[1:]] + [events[-1].ts]
    return [(t, n, (end - st).total_seconds() * 1000) for (t, n, st), end in zip(groups, ends)]


def preemption_count(events: list[Event]) -> int:
    """어떤 스레드가 작업 완료(done) 전에 다른 스레드에게 자리를 내준 횟수.

    스레드는 작업을 여러 번 할 수 있으므로 '완료' 는 그 시점의 상태일 뿐이다. 완료 직후 다른 스레드로
    넘어가면 선점이 아니고, 완료 뒤 새 작업을 시작했다가 끊기면 선점이다.
    """
    count = 0
    for prev, cur in zip(events, events[1:]):
        if cur.thread != prev.thread and not prev.done:
            count += 1
    return count


def fmt_stats(values: list[float]) -> str:
    if not values:
        return "n/a"
    mean = statistics.mean(values)
    sd = statistics.pstdev(values) if len(values) > 1 else 0.0
    cv = (sd / mean * 100) if mean else 0.0
    return f"mean={mean:.1f} sd={sd:.1f} cv={cv:.0f}% min={min(values):.1f} max={max(values):.1f}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logfile")
    ap.add_argument("--ts-re", default=DEFAULT_TS_RE)
    ap.add_argument("--thr-re", default=DEFAULT_THR_RE)
    ap.add_argument("--prog-re", default=DEFAULT_PROG_RE)
    ap.add_argument("--done-re", default=DEFAULT_DONE_RE)
    ap.add_argument("--max-seq", type=int, default=60, help="출력할 전환 시퀀스 최대 길이")
    args = ap.parse_args()

    try:
        with open(args.logfile, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as e:
        print(f"로그를 열 수 없음: {e}", file=sys.stderr)
        return 1

    for name, pat in (("--ts-re", args.ts_re), ("--thr-re", args.thr_re), ("--prog-re", args.prog_re)):
        if re.compile(pat).groups < 1:
            print(f"{name} 에는 괄호 캡처 그룹이 하나 있어야 한다: {pat}", file=sys.stderr)
            return 2
    events = parse_events(lines, args.ts_re, args.thr_re, args.prog_re, args.done_re)
    if len(events) < 2:
        print("스레드 이벤트를 2개 이상 찾지 못했다. --ts-re / --thr-re 가 로그 형식과 맞는지 확인할 것.", file=sys.stderr)
        print("예시 줄:", next((l for l in lines if l.strip()), "(빈 파일)"), file=sys.stderr)
        return 1

    threads = sorted({e.thread for e in events})
    b = bursts(events)
    switches = len(b) - 1
    seq = [t for t, _, _ in b]
    span_ms = (events[-1].ts - events[0].ts).total_seconds() * 1000
    per_thread_lines = {t: sum(1 for e in events if e.thread == t) for t in threads}
    per_thread_burst_lines = {t: [n for th, n, _ in b if th == t] for t in threads}
    preempt = preemption_count(events)
    gaps_ms = [(cur.ts - prev.ts).total_seconds() * 1000 for prev, cur in zip(events, events[1:])]
    switch_gaps_ms = [(cur.ts - prev.ts).total_seconds() * 1000 for prev, cur in zip(events, events[1:]) if cur.thread != prev.thread]

    print(f"파일: {args.logfile}")
    print(f"이벤트 {len(events)}줄, 스레드 {len(threads)}개 {threads}, 관측 구간 {span_ms/1000:.2f}s")
    print()
    print("[1] 전환 시퀀스 (연속 구간을 한 토큰으로 압축)")
    shown = seq[: args.max_seq]
    print("   " + " > ".join(shown) + (" > ..." if len(seq) > args.max_seq else ""))
    print(f"   스레드 전환 {switches}회, 완료 전 전환(선점 의심) {preempt}회")
    print()
    full = b[:-1] if len(b) > 1 else b  # 마지막 버스트는 후속 스레드가 없어 잘린 값이므로 ms 통계에서 뺀다
    full_ms = {t: [ms for th, _, ms in full if th == t] for t in threads}
    print("[2] 연속 실행 구간(버스트) 길이  (마지막 버스트 제외)")
    print(f"   전체(ms)   : {fmt_stats([ms for _, _, ms in full])}")
    print(f"   전체(줄 수): {fmt_stats([float(n) for _, n, _ in full])}")
    for t in threads:
        print(f"   {t:<12} ms : {fmt_stats(full_ms[t])}")
    print("   -> cv 가 작고(대략 30% 미만) 모든 스레드가 비슷하면 고정 타임 슬라이스(Round-Robin) 와 부합")
    print()
    print("[3] 스레드별 점유 (로그 줄 수 비율)")
    total = sum(per_thread_lines.values())
    for t in threads:
        n = per_thread_lines[t]
        print(f"   {t:<12} {n:5d}줄  {n/total*100:5.1f}%  버스트 {len(per_thread_burst_lines[t])}회")
    shares = [per_thread_lines[t] / total for t in threads]
    print(f"   점유 비율 표준편차 {statistics.pstdev(shares)*100:.1f}%p  -> 크면 특정 스레드 우대(Priority) 의심")
    print()
    print("[4] 이벤트 간 간격(ms)")
    print(f"   전체      : {fmt_stats(gaps_ms)}")
    print(f"   전환 시점 : {fmt_stats(switch_gaps_ms)}")
    print()
    print("[5] 판독 힌트")
    if preempt == 0:
        print("   - 완료 전 전환이 0회: 먼저 온 작업을 끝까지 처리 -> FCFS 가능성. (스레드가 1개뿐이면 판단 보류)")
    else:
        print(f"   - 완료 전 전환 {preempt}회: 선점형. 순서가 순환(A>B>C>A...)하고 버스트가 균일하면 RR, 특정 스레드가 자주/길게 잡으면 Priority.")
    if len(threads) > 1 and len(seq) >= 2 * len(threads):
        window = seq[: len(threads)]
        periodic = all(seq[i] == window[i % len(threads)] for i in range(len(seq)))
        print(f"   - 전환 순서가 {'정확히 주기적' if periodic else '주기적이지 않음'} (첫 창: {' > '.join(window)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
