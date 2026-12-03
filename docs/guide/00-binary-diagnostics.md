# 바이너리 진단 가이드

호환되는 Linux 바이너리를 직접 보유한 경우의 절차다. 실행별 로그는 `docs/evidence/<케이스>/<실행 폴더>/`에 저장된다. 한 번에 변수 하나를 바꾸고 로그, 관제 출력, 종료 방식을 비교한다.

## 1. 실행 환경 준비

### 1-1. 바이너리 받기

1. 보유한 Linux 바이너리를 준비한다. 기존 호환 바이너리의 압축명은 `agent-app-leak.zip`이다.
2. 저장소 루트의 `bin/` 에 푼다. `bin/` 은 `.gitignore` 에 올라 있어 바이너리는 커밋되지 않는다.
3. 두 파일 중 **내 CPU 에 맞는 것** 하나만 쓴다.

| 호스트 | 사용할 파일 | 확인 명령 |
|---|---|---|
| Apple Silicon Mac (M1~M4) → arm64 리눅스 컨테이너 | `agent-app-leak-arm64` | 컨테이너 안에서 `uname -m` → `aarch64` |
| Intel Mac / 일반 PC 리눅스 | `agent-app-leak-x86` | `uname -m` → `x86_64` |

```bash
cd bin
unzip ../agent-app-leak.zip          # 압축 파일은 어디에 있든 된다
ls -l                                # 실제 파일 이름을 확인한다 (아래 명령은 이름이 다를 수 있다)
chmod +x agent-app-leak-*
ln -sf agent-app-leak-arm64 agent-leak-app   # Intel 이면 agent-app-leak-x86
file agent-leak-app                  # "ELF 64-bit ... ARM aarch64" 또는 "x86-64" 가 나와야 한다
```

잘못된 아키텍처를 실행하면 `cannot execute binary file: Exec format error` 가 난다.

### 1-2. 리눅스 환경 — macOS 는 Docker 를 쓴다

바이너리는 리눅스용이다. macOS 호스트에서 직접 실행하지 않는다. 저장소에 Ubuntu 24.04 기반 격리 환경이 준비되어 있다.

```bash
docker compose -f docker/compose.yml build          # 최초 1회
docker compose -f docker/compose.yml up -d          # 백그라운드로 띄움
docker compose -f docker/compose.yml exec lab bash  # 터미널 1 (앱 실행용)
docker compose -f docker/compose.yml exec lab bash  # 터미널 2 (관제·증거 수집용) — 새 터미널 창에서
```

컨테이너 안에서 저장소는 `/work`, 사용자는 `ubuntu`(uid 1000, root 아님) 다. 증거 파일을 `/work/docs/evidence/` 에 쓰면 호스트 저장소에 바로 남는다.
실습이 끝나면 `docker compose -f docker/compose.yml down`.

Docker Desktop 의 리눅스 VM 메모리(설정 → Resources)가 `MEMORY_LIMIT` + 여유분보다 작으면 앱의 MemoryGuard 보다 **커널 OOM killer 가 먼저** 프로세스를 죽인다. 그 경우 앱 로그에 종료 메시지가 없고 `dmesg` 에 `Out of memory` 가 남는다. VM 메모리를 2GB 이상으로 두고, 컨테이너에는 `mem_limit` 을 걸지 않는다.

리눅스 PC 에서 직접 할 때는 `sudo apt install procps htop psmisc iproute2 file` 정도만 있으면 된다. **root 로 실행하지 않는다** (`id -u` 가 0 이면 안 된다).

### 1-3. 환경변수와 디렉터리

```bash
cp scripts/env.example.sh scripts/env.sh   # 개인 설정본 (gitignore)
source scripts/env.sh                      # 터미널을 새로 열 때마다 다시 실행
scripts/setup-agent-home.sh                # upload_files/ api_keys/secret.key logs/ 생성
scripts/preflight.sh                       # 부트 조건 전부 검사. PASS 가 나와야 한다
```

부트 조건은 바이너리 실행에 필요한 설정이다. `preflight.sh` 가 검사하는 항목:

