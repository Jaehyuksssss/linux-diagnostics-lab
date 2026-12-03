#!/usr/bin/env bash
# monitor.sh - 특정 프로세스의 CPU/MEM 을 주기적으로 기록하는 관제 스크립트.
#
# 제공 데이터(agent-app-leak.zip)에 monitor.sh 가 들어 있으면 그것을 우선 사용한다.
# 이 파일은 없을 때를 대비한 대체본이며, 예시와 같은 한 줄 형식을 따른다:
#   [YYYY-MM-DD HH:MM:SS] PROCESS:<name> CPU:<x>% MEM:<y>% DISK:<avail> FIREWALL:<state>
# 여기에 MEMORY_LIMIT(MB) 와 직접 비교할 수 있도록 RSS(MB) 와 스레드 수(THR), 상태(STAT) 를 덧붙인다.
#
# 사용법:
#   scripts/monitor.sh <프로세스이름|PID> [간격초=5] [출력파일=docs/evidence/monitor-<시각>.log]
#   예) scripts/monitor.sh agent-leak-app 5 docs/evidence/oom/monitor-before.log
#
# 프로세스가 사라지면 "PROCESS NOT FOUND" 를 3회 기록한 뒤 종료한다. Ctrl-C 로 언제든 중단.
set -uo pipefail
export LC_ALL=C

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"

TARGET="${1:?프로세스 이름 또는 PID 를 넘길 것}"
INTERVAL="${2:-5}"
OUT="${3:-$ROOT/docs/evidence/monitor-$(date +%Y%m%d-%H%M%S).log}"
MISS_LIMIT=3

mkdir -p "$(dirname "$OUT")"

# shellcheck source=scripts/lib-findpid.sh
. "$HERE/lib-findpid.sh"
find_pid() { find_pid_by_name_or_pid "$TARGET"; }

firewall_state() {
  local st=""
  if command -v ufw >/dev/null 2>&1; then
    st="$(ufw status 2>/dev/null | awk 'NR==1{print tolower($2)}')"; echo "${st:-unknown}"
  elif command -v firewall-cmd >/dev/null 2>&1; then
    st="$(firewall-cmd --state 2>/dev/null | tr ' ' '_')"; echo "${st:-unknown}"
  else
    echo "n/a"
  fi
}

disk_avail() { df -h / 2>/dev/null | awk 'NR==2{print $4}'; }

echo "# monitor start $(date '+%F %T') target=$TARGET interval=${INTERVAL}s host=$(hostname) cores=$(nproc 2>/dev/null || echo ?)" | tee -a "$OUT"
echo "# MEMORY_LIMIT=${MEMORY_LIMIT:-?} CPU_MAX_OCCUPY=${CPU_MAX_OCCUPY:-?} MULTI_THREAD_ENABLE=${MULTI_THREAD_ENABLE:-?}" | tee -a "$OUT"
echo "# CPU 는 top 기준 코어 1개=100% (멀티스레드면 100% 초과 가능). NA = 그 순간 top 이 값을 못 읽음(종료 직전 등). MEM 은 전체 메모리 대비 %" | tee -a "$OUT"

miss=0
FW="$(firewall_state)"
while :; do
  ts="$(date '+%Y-%m-%d %H:%M:%S')"
  pid="$(find_pid)"
  if [ -z "$pid" ]; then
    miss=$((miss+1))
    echo "[$ts] PROCESS:$TARGET NOT FOUND ($miss/$MISS_LIMIT)" | tee -a "$OUT"
    [ "$miss" -ge "$MISS_LIMIT" ] && { echo "# monitor end $(date '+%F %T') (process gone)" | tee -a "$OUT"; exit 0; }
    sleep "$INTERVAL"; continue
  fi
  miss=0
  # ps 의 %cpu 는 프로세스 생애 평균이므로 순간치는 top 으로 읽는다 (top 이 없으면 ps 로 대체).
  # top 두 번째 프레임의 %CPU (1초 순간치). 첫 프레임은 생애 평균이라 버린다.
  cpu="$(top -b -n 2 -d 1 -p "$pid" 2>/dev/null | awk -v p="$pid" '/^top -/{f++} f==2 && $1==p{v=$9} END{if (v=="") print "NA"; else print v}')"
  ts="$(date '+%Y-%m-%d %H:%M:%S')"   # top 이 1초 걸리므로 시각은 샘플 직후로 다시 찍는다
  line="$(ps -o %mem=,rss=,nlwp=,stat=,comm= -p "$pid" 2>/dev/null | awk '{printf "%s %.1f %s %s %s", $1, $2/1024, $3, $4, $5}')"
  if [ -z "$line" ]; then  # pgrep 과 ps 사이에 프로세스가 사라진 경우
    echo "[$ts] PROCESS:$TARGET PID:$pid EXITED (ps 조회 시점에 이미 종료)" | tee -a "$OUT"; sleep "$INTERVAL"; continue
  fi
  read -r mem rss thr stat comm <<<"$line"
  echo "[$ts] PROCESS:${comm:-$TARGET} PID:$pid CPU:${cpu}% MEM:${mem}% RSS:${rss}MB THR:${thr} STAT:${stat} DISK:$(disk_avail) FIREWALL:$FW" | tee -a "$OUT"
  sleep "$INTERVAL"
done
