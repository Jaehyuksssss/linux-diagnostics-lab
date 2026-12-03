#!/usr/bin/env bash
# collect-deadlock-evidence.sh - "살아 있지만 멈춘" 프로세스의 증거를 표준 도구로만 모은다.
# 데드락 관찰 항목: PID 존재, CPU/MEM 정체, 마지막 로그, 스레드/락 대기 추론 근거.
#
# 사용법: scripts/collect-deadlock-evidence.sh [프로세스이름|PID=agent-leak-app] [샘플간격초=10] [샘플수=3]
# 결과:   docs/evidence/deadlock/evidence-<시각>.txt  (리포트에 그대로 발췌한다)
#
# 정체 여부는 한 장면으로는 증명되지 않으므로 샘플마다 RSS, 컨텍스트 스위치 합계, 스레드별 CPU 시간을
# 다시 읽어 "샘플 사이에 얼마나 변했는가" 를 함께 찍는다.
# 바이너리 내부를 보는 도구(디컴파일러, strings 등)는 쓰지 않는다. /proc 와 ps/top 만 사용한다.
set -uo pipefail
export LC_ALL=C

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
TARGET="${1:-agent-leak-app}"
GAP="${2:-10}"
N="${3:-3}"
OUT="${EVIDENCE_DIR:-$ROOT/docs/evidence/deadlock}/evidence-$(date +%Y%m%d-%H%M%S).txt"   # 리허설은 EVIDENCE_DIR=docs/evidence/rehearsal
mkdir -p "$(dirname "$OUT")"
CLK_TCK="$(getconf CLK_TCK 2>/dev/null || echo 100)"

# shellcheck source=scripts/lib-findpid.sh
. "$HERE/lib-findpid.sh"
PID="$(find_pid_by_name_or_pid "$TARGET")" || { echo "프로세스 '$TARGET' 를 찾지 못함 (이름 대신 PID 를 넘겨도 된다)"; exit 1; }

section() { printf '\n===== %s  (%s) =====\n' "$1" "$(date '+%F %T')"; }

# /proc/<pid>/task/<tid>/stat 에서 상태(3번째 필드)와 utime+stime(14,15) 을 뽑는다. comm 에 공백이 있어도 안전하게.
task_fields() {  # $1 = stat 파일  → "state cputicks"
  sed 's/^.*) //' "$1" 2>/dev/null | awk '{print $1, $12+$13}'
}
sum_ctxt() {  # 프로세스 전체(모든 스레드)의 컨텍스트 스위치 합
  cat /proc/"$PID"/task/*/status 2>/dev/null | awk '/ctxt_switches/{s+=$2} END{print s+0}'
}

declare -A PREV_TICKS
{
  section "1. PID 존재 (ps -ef | grep)"
  ps -ef | grep -- "$TARGET" | grep -v -E 'grep|collect-deadlock-evidence'
  echo "--- 대상 프로세스 한 줄 (ps -o)"
  ps -o pid,ppid,stat,etime,nlwp,rss,args -p "$PID"

  section "2. 프로세스 트리 (pstree -p)"
  pstree -p "$PID" 2>/dev/null || echo "(pstree 없음: apt install psmisc)"

  for i in $(seq 1 "$N"); do
    section "3-$i. 정체 지표 - 샘플 $i/$N (${GAP}s 간격)"
    grep -E '^(Name|State|Threads|VmRSS|VmSize)' "/proc/$PID/status"
    echo "ctxt_switches(all threads): $(sum_ctxt)"
    echo
    echo "  스레드별 상태 / 커널 대기 지점 / CPU 시간.  STAT: R=실행중 S=대기 D=디스크대기.  wchan 0 = 커널이 심볼을 숨김(대기 안 함이 아님)"
    printf '  %-8s %-6s %-26s %-12s %s\n' "tid" "state" "wchan" "cpu_ticks" "cpu_since_prev(s)"
    for t in /proc/"$PID"/task/*; do
      tid="${t##*/}"
      read -r st ticks <<<"$(task_fields "$t/stat")"
      prev="${PREV_TICKS[$tid]:-}"
      delta="-"; [ -n "$prev" ] && delta="$(awk -v a="$ticks" -v b="$prev" -v hz="$CLK_TCK" 'BEGIN{printf "%.2f", (a-b)/hz}')"
      PREV_TICKS[$tid]="$ticks"
      printf '  %-8s %-6s %-26s %-12s %s\n' "$tid" "$st" "$(cat "$t/wchan" 2>/dev/null)" "$ticks" "$delta"
    done
    echo "  (cpu_since_prev 가 모든 스레드에서 0.00 에 가까우면 샘플 사이에 CPU 를 전혀 쓰지 않은 것)"
    echo
    echo "--- ps -L (pcpu 는 스레드 생애 평균이므로 '현재' 가 아님. 위 cpu_since_prev 를 본다)"
    ps -L -o pid=,lwp=,psr=,stat=,wchan:24=,comm= -p "$PID" | sed 's/^/  /'
    echo
    echo "--- top -H 두 번째 프레임 (1초 간격 순간치)"
    top -H -b -n 2 -d 1 -p "$PID" 2>/dev/null | awk '/^top -/{f++} f==2' | sed -n '1,5p;/^ *PID/,$p' | head -40
    [ "$i" -lt "$N" ] && sleep "$GAP"
  done

  section "4. 로그 파일 마지막 기록 + 수정 시각 정체 여부"
  if [ -n "${AGENT_LOG_DIR:-}" ] && [ -d "$AGENT_LOG_DIR" ]; then
    for f in "$AGENT_LOG_DIR"/*; do
      [ -f "$f" ] || continue
      echo "--- $f  (mtime: $(date -r "$f" '+%F %T'), now: $(date '+%F %T'))"
      tail -n 20 "$f"
    done
  else
    echo "(AGENT_LOG_DIR 미설정 또는 없음 - run-scenario.sh 의 *-app.log 마지막 20줄을 직접 첨부할 것)"
  fi

  section "5. 네트워크 소켓 (리슨 중인지)"
  ss -ltnp 2>/dev/null | grep -E 'State|15034' || echo "(ss 없음)"

  section "해석 가이드"
  cat <<'GUIDE'
  - PID 가 있고 State 가 S(sleeping) 인데 샘플 사이에 모든 스레드의 cpu_since_prev 가 0 에 가깝고, VmRSS 와
    ctxt_switches 합계가 거의 변하지 않으며, 로그 mtime 이 멈춰 있으면 "살아 있지만 진행이 없는" 상태다.
  - wchan 이 futex_* (futex_wait_queue, futex_do_wait 등) 면 사용자 공간 락(mutex/lock) 을 기다리는 중이다.
    둘 이상의 워커 스레드가 동시에 그 상태이고 마지막 로그가 서로 다른 자원을 "WAITING"/"BLOCKED" 하고 있다면 순환 대기로 추론한다.
  - 무한 루프(라이브락/버그)라면 R 상태에 cpu_since_prev 가 계속 늘어난다. 그건 데드락이 아니다.
GUIDE
} | tee "$OUT"

echo
echo "저장됨: $OUT"
