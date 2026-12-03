#!/usr/bin/env bash
# agent-leak-app 실행에 필요한 환경변수
#
# 사용법:  cp scripts/env.example.sh scripts/env.sh  →  값 확인  →  source scripts/env.sh
# scripts/env.sh 는 .gitignore 에 올라 있으므로 자유롭게 바꿔도 된다.
#
# 시나리오별로 값을 바꿀 때는 아래 파일을 고치지 말고 run-scenario.sh 의 인자로 덮어쓴다.
#   예) scripts/run-scenario.sh oom-before MEMORY_LIMIT=128

# 바이너리를 풀어 놓은 위치. 저장소의 bin/ 에 두면 커밋되지 않는다 (.gitignore).
export AGENT_BIN="${AGENT_BIN:-$PWD/bin/agent-leak-app}"

# 런타임 홈. setup-agent-home.sh 가 하위 디렉터리를 만든다.
export AGENT_HOME="${AGENT_HOME:-$PWD/agent-home}"
export AGENT_PORT=15034                              # 고정값. 바꾸면 부트 실패
export AGENT_UPLOAD_DIR="$AGENT_HOME/upload_files"   # 디렉터리 존재 필수
export AGENT_KEY_PATH="$AGENT_HOME/api_keys"         # 경로 존재 필수 (secret.key 가 이 안에 있어야 함)
export AGENT_LOG_DIR="$AGENT_HOME/logs"              # 존재 + 쓰기 권한

# 장애 정책 임계치. 범위 밖 값은 부트 실패.
export MEMORY_LIMIT=256          # 정수, 50~512 (MB)
export CPU_MAX_OCCUPY=50         # 정수, 10~100 (%)
export MULTI_THREAD_ENABLE=true  # true/false (1/0, yes/no 허용)
