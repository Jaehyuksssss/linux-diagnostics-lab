#!/usr/bin/env bash
# rehearse.sh - 모의 프로세스로 run-scenario.sh 전 과정을 리허설한다 (시연 연습·스크립트 검증용).
#
# 사용법 (컨테이너 안, source scripts/env.sh && scripts/setup-agent-home.sh 이후):
#   scripts/rehearsal/rehearse.sh leak     before MEMORY_LIMIT=64
#   scripts/rehearsal/rehearse.sh leak     after  MEMORY_LIMIT=256
#   scripts/rehearsal/rehearse.sh cpu      before CPU_MAX_OCCUPY=30
#   scripts/rehearsal/rehearse.sh cpu      after  CPU_MAX_OCCUPY=100
#   scripts/rehearsal/rehearse.sh deadlock before MULTI_THREAD_ENABLE=true
#     다른 터미널: EVIDENCE_DIR=docs/evidence/rehearsal scripts/collect-deadlock-evidence.sh mock-agent-leak-app 5 3
#   scripts/rehearsal/rehearse.sh deadlock after  MULTI_THREAD_ENABLE=false
#
# 결과는 docs/evidence/rehearsal/ 에 남는다(.gitignore). 리포트 증거로 쓰지 않는다.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
MODE="${1:?leak | cpu | deadlock}"
PHASE="${2:?before | after}"
shift 2

case "$MODE" in leak|cpu|deadlock) ;; *) echo "모드는 leak | cpu | deadlock: $MODE" >&2; exit 2 ;; esac

case "$PHASE" in before|after) ;; *) echo "단계는 before | after: $PHASE" >&2; exit 2 ;; esac

export MOCK_MODE="$MODE"
export AGENT_BIN="$HERE/mock-agent-leak-app"
exec "$HERE/../run-scenario.sh" "rehearsal-$MODE-$PHASE" "$@"
