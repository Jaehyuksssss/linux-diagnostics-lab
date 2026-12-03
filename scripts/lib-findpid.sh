#!/usr/bin/env bash
# lib-findpid.sh - 이름 또는 PID 로 대상 프로세스 PID 하나를 찾는다. 다른 스크립트가 source 해서 쓴다.
#
# "pgrep -f 이름" 만 쓰면 그 이름을 인자로 가진 셸/grep/tail 까지 잡힌다. 그래서
#   1) 명령줄의 첫 토큰(argv[0]) 또는 둘째 토큰(인터프리터 + 스크립트)의 basename 이 정확히 그 이름인 것만 후보로 삼고
#   2) 후보 중 comm 이 셸/페이저/필터인 것은 버린 뒤
#   3) pgrep -o 로 가장 오래 전에 시작한 것을 고른다.
find_pid_by_name_or_pid() {  # $1 = 이름 또는 PID
  local target="$1" pid comm esc
  case "$target" in
    ''|*[!0-9]*) ;;
    *)
      [ -r "/proc/$target/stat" ] || return 1
      [ "$(sed 's/^.*) //' "/proc/$target/stat" | cut -d' ' -f1)" = "Z" ] && return 1   # 좀비 제외
      echo "$target"; return 0 ;;
  esac
  esc="$(printf '%s' "$target" | sed 's/[][\.*^$+?(){}|/]/\\&/g')"
  for pid in $(pgrep -o -f "^([^ ]+ )?([^ ]*/)?${esc}( |$)" 2>/dev/null; pgrep -f "^([^ ]+ )?([^ ]*/)?${esc}( |$)" 2>/dev/null); do
    comm="$(ps -o comm= -p "$pid" 2>/dev/null)"
    case "$comm" in
      ''|bash|sh|zsh|dash|grep|pgrep|tail|less|more|vim|vi|tee|sed|awk|cat|sleep) continue ;;
    esac
    echo "$pid"; return 0
  done
  return 1
}