| 항목 | 조건 | 자주 틀리는 점 |
|---|---|---|
| 실행 계정 | root 아님 | Docker 기본 사용자가 root 인 이미지를 쓰면 실패 |
| `AGENT_PORT` | `15034` 고정 | 다른 값 금지 |
| `AGENT_HOME/upload_files` | 디렉터리 존재 | |
| `AGENT_HOME/api_keys` (`AGENT_KEY_PATH`) | 경로 존재 | 문서는 `AGENT_KEY_PATH` 를 디렉터리로 적었다. 부트가 키 관련으로 실패하면 `…/api_keys/secret.key` 파일 경로로 바꿔 한 번 더 시도하고, 어느 쪽이 맞았는지 리포트 준비 절에 기록 |
| `secret.key` | 내용이 정확히 `agent_api_key_test` | 에디터로 만들면 끝에 개행이 붙는다. `printf '%s'` 로 쓴다 (setup 스크립트가 처리) |
| `AGENT_LOG_DIR` | 존재 + 쓰기 권한 | |
| `MEMORY_LIMIT` | 정수 50~512 (MB) | `1024` 같은 범위 밖 값은 부트 실패 |
| `CPU_MAX_OCCUPY` | 정수 10~100 (%) | |
| `MULTI_THREAD_ENABLE` | `true/false` (`1/0`, `yes/no`) | |
| 네트워크 | `0.0.0.0:15034` 바인딩 가능 | 이전 실행이 안 죽었거나 호스트가 포트를 쓰면 실패. `ss -ltnp` 로 확인 |

## 2. 탐색 실행 (기본값으로 1회)

리포트를 쓰기 전에 앱이 **무엇을, 어떤 순서로, 어떤 문구로** 기록하는지 알아야 한다. 앱마다 로그 형식이 다를 수 있으므로 실제 출력을 확인한다.

```bash
# 터미널 1
scripts/run-scenario.sh explore-default      # env.sh 의 기본값(256 / 50 / true) 그대로
# 터미널 2
tail -f docs/evidence/explore/explore-default-app.log
ls -l "$AGENT_LOG_DIR"                       # 앱이 파일 로그도 쓰는지 확인
```

`run-scenario.sh` 는 앱 stdout/stderr 를 `*-app.log`, 관제를 `*-monitor.log`, 시작·종료 시각·종료 코드·생존 시간을 `*-summary.txt` 에 남긴다. `AGENT_LOG_DIR` 에 앱이 따로 남기는 로그가 있으면 그것도 `docs/evidence/<케이스>/` 로 복사한다.

탐색 실행에서 적어 둘 것:

- 부트 시퀀스가 어떤 항목을 검사하고 무슨 문구로 통과/실패를 알리는가
- 워커/스레드 로그의 형식 (타임스탬프 포맷, 스레드 이름, 진행률 표기) → 보너스 과제와 `analyze_schedule.py` 의 정규식에 필요
- 어떤 장애가 가장 먼저 나타나는가, 얼마 만에 나타나는가
- `--help` 나 인자 없이 실행했을 때 사용법을 출력하는가 (사용법 출력을 읽는 것은 허용 범위다. 바이너리를 열어 보는 것이 금지다)

앱이 세 장애를 동시에 품고 있다면 가장 먼저 터지는 것이 다른 실험을 방해한다. 그래서 각 케이스 실험은 **관찰하려는 장애의 변수만 빡빡하게, 나머지 둘은 가장 관대하게** 둔다 (3절 표).

## 3. 실험 설계 — 모든 케이스 공통

| 케이스 | 바꾸는 변수 | Before (장애 유도) | After (완화) | 나머지 변수 고정값 |
|---|---|---|---|---|
| A. OOM | `MEMORY_LIMIT` | 낮게 (예: 128) | 높게 (512, 상한) | `CPU_MAX_OCCUPY=100`, `MULTI_THREAD_ENABLE=false` |
| B. CPU | `CPU_MAX_OCCUPY` | 낮게 (예: 10~30) | 높게 (100) | `MEMORY_LIMIT=512`, `MULTI_THREAD_ENABLE=false` |
| C. Deadlock | `MULTI_THREAD_ENABLE` | `true` | `false` | `MEMORY_LIMIT=512`, `CPU_MAX_OCCUPY=100` |

규칙:

- Before/After 는 같은 머신, 같은 바이너리, 같은 날 연속으로 돌린다. 바꾼 변수 외에는 아무것도 다르지 않아야 비교가 성립한다.
- **OOM 은 최소 2회 실행이 필수 요건**이다 (Before 1회 + After 1회가 최소. 재현성 주장을 하려면 Before 2회를 권장).
- 탐색 실행에서 "기본값으로도 금방 죽는다"면 Before 값은 기본값(256)을 그대로 써도 된다. 숫자는 관찰에 맞춰 정하고, 리포트에 **왜 그 값을 골랐는지** 한 줄 쓴다.
- 관제 간격은 장애가 10분 안에 나면 5초, 더 오래 걸리면 10~30초. `MON_INTERVAL=10 scripts/run-scenario.sh …` 로 바꾼다.
- 터미널 2 에서는 `top` 을 **파일로도** 캡처한다. 스크린샷만 있으면 수치를 리포트에 옮길 때 불편하다.

