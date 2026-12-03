# [Bug] CPU Spike - <실행 N분 후 CPU 과점유로 Watchdog 보호 조치(SIGTERM) 종료>

<!-- 작성 지침 (완성본에서는 지운다)
- "시스템 전체" 가 아니라 "이 프로세스" 의 CPU 가 올랐음을 같은 캡처 안에서 대비시킨다 (top 의 %Cpu(s) 줄 vs 프로세스 줄).
- %CPU 는 코어 1개=100% 기준. nproc 값을 적고 해석 기준을 밝힌다.
- 종료가 오류가 아닌 정책임을 "로그 문구 + 종료 코드 143(SIGTERM)" 두 가지로 입증한다.
-->

| 항목 | 값 |
|---|---|
| 장애 유형 | CPU Spike / 과점유 (애플리케이션 Watchdog 정책 종료) |
| 발생 일시 | <YYYY-MM-DD HH:MM:SS> |
| 실행 환경 | <호스트 / Docker Ubuntu 24.04 / 코어 N (`nproc`) / 메모리> |
| 바이너리 / 계정 | <…> |
| 적용 환경변수 | `CPU_MAX_OCCUPY=<20>` `MEMORY_LIMIT=<512>` `MULTI_THREAD_ENABLE=<false>` |
| 영향 | 프로세스 종료 (PID <N>), 급상승 구간 동안 동일 호스트 다른 작업 지연 (load average <N> → <N>) |

## 1. Description (현상 설명)

`agent-leak-app` 을 `CPU_MAX_OCCUPY=<20>` 으로 실행하면 처음 <N분> 동안은 CPU <N%> 로 안정적이다가 <N분 N초> 시점부터 <N%> 로 급상승했고, 급상승 시작 <N초> 뒤 `<실제 Watchdog 종료 문구>` 가 출력되며 프로세스가 종료되었다.
같은 시간대 시스템 전체 `%Cpu(s)` 는 <N%> 로, 상승분은 이 프로세스 한 개에서 발생했다.

## 2. Evidence & Logs (증거 자료)

### 2-1. monitor.sh 관제 로그 — CPU 추이

파일: [`docs/evidence/cpu/cpu-before-monitor.log`](../evidence/cpu/cpu-before-monitor.log)

```
<안정 구간 2~3줄 … 급상승 시작 … 종료 직전 — CPU:…% 값이 보이도록 발췌>
```

### 2-2. top / ps — 프로세스별 점유 (시스템 전체와 대비)

파일: [`docs/evidence/cpu/top-before.txt`](../evidence/cpu/top-before.txt)

```
# 급상승 전
%Cpu(s): <…>
<PID … %CPU … COMMAND>
# 급상승 중
%Cpu(s): <…>
<PID … %CPU … COMMAND>
```

![급상승 구간 top](../evidence/cpu/01-top-spike.png)

```
# top -H -p <PID> 또는 ps -L -o pid,lwp,psr,pcpu,stat,comm — 어느 스레드가 CPU 를 쓰는지
<출력>
# uptime — 실행 전 / 급상승 중 / 종료 후
<load average 세 번>
```

코어 수 <N>. `top` 의 `%CPU` 는 코어 1개를 100% 로 보므로 <N%> 는 <코어 N개분 / 전체의 N%> 에 해당한다. `CPU_MAX_OCCUPY=<20>` 과 비교하면 <어느 기준으로 해석할 때 맞아떨어지는지>.

### 2-3. 프로그램 실행 로그 — Watchdog 종료

파일: [`docs/evidence/cpu/cpu-before-app.log`](../evidence/cpu/cpu-before-app.log)

```
<급상승 시작 무렵 로그 … Watchdog 경고/종료 문구 ("WATCHDOG… SIGTERM" 류 실제 문구)>
```

### 2-4. 종료 요약

```
exit_code: <143>  → SIGTERM(15)
alive:     <N>s
```

## 3. Root Cause Analysis (원인 분석)

**관측 사실.** (1) 메모리는 안정적이고 CPU 만 급상승했다. (2) 상승은 시스템 전체가 아니라 이 프로세스(및 스레드 <TID>) 에 국한된다. (3) 종료 메시지가 Watchdog 명의의 애플리케이션 로그이고 종료 코드가 143(=128+15, SIGTERM) 이다. 세그폴트(139)·예외 종료(1) 가 아니다.

**추론.** 애플리케이션이 특정 시점부터 CPU 바운드 작업(대기 없는 연산 루프)에 들어가며, 내부 Watchdog 이 점유율이 `CPU_MAX_OCCUPY` 를 <N초/N회> 이상 넘는 것을 감지하면 SIGTERM 으로 자신을 종료하는 **과점유 방지 정책**이다. 즉 "오류로 죽은 것" 이 아니라 "정책대로 멈춘 것" 이다.

**OS 동작 원리.**
- 리눅스 스케줄러(CFS/EEVDF)는 실행 가능한 태스크를 런큐에 두고 타임 슬라이스를 나눠 준다. CPU 바운드 태스크는 슬라이스를 끝까지 다 쓰고 다시 런큐로 돌아오므로, 같은 코어를 쓰는 다른 태스크는 **자기 차례가 올 때까지 기다리는 시간(스케줄링 지연)** 이 늘어난다. 이것이 "한 프로세스의 과점유가 시스템 지연을 유발" 하는 메커니즘이다.
- load average 는 실행 중 + 실행 대기 중 태스크 수의 평균이다. 급상승 구간에서 <N> 으로 오른 것은 런큐에 대기가 생겼다는 뜻이다.
- SIGTERM(15) 은 핸들러로 받을 수 있는 정상 종료 요청이다. Watchdog 이 SIGKILL 이 아니라 SIGTERM 을 택한 것은 프로세스에 정리 기회를 주기 위함이다.

## 4. Workaround & Verification (조치 및 검증)

**조치.** `CPU_MAX_OCCUPY` 를 <20> → <100> 으로 상향. 그 외 동일.

| 항목 | Before `CPU_MAX_OCCUPY=<20>` | After `CPU_MAX_OCCUPY=<100>` |
|---|---|---|
| 생존 시간 | <N분 N초> | <N분 N초 / 종료되지 않음(수동 종료)> |
| 종료 여부 / 코드 | 종료 / <143> | <종료 안 됨 / 143> |
| 최대 %CPU (프로세스) | <N%> | <N%> |
| 급상승 시작 시점 | <N분 N초> | <N분 N초> (동일 → 부하 자체는 그대로) |
| Watchdog 로그 | `<문구>` | `<문구 / 없음>` |

증거: [`cpu-after-monitor.log`](../evidence/cpu/cpu-after-monitor.log), [`cpu-after-app.log`](../evidence/cpu/cpu-after-app.log), [`cpu-after-summary.txt`](../evidence/cpu/cpu-after-summary.txt)

**해석.** 임계값을 올리면 <종료가 사라지지만 / 종료가 늦어지지만> CPU 과점유 자체는 그대로여서 같은 호스트의 다른 서비스는 계속 지연된다. 임계값 완화는 임시 조치다.

**근본 해결 제안 (선택).**
- 연산 루프에 양보 지점(sleep/yield) 또는 작업 분할을 넣어 점유율 상한을 두거나, `nice`/cgroup `cpu.max` 로 외부에서 CPU 몫을 제한.
- Watchdog 을 "즉시 종료" 가 아니라 "경고 후 스로틀링" 으로 바꾸는 설계 검토.
