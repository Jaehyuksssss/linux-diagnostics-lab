# 시연 시나리오 — 개인 실습용 (약 15분)

실습에서 "도구를 어떻게 썼는가"를 직접 보여 주는 순서다. 질문별 답은 [`../diagnostics-notes.md`](../diagnostics-notes.md)를 본다.

## 0. 시연 전 준비 (시작 전)

```bash
# Docker Desktop 또는 Linux Docker 엔진을 먼저 시작한다.
docker compose -f docker/compose.yml up -d
# 터미널 3개를 열고 각각:
docker compose -f docker/compose.yml exec lab bash
cd /work && source scripts/env.sh                      # 터미널마다
scripts/setup-agent-home.sh && scripts/preflight.sh    # PREFLIGHT PASS 확인
```

- 화면 배치: 왼쪽 위 터미널 1(실행), 오른쪽 위 터미널 2(`tail -f` 실행 로그), 아래 터미널 3(관제·`top`·증거 수집).
- 기록 폴더: `docs/evidence/`.
- 실제 바이너리를 쓸 수 없는 상황(네트워크, 시간 부족)이면 아래 명령의 `scripts/run-scenario.sh <케이스>-…` 를
  `scripts/rehearsal/rehearse.sh <leak|cpu|deadlock> <before|after> …` 로 바꿔 같은 흐름을 모의 프로세스로 보여 준다.
  모의 실행으로 기록을 작성할 때는 실험 대상을 모의 앱으로 표시한다.
  증거 수집도 `EVIDENCE_DIR=docs/evidence/rehearsal scripts/collect-deadlock-evidence.sh mock-agent-leak-app 5 3` 로 돌려 실제 증거 폴더와 섞이지 않게 한다.

시간을 아끼려면 낮은 한도로 짧게 재현한다. `MON_INTERVAL=2` 로 관제 간격을 줄인다.

## 1. 저장소와 리포트 구조 (1분)

- README 의 리포트 표 → Issue 3건이 모두 Description → Evidence → Root Cause → Workaround 순서임을 보여 준다.
- `docs/evidence/<케이스>/` 의 `*-app.log`, `*-monitor.log`, `*-summary.txt` 세 종류를 짚는다.

## 2. OOM — 메모리 증가 추적 (4분)

```bash
# 터미널 1
MON_INTERVAL=2 scripts/run-scenario.sh oom-demo MEMORY_LIMIT=64 CPU_MAX_OCCUPY=100 MULTI_THREAD_ENABLE=false
# 터미널 2
tail -f docs/evidence/oom/oom-demo-app.log
# 터미널 3 - 관제 로그에서 RSS 열만
tail -f docs/evidence/oom/oom-demo-monitor.log | grep -o 'PID:[0-9]* .*RSS:[0-9.]*MB'
```

말할 것:
- `monitor.sh` 는 `ps -o rss` 로 RSS(KB)를 읽어 MB 로 바꾼다. `MEMORY_LIMIT` 와 같은 단위라 바로 비교된다. `%MEM` 은 컨테이너에서 작게 보여 보조로만 쓴다.
- 종료되면 `summary.txt` 의 `exit_code` 를 보여 준다. 137 = 128 + 9(SIGKILL). `dmesg` 에 OOM 기록이 없으므로 커널이 아니라 앱 정책이다.
- 저장된 Before/After 표(리포트 01 4절)로 넘어가 생존 시간은 늘고 증가 속도는 같다는 점을 짚는다.

## 3. CPU — 프로세스별 순간 CPU (3분)

```bash
# 터미널 1
MON_INTERVAL=2 scripts/run-scenario.sh cpu-demo CPU_MAX_OCCUPY=20 MEMORY_LIMIT=512 MULTI_THREAD_ENABLE=false
# 터미널 3
top -p "$(awk '/^pid:/{print $2}' docs/evidence/cpu/cpu-demo-summary.txt)"    # 1 키: 코어별, H 키: 스레드별
```