증거 파일 이름 규칙 (`docs/evidence/<케이스>/`):

| 파일 | 내용 |
|---|---|
| `<케이스>-before-app.log`, `-monitor.log`, `-summary.txt` | `run-scenario.sh` 가 자동 생성 |
| `<케이스>-after-*` | 동일 |
| `NN-설명.png` | 스크린샷. `01-top-before-spike.png` 처럼 번호+설명 |
| `top-before.txt`, `ps-before.txt` 등 | 명령 출력 파일 |
| `evidence-<시각>.txt` | `collect-deadlock-evidence.sh` 산출 |

## 4. 케이스 A — OOM / MemoryGuard

목표: 물리 메모리(RSS)가 시간에 따라 증가하다가 `MEMORY_LIMIT` 에 닿는 순간 앱 내부 MemoryGuard 가 자기 자신을 종료한다는 것을 **관제 수치 + 로그 + 종료 코드**로 입증하고, 한도를 올리면 생존 시간이 늘어남을 보인다.

```bash
# 터미널 1 — Before
scripts/run-scenario.sh oom-before MEMORY_LIMIT=128 CPU_MAX_OCCUPY=100 MULTI_THREAD_ENABLE=false
# 터미널 2 — 실행 중 주기적으로. PID 는 run-scenario 가 summary 에 적어 둔다
PID=$(awk '/^pid:/{print $2}' docs/evidence/oom/oom-before-summary.txt)
top -b -d 5 -n 60 -p $PID > docs/evidence/oom/top-before.txt &      # 5초 간격 60회 (5분) 파일 저장
watch -n 5 "ps -o pid,rss,vsz,%mem,nlwp,stat,etime,cmd -p $PID"     # 눈으로 보기 + 스크린샷
free -m                                                             # 시스템 전체 메모리 (앱 RSS 와 대비)
```

종료되면 `oom-before-summary.txt` 의 `exit_code`, `stopped_by_user`(0 이어야 앱 자체 종료), `alive`, 마지막 로그 15줄을 확인한다. 찾아볼 만한 핵심 로그는 "Memory limit exceeded…", "SELF-TERMINATED…" 류다. **실제 출력된 문구를 그대로** 리포트에 옮긴다.

After 는 `MEMORY_LIMIT=512` 로 같은 명령을 반복한다. 512 로도 결국 죽을 수 있다. 그 경우 "더 오래 생존" 자체가 결과다. 안 죽고 30분 넘게 가면 그 시점에 Ctrl-C 로 끝내고 "30분 이상 생존, 수동 종료" 로 적는다.

리포트에 넣을 Before/After 표:

| 항목 | Before (`MEMORY_LIMIT=128`) | After (`MEMORY_LIMIT=512`) |
|---|---|---|
| 생존 시간 | summary 의 `alive` | |
| 종료 코드 / 시그널 | `exit_code` (137 이면 SIGKILL, 143 이면 SIGTERM) | |
| 종료 직전 RSS (MB) | monitor.log 마지막 유효 줄 `RSS:` | |
| 메모리 증가 속도 (MB/분) | (마지막 RSS − 첫 RSS) ÷ 분 | |
| 마지막 로그 문구 | | |

원인 분석(3절)에 들어갈 OS 개념: 가상 메모리와 RSS 의 차이, 힙에 누적되는 객체가 왜 회수되지 않는가, 커널 OOM killer 와 앱 자체 MemoryGuard 의 차이, 왜 SIGKILL(9) 인가. → Q&A 문서 1장.

## 5. 케이스 B — CPU Spike / Watchdog

목표: 시스템 전체가 아니라 **이 프로세스**의 CPU 가 급상승하는 구간을 잡고, 종료가 오류가 아닌 Watchdog 정책에 따른 보호 조치(SIGTERM)임을 로그로 입증하고, `CPU_MAX_OCCUPY` 를 올리면 종료 여부나 생존 시간이 달라짐을 보인다.

```bash
# 터미널 1 — Before
scripts/run-scenario.sh cpu-before CPU_MAX_OCCUPY=20 MEMORY_LIMIT=512 MULTI_THREAD_ENABLE=false
# 터미널 2
PID=$(awk '/^pid:/{print $2}' docs/evidence/cpu/cpu-before-summary.txt)
top -b -d 2 -n 150 -p $PID > docs/evidence/cpu/top-before.txt &   # 2초 간격 5분
top -H -p $PID                      # 스레드별 CPU (어느 스레드가 먹는지) → 스크린샷
ps -L -o pid,lwp,psr,pcpu,stat,comm -p $PID > docs/evidence/cpu/ps-L-before.txt
uptime                               # load average 변화. 실행 전·급상승 중·종료 후 세 번
nproc                                # 코어 수. %CPU 해석에 필요 (아래)
```

