#!/usr/bin/env bash
# 부트 조건을 바이너리 실행 전에 미리 검사한다.
# 하나라도 FAIL 이면 agent-leak-app 은 부트 시퀀스에서 자동 실패한다.
# 사용법: source scripts/env.sh && scripts/preflight.sh
set -uo pipefail

fail=0
ok()   { printf '  [OK]   %s\n' "$1"; }
bad()  { printf '  [FAIL] %s\n' "$1"; fail=1; }
warn() { printf '  [WARN] %s\n' "$1"; }

is_int_in_range() {  # value min max
  case "$1" in ''|*[!0-9]*) return 1 ;; esac
  [ "$1" -ge "$2" ] && [ "$1" -le "$3" ]
}

echo "== 1. 실행 계정"
if [ "$(id -u)" -eq 0 ]; then bad "root 로 실행 중. 일반 사용자로 전환할 것 (예: su - agent)"; else ok "일반 사용자 $(id -un) (uid $(id -u))"; fi

echo "== 2. 환경변수 존재"
for v in AGENT_HOME AGENT_PORT AGENT_UPLOAD_DIR AGENT_KEY_PATH AGENT_LOG_DIR MEMORY_LIMIT CPU_MAX_OCCUPY MULTI_THREAD_ENABLE; do
  if [ -n "${!v:-}" ]; then ok "$v=${!v}"; else bad "$v 미설정"; fi
done

echo "== 3. 값 검증"
[ "${AGENT_PORT:-}" = "15034" ] && ok "AGENT_PORT 는 15034" || bad "AGENT_PORT 는 15034 고정이어야 함"
is_int_in_range "${MEMORY_LIMIT:-}" 50 512   && ok "MEMORY_LIMIT 50~512 범위" || bad "MEMORY_LIMIT 는 50~512 정수(MB)여야 함: '${MEMORY_LIMIT:-}'"
is_int_in_range "${CPU_MAX_OCCUPY:-}" 10 100 && ok "CPU_MAX_OCCUPY 10~100 범위" || bad "CPU_MAX_OCCUPY 는 10~100 정수(%)여야 함: '${CPU_MAX_OCCUPY:-}'"
case "$(printf '%s' "${MULTI_THREAD_ENABLE:-}" | tr 'A-Z' 'a-z')" in
  true|false|1|0|yes|no) ok "MULTI_THREAD_ENABLE 허용 값" ;;
  *) bad "MULTI_THREAD_ENABLE 는 true/false/1/0/yes/no 중 하나: '${MULTI_THREAD_ENABLE:-}'" ;;
esac

echo "== 4. 경로"
[ -d "${AGENT_HOME:-/nonexistent}" ]           && ok "AGENT_HOME 디렉터리 존재"            || bad "AGENT_HOME 디렉터리 없음"
[ -d "${AGENT_UPLOAD_DIR:-/nonexistent}" ]     && ok "AGENT_UPLOAD_DIR 디렉터리 존재"      || bad "AGENT_UPLOAD_DIR 없음 (setup-agent-home.sh 실행)"
[ -e "${AGENT_KEY_PATH:-/nonexistent}" ]       && ok "AGENT_KEY_PATH 경로 존재"            || bad "AGENT_KEY_PATH 없음"
if [ -d "${AGENT_LOG_DIR:-/nonexistent}" ] && [ -w "${AGENT_LOG_DIR}" ]; then ok "AGENT_LOG_DIR 존재 + 쓰기 가능"; else bad "AGENT_LOG_DIR 없거나 쓰기 불가"; fi

KEY_FILE="${AGENT_HOME:-}/api_keys/secret.key"
if [ -f "$KEY_FILE" ]; then
  if printf '%s' "agent_api_key_test" | cmp -s - "$KEY_FILE"; then ok "secret.key 내용 일치 (개행 없음)"; else bad "secret.key 내용이 정확히 'agent_api_key_test' 가 아님 (끝 개행 포함 여부: wc -c 가 18 이어야 함, 현재 $(wc -c <"$KEY_FILE"))"; fi
else
  bad "secret.key 없음: $KEY_FILE"
fi

echo "== 5. 바이너리"
if [ -x "${AGENT_BIN:-/nonexistent}" ]; then
  ok "실행 가능: $AGENT_BIN"
  arch="$(uname -m)"; info="$(file -b "$AGENT_BIN" 2>/dev/null || echo unknown)"
  case "$arch:$info" in
    aarch64:*aarch64*|aarch64:*ARM*|x86_64:*x86-64*) ok "아키텍처 일치 ($arch)" ;;
    aarch64:*x86-64*|x86_64:*aarch64*|x86_64:*ARM*) bad "아키텍처 불일치: 호스트=$arch, 파일='$info' → 다른 바이너리(arm64 ↔ x86) 를 쓸 것" ;;
    *) warn "아키텍처 확인 필요: 호스트=$arch, 파일='$info'" ;;
  esac
else
  bad "AGENT_BIN 이 없거나 실행 권한 없음: ${AGENT_BIN:-미설정} (chmod +x 확인)"
fi

echo "== 6. 네트워크 (0.0.0.0:15034 바인딩 가능?)"
if command -v ss >/dev/null 2>&1; then
  if ss -ltn 2>/dev/null | grep -q ':15034 '; then bad "15034 포트를 이미 다른 프로세스가 사용 중 (ss -ltnp 로 확인)"; else ok "15034 포트 비어 있음"; fi
else
  warn "ss 명령 없음 (iproute2 설치) - 포트 점유 여부 미확인"
fi

echo
if [ "$fail" -eq 0 ]; then echo "PREFLIGHT PASS - 실행해도 된다."; else echo "PREFLIGHT FAIL - 위 FAIL 항목을 고친 뒤 다시 실행."; exit 1; fi
