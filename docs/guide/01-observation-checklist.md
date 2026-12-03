# 관찰 체크리스트

실습 기록을 검토할 때 확인한다. "증거 파일" 열의 파일이 실제로 존재하고, 리포트가 그 파일을 링크하는지 확인한다.

## A. 사전 준비 — 리포트 "실행 환경" 절에 한 번만 기록

| # | 조건 | 증거 | 확인 |
|---|---|---|---|
| A1 | root 아닌 일반 사용자 | `*-summary.txt` 의 `user:` 줄 (uid ≠ 0) | [ ] |
| A2 | `AGENT_HOME`, `AGENT_PORT=15034`, `AGENT_UPLOAD_DIR`, `AGENT_KEY_PATH`, `AGENT_LOG_DIR`, `MEMORY_LIMIT`, `CPU_MAX_OCCUPY`, `MULTI_THREAD_ENABLE` 설정 | `*-preflight.txt` 전 항목 OK | [ ] |
| A3 | `secret.key` 내용 `agent_api_key_test` | preflight OK + 부트 통과 로그 | [ ] |
| A4 | 0.0.0.0:15034 바인딩 | 부트 통과 로그, `ss -ltnp` 출력 | [ ] |
| A5 | 리눅스 환경, 올바른 아키텍처 바이너리 | `*-summary.txt` 의 `host:` 줄 (`Linux … aarch64/x86_64`) | [ ] |

## B. 리포트 1 — OOM / MemoryGuard (`docs/issues/01-oom-memoryguard.md`)

| # | 요구사항 | 증거 파일 | 확인 |
|---|---|---|---|
| B1 | 제목 `[Bug] OOM - <한 줄 요약>` | 리포트 1행 | [ ] |
| B2 | 1. Description: 현상·시각·조건 | | [ ] |
| B3 | `monitor.sh` 결과에 **메모리 상승 수치** (시간 경과에 따라 증가) | `docs/evidence/oom/oom-before-monitor.log` 발췌 (최소 5개 시점) | [ ] |
| B4 | 종료 직전/직후 실행 로그 ("Memory limit exceeded…", "SELF-TERMINATED…" 류 실제 문구) | `oom-before-app.log` 마지막 구간 | [ ] |
| B5 | `ps`/`top` 출력 | `top-before.txt` 또는 스크린샷 | [ ] |
| B6 | 3. Root Cause: 힙 누적·RSS 증가·MemoryGuard 정책·시그널 종류, OS 원리 | 리포트 본문 | [ ] |
| B7 | `MEMORY_LIMIT` 변경 전후 비교, **최소 2회 실행** | `oom-before-*` + `oom-after-*` (summary 의 alive/exit_code) | [ ] |
| B8 | Before & After 를 수치 표로 (생존 시간, 종료 코드, 종료 직전 RSS) | 리포트 4절 표 | [ ] |
| B9 | (선택) 근본 해결 제안 | | [ ] |

## C. 리포트 2 — CPU Spike / Watchdog (`docs/issues/02-cpu-watchdog.md`)

| # | 요구사항 | 증거 파일 | 확인 |
|---|---|---|---|
| C1 | 제목 `[Bug] CPU Spike - <한 줄 요약>` | | [ ] |
| C2 | **특정 프로세스**의 CPU 급상승 구간 (시스템 전체가 아님을 보임) | `top-before.txt` 에서 `%Cpu(s)` 줄과 프로세스 줄을 같이 발췌, `cpu-before-monitor.log` | [ ] |
| C3 | 급상승 구간 캡처 (`top`/`ps`/관제) | 스크린샷 `docs/evidence/cpu/NN-*.png` | [ ] |
| C4 | 종료 로그 ("WATCHDOG… SIGTERM" 류 실제 문구) | `cpu-before-app.log` | [ ] |
| C5 | 오류가 아닌 **정책에 의한 보호 조치**임을 입증 (로그 문구 + 종료 코드 143=SIGTERM 대응) | 리포트 3절 | [ ] |
| C6 | `CPU_MAX_OCCUPY` 변경 전후: 종료 여부 또는 생존 시간 변화 | `cpu-after-*` | [ ] |
| C7 | 코어 수(`nproc`)와 `%CPU` 해석 기준 명시 | 리포트 2절 | [ ] |
| C8 | OS 원리: 스케줄러·런큐·타임 슬라이스·load average | 리포트 3절 | [ ] |