해석할 때 주의. `top` 의 `%CPU` 는 **코어 1개 = 100%** 기준이라 4코어 머신에서 한 프로세스가 250% 로 나올 수 있다. `CPU_MAX_OCCUPY` 가 어느 기준(코어 1개 기준인지, 전체 대비인지)인지는 문서에 없다. 관찰값과 임계값을 함께 적고 어느 해석과 맞는지 리포트에 쓴다.
"시스템 전체 부하가 아닌 특정 프로세스" 를 보이려면 `top` 상단의 `%Cpu(s)` 줄(전체)과 프로세스 줄을 **같은 캡처**에 담는다. 가능하면 급상승 전·중·후 세 장.

After 는 `CPU_MAX_OCCUPY=100`. 결과는 둘 중 하나다. (1) 안 죽는다 → "종료 여부" 변화, (2) 더 늦게 죽는다 → "생존 시간" 변화. 어느 쪽이든 Before/After 표에 수치로 적는다. 종료 코드 143 이면 SIGTERM, Watchdog 로그 문구("WATCHDOG… SIGTERM" 류)와 대응시킨다.

원인 분석에 들어갈 OS 개념: CPU 바운드 프로세스와 런큐, 스케줄러가 타임 슬라이스를 나눠도 왜 다른 프로세스 지연이 생기는가, load average 의 의미, SIGTERM 과 SIGKILL 의 차이(정리 기회). → Q&A 문서 2장.

## 6. 케이스 C — Deadlock

목표: 프로세스가 **살아 있지만(PID 존재) 아무것도 하지 않는** 상태를 표준 도구로 입증하고, 마지막 로그에서 두 스레드가 서로의 자원을 기다림을 논리적으로 보이고, 멀티스레드를 끄면 사라짐을 보인다.

```bash
# 터미널 1 — Before (끝나지 않는다. 증거 수집 후 Ctrl-C)
scripts/run-scenario.sh deadlock-before MULTI_THREAD_ENABLE=true MEMORY_LIMIT=512 CPU_MAX_OCCUPY=100
# 터미널 2 — 로그가 멈춘 것을 확인한 뒤 (tail -f 가 1~2분 조용하면)
scripts/collect-deadlock-evidence.sh agent-leak-app 30 3     # 30초 간격 3회 샘플 → evidence-*.txt
```

`collect-deadlock-evidence.sh` 가 모으는 것과 리포트에서 쓰는 법:

| 섹션 | 무엇을 보여주나 | 리포트에서 쓰는 문장 |
|---|---|---|
| 1 `ps -ef` / `ps -o` | PID 존재, 경과 시간, 스레드 수 | "프로세스는 종료되지 않고 PID N 으로 남아 있다" |
| 2 `pstree -p` | 스레드 구성 | "워커 스레드 N 개가 존재" |
| 3-1 ~ 3-N 정체 지표 (샘플마다 반복) | `State: S`, `VmRSS`, 전체 스레드 ctxt_switches 합, 스레드별 `wchan` 과 **샘플 사이 CPU 사용 시간(cpu_since_prev)**, `top -H` 순간치 | "N 초 간격 세 샘플에서 RSS·컨텍스트 스위치 합이 불변이고 모든 스레드의 cpu_since_prev 가 0.00 → 진행 없음". 워커 `wchan=futex_*` → **사용자 공간 락을 기다리는 커널 대기** |
| 4 로그 mtime | 마지막 기록 시각이 멈춤 | "마지막 로그 이후 N 분간 새 기록 없음" |
| 5 `ss` | 포트 15034 리슨 유지 여부 | 보조 |

주의: `ps -L` 의 `pcpu` 와 `top` 첫 프레임은 **생애 평균**이라 데드락 전에 CPU 를 썼던 스레드는 0 이 아니게 나온다. "현재 안 쓴다" 의 근거는 3절의 `cpu_since_prev` 와 `top -H` 두 번째 프레임이다. `wchan` 이 `0` 으로 나오면 커널이 심볼을 숨긴 것이지 "대기하지 않음" 이 아니다(컨테이너·일반 사용자에서 흔함). 그때는 상태 `S` + CPU 0 + ctxt 불변으로 대신 논증한다.

**무한 루프와 구분**해야 한다. 무한 루프라면 스레드 상태가 `R`, cpu_since_prev 가 계속 늘어난다. 데드락은 `S` + CPU 0 + futex 대기다. 이 대비를 3절 원인 분석에 꼭 쓴다.

