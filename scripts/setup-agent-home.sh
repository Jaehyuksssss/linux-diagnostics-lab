#!/usr/bin/env bash
# AGENT_HOME 아래 필수 디렉터리와 secret.key 를 만든다. 여러 번 실행해도 안전하다.
# 사용법: source scripts/env.sh && scripts/setup-agent-home.sh
set -euo pipefail

: "${AGENT_HOME:?AGENT_HOME 이 비어 있다. 먼저 'source scripts/env.sh' 를 실행할 것}"

SECRET_VALUE="agent_api_key_test"   # 호환용 테스트 값

mkdir -p "$AGENT_HOME/upload_files" "$AGENT_HOME/api_keys" "${AGENT_LOG_DIR:-$AGENT_HOME/logs}"
chmod 700 "$AGENT_HOME/api_keys"

KEY_FILE="$AGENT_HOME/api_keys/secret.key"
if ! printf '%s' "$SECRET_VALUE" | cmp -s - "$KEY_FILE" 2>/dev/null; then   # 바이트 단위 비교 (끝 개행도 불일치로 본다)
  # 줄바꿈 없이 정확히 값만 쓴다. 바이너리가 trim 을 하지 않을 수 있다.
  printf '%s' "$SECRET_VALUE" > "$KEY_FILE"
  chmod 600 "$KEY_FILE"
  echo "secret.key 작성: $KEY_FILE"
else
  echo "secret.key 이미 올바름: $KEY_FILE"
fi

echo "AGENT_HOME 준비 완료: $AGENT_HOME"
find "$AGENT_HOME" -maxdepth 2 | sort