## D. 리포트 3 — Deadlock (`docs/issues/03-deadlock.md`)

| # | 요구사항 | 증거 파일 | 확인 |
|---|---|---|---|
| D1 | 제목 `[Bug] Deadlock - <한 줄 요약>` | | [ ] |
| D2 | PID 존재 (`ps -ef \| grep …`) | `evidence-*.txt` 1절 | [ ] |
| D3 | CPU/MEM 변화 정체 (`top -H` 또는 `ps -L`), **시간차 샘플 2개 이상** | `evidence-*.txt` 3·4절 (샘플 1~3), `deadlock-before-monitor.log` | [ ] |
| D4 | 로그 기록이 멈춤 (마지막 기록 시각 vs 현재 시각) | `evidence-*.txt` 5절 | [ ] |
| D5 | 마지막 로그 지점 ("WAITING… BLOCKED" 류 실제 문구) | `deadlock-before-app.log` 마지막 구간 | [ ] |
| D6 | 스레드/락 대기 추론 근거: 보유 자원 ↔ 대기 자원 표, 순환 대기 설명 | 리포트 3절 | [ ] |
| D7 | 교착상태 4조건 각각이 어디서 충족되는지 | 리포트 3절 | [ ] |
| D8 | 무한 루프와의 구분 (상태 S, CPU 0%, `futex` 대기) | 리포트 3절 | [ ] |
| D9 | `MULTI_THREAD_ENABLE` true → false 비교 | `deadlock-after-*` | [ ] |
| D10 | 멈춘 프로세스를 어떤 시그널로 정리했는지 | 리포트 4절 | [ ] |

## E. 보너스 (선택, `docs/issues/04-bonus-scheduling.md`)

| # | 요구사항 | 증거 | 확인 |
|---|---|---|---|
| E1 | 타임스탬프 기반 실행 순서·교체 주기 패턴화 | `analyze_schedule.py` 출력 + 로그 발췌 | [ ] |
| E2 | RR / FCFS / Priority 중 하나로 논리적 추론 (나머지 둘을 배제한 이유 포함) | 리포트 3절 | [ ] |
| E3 | 장단점 + 적합한 서비스 유형 분석 | 리포트 4절 | [ ] |

## F. 공통 품질

| # | 항목 | 확인 |
|---|---|---|
| F1 | 세 리포트 모두 4개 절 제목(Description / Evidence & Logs / Root Cause Analysis / Workaround & Verification)을 갖춤 | [ ] |
| F2 | 모든 수치·문구가 **내 실행 결과**에서 왔고, 문서 예시(96.8%, 12345, 2025-12-30 등)를 베낀 흔적이 없음 | [ ] |
| F3 | 템플릿의 `<…>` 자리와 `<!-- -->` 지침 주석이 남아 있지 않음 | [ ] |
| F4 | 증거 링크가 모두 실제 파일을 가리킴 (`ls docs/evidence/*/`) | [ ] |
| F5 | 육하원칙: 언제·어디서·누가(PID/계정)·무엇을·어떻게·왜 | [ ] |
| F6 | 바이너리 내부 정보(함수명·소스 추정 등)를 근거로 쓴 문장이 없음 | [ ] |
| F7 | 바이너리·zip·`agent-home/`·`env.sh` 가 커밋되지 않음 (`git status`) | [ ] |

## 기록에서 빠지기 쉬운 항목

- 로그 문구를 예시에서 베껴 실제 바이너리 출력과 다름.
- Before/After 에서 변수를 두 개 이상 동시에 바꿈 → 인과 주장이 성립하지 않음.
- CPU 리포트에서 시스템 전체 사용률만 보여 주고 프로세스별 수치가 없음.
- 데드락 리포트에서 `ps -ef` 한 장만 있고 시간차 비교가 없음 ("변화가 없다" 는 두 시점이 있어야 성립).
- 종료 코드·시그널을 언급하지 않아 "보호 조치에 의한 종료" 와 "크래시" 를 구분하지 못함.
- 원인 분석이 현상 재서술에 그치고 OS 동작 원리(메모리 구조, 스케줄러, 락)가 없음.