말할 것:
- 상단 `%Cpu(s)` 는 전체 코어(10코어) 대비, 프로세스 줄 `%CPU` 는 코어 1개 = 100% 기준이다. 두 줄을 같이 보여 시스템 전체가 아니라 이 프로세스의 부하임을 보인다.
- `ps` 의 `%cpu` 는 생애 평균이라 급상승을 못 잡는다. `monitor.sh` 는 `top -b -n 2 -d 1` 의 두 번째 프레임을 쓴다.
- 종료 코드 143 = SIGTERM + Watchdog 로그 = 크래시가 아닌 정책 종료.

## 4. Deadlock — 살아 있지만 멈춘 상태 (5분)

```bash
# 터미널 1
MON_INTERVAL=2 scripts/run-scenario.sh deadlock-demo MULTI_THREAD_ENABLE=true MEMORY_LIMIT=512 CPU_MAX_OCCUPY=100
# 터미널 2 - 로그가 멈추는 순간을 보여 준다
tail -f docs/evidence/deadlock/deadlock-demo-app.log
# 터미널 3 - 판단 순서대로
ps -ef | grep agent-leak-app | grep -v grep                  # ① 살아 있다
PID=$(awk '/^pid:/{print $2}' docs/evidence/deadlock/deadlock-demo-summary.txt)
pstree -p "$PID"                                             # ② 스레드가 여럿
grep -E 'State|VmRSS|Threads' /proc/$PID/status; sleep 10; grep -E 'State|VmRSS' /proc/$PID/status   # ③ 두 시점 불변
ps -L -o lwp,stat,wchan:24,comm -p "$PID"                    # ④ 모든 스레드 S + futex
top -H -p "$PID"                                             # ⑤ 스레드 CPU 0%
scripts/collect-deadlock-evidence.sh "$PID" 5 3              # 위 과정을 시각과 함께 파일로
```

말할 것:
- 무한 루프라면 `R` 상태에 CPU 가 오른다. 여기서는 `S` + `futex_*` + CPU 0 이므로 락 대기다.
- 앱 로그 마지막 줄로 "누가 무엇을 쥐고 무엇을 기다리는가" 표를 만들면 T1 → B → T2 → A → T1 로 원이 닫힌다(상호 배제 + 순환 대기).
- 터미널 1 에서 Ctrl-C → SIGTERM, 5초 무응답이면 SIGKILL. `summary.txt` 에 `stopped_by_user: 1` 로 운영자 종료가 구분되어 남는다.
- 이어서 `MULTI_THREAD_ENABLE=false` 로 같은 명령을 돌려 정지가 사라지는 것을 보여 주거나, 저장된 After 결과를 보여 준다.
- 교보재로 락 순서 규약 효과를 보여 줄 수 있다:
  `MOCK_LOCK_ORDERED=true scripts/rehearsal/rehearse.sh deadlock after MULTI_THREAD_ENABLE=true` → 멀티스레드인데도 정상 종료.

## 5. 마무리 (1분)

- 세 장애 중 가장 치명적인 것은 Deadlock(조용한 실패)이고, 예방은 락 순서 규약과 타임아웃, 탐지는 처리량 기반 liveness probe 라고 정리한다.
- 데모 산출물 `*-demo-*` 는 시연 후 지운다: `rm docs/evidence/*/*-demo-*`

## 시연 중 자주 막히는 지점

| 증상 | 대처 |
|---|---|
| `PREFLIGHT FAIL` | 해당 FAIL 줄대로 고친다. 새 터미널에서 `source scripts/env.sh` 를 빠뜨린 경우가 대부분이다. |
| 백그라운드로 돌린 `run-scenario.sh` 가 Ctrl-C/`kill -INT` 로 안 끝남 | 비대화형 셸의 백그라운드 작업은 SIGINT 를 무시한다. `kill -TERM <run-scenario PID>` 로 끝낸다. |
| `pkill -f run-scenario` 가 내 셸까지 죽임 | `pkill -f` 는 그 문자열을 인자로 가진 모든 프로세스를 잡는다. PID 로 `kill` 한다. |
| 데드락이 바로 안 생김 | 경쟁 조건은 확률적이다. 1~2분 더 기다리고, 저장된 증거 파일로 설명을 이어 간다. |
| OOM 대신 컨테이너가 통째로 죽음 | Docker VM 메모리가 부족해 커널 OOM 이 먼저 온 것이다. `MEMORY_LIMIT` 를 낮춰 재현한다. |