마지막 로그 분석 — 스레드 간 순환 대기를 뒷받침할 근거를 찾는다. 로그에서 다음을 찾아 표로 만든다:

| 스레드 | 보유 중인 자원 (로그 근거) | 기다리는 자원 (로그 근거: WAITING/BLOCKED) |
|---|---|---|
| Worker-1 | Lock-A (`… acquired A` 류) | Lock-B |
| Worker-2 | Lock-B | Lock-A |

→ 순환 대기(Worker-1 → B → Worker-2 → A → Worker-1). 교착상태 4조건(상호 배제·점유 대기·비선점·순환 대기)이 각각 어디서 충족되는지 한 줄씩 대응시킨다. 식사하는 철학자 비유는 선택.

증거를 다 모은 뒤 종료: 터미널 1 에서 Ctrl-C. `run-scenario.sh` 가 SIGTERM 을 보내고 5초 안에 안 죽으면 SIGKILL 로 올린 뒤 summary 에 `stopped_by_user: 1 (SIGTERM(무응답)→SIGKILL)` 처럼 기록한다. 이 줄을 리포트에 옮긴다 (SIGTERM 에 반응 안 함 = 메인 루프까지 막혀 있다는 보조 증거).

After: `MULTI_THREAD_ENABLE=false` 로 재실행. 로그가 계속 흐르고 작업이 완료되는지, 또는 다른 장애(OOM/CPU)로 넘어가는지 관찰한다. 비교 표:

| 항목 | Before (`true`) | After (`false`) |
|---|---|---|
| 스레드 수 (`Threads:`) | | |
| 로그 마지막 기록 이후 정체 시간 | N 분 (정체) | 정체 없음 / 작업 완료 |
| 워커 스레드 wchan | `futex_wait…` | |
| 프로세스 종료 방식 | `kill -9` 수동 | 자연 종료 / 다른 정책 종료 |

## 7. 스케줄링 추론 (선택)

[`02-scheduling-analysis.md`](02-scheduling-analysis.md) 를 따른다. 정상 동작 구간의 워커 로그(데드락 전 또는 `MULTI_THREAD_ENABLE=true` 초반)를 `scripts/analyze_schedule.py` 로 분석해 RR / FCFS / Priority 중 하나를 근거와 함께 고른다.

## 8. 진단 기록 남기기

`docs/issues/`의 해당 템플릿에 재현 조건, 관측 결과, 로그 경로, 조치 전후 차이를 적는다. 증거는 핵심 구간을 발췌하고 원본 파일의 경로를 남긴다.

## 9. 자주 막히는 지점

| 증상 | 원인 | 처치 |
|---|---|---|
| `Exec format error` | 아키텍처 불일치 | 1-1 표대로 다른 바이너리 사용 |
| `Permission denied` | 실행 권한 없음 | `chmod +x` |
| 부트 실패: 계정 | root 로 실행 | `id -u` 확인, 컨테이너는 `ubuntu` 사용자로 |
| 부트 실패: 포트 | 15034 사용 중 | `ss -ltnp \| grep 15034` → 이전 프로세스 `kill`. 호스트에서 포트를 쓰면 compose 의 포트 매핑 제거 |
| 부트 실패: 키 | `secret.key` 끝 개행, 경로 해석 차이 | `setup-agent-home.sh` 재실행. `AGENT_KEY_PATH` 를 파일 경로로 바꿔 재시도 |
| 부트 실패: 범위 | `MEMORY_LIMIT`/`CPU_MAX_OCCUPY` 범위 밖 | 50~512 / 10~100 |
| `monitor.sh` CPU 가 항상 0 | 간격이 너무 짧거나 `top` 미설치 | `procps` 설치, 간격 ≥ 2초 |
| `%CPU` 가 100 을 넘는다 | 멀티코어 | 정상. 코어 수와 함께 해석 (5절) |
| 데드락인데 CPU 가 높다 | 데드락이 아니라 스핀/무한 루프 | 상태 `R` 인지 확인. 리포트에 그렇게 쓴다 |
| 로그가 안 멈추는데 데드락이라고 느껴짐 | 아직 발생 전 | 워커 로그가 1~2분 이상 완전히 멈출 때까지 기다린다 |
| 컨테이너 안에서 `ufw` 없음 | 방화벽 필드 `n/a` | 정상. 컨테이너에는 방화벽이 없다고 리포트에 명시 |

## 10. 기록 검토

[관찰 체크리스트](01-observation-checklist.md)로 기록을 검토한다.
