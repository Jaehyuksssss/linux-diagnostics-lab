# [Bug] OOM - <실행 N분 후 메모리 보호 정책(MemoryGuard)에 의한 프로세스 자체 종료>

<!-- 작성 지침 (완성본에서는 이 주석들을 모두 지운다)
- 제목의 <…> 를 실제 관측에 맞게 바꾼다. 시간·임계값은 내 실행 결과 숫자여야 한다.
- 모든 수치와 로그 문구는 docs/evidence/oom/ 의 파일에서 가져온다. 문서 예시 값을 쓰지 않는다.
- 로그는 핵심 10~20줄만 발췌하고 전체 파일은 링크한다.
-->

| 항목 | 값 |
|---|---|
| 장애 유형 | OOM / Memory Leak (애플리케이션 MemoryGuard 정책 종료) |
| 발생 일시 | <YYYY-MM-DD HH:MM:SS (타임존)> |
| 실행 환경 | <호스트 / Docker Ubuntu 24.04 linux/arm64 / 코어 N / 메모리 N GB> |
| 바이너리 | <agent-app-leak-arm64>, 실행 계정 <ubuntu uid 1000> |
| 적용 환경변수 | `MEMORY_LIMIT=<128>` `CPU_MAX_OCCUPY=<100>` `MULTI_THREAD_ENABLE=<false>` |
| 영향 | 프로세스 종료 (PID <N>), 서비스 포트 15034 리슨 중단 |

## 1. Description (현상 설명)

<!-- 어떤 현상이 / 언제 / 어떤 조건에서. 육하원칙. 2~4문장. -->

`agent-leak-app` 을 `MEMORY_LIMIT=<128>` 로 실행하면 약 <N분 N초> 후 터미널에 `<실제 종료 문구>` 가 출력되며 프로세스가 스스로 종료된다.
종료 직전까지 관제 로그의 RSS 는 <시작 값>MB 에서 <마지막 값>MB 까지 <선형으로/계단식으로> 증가했고, CPU 사용률은 <N%> 수준으로 안정적이었다.
동일 조건으로 <2>회 반복 실행했을 때 종료 시점은 각각 <N분 N초>, <N분 N초> 로 재현된다.

## 2. Evidence & Logs (증거 자료)

### 2-1. monitor.sh 관제 로그 — 메모리 상승 추이

파일: [`docs/evidence/oom/oom-before-monitor.log`](../evidence/oom/oom-before-monitor.log)

```
<[시각] PROCESS:… CPU:…% MEM:…% RSS:…MB … — 시작, 25%, 50%, 75%, 종료 직전 등 5~8개 시점 발췌>
```

<!-- 가능하면 RSS 를 시간축으로 그린 그래프/스크린샷. 없으면 위 발췌만으로도 요건 충족. -->
![메모리 상승 추이](../evidence/oom/01-rss-trend-before.png)

### 2-2. 프로그램 실행 로그 — 종료 직전/직후

파일: [`docs/evidence/oom/oom-before-app.log`](../evidence/oom/oom-before-app.log)

```
<종료 직전 5줄 + 종료 메시지 ("Memory limit exceeded…", "SELF-TERMINATED…" 류의 실제 문구) >
```

### 2-3. 시스템 도구 출력

```
# top -b -p <PID> (종료 약 1분 전)   파일: docs/evidence/oom/top-before.txt
<PID USER … VIRT RES SHR S %CPU %MEM TIME+ COMMAND 줄>

# ps -o pid,rss,vsz,%mem,nlwp,stat,etime,cmd -p <PID>
<출력>

# free -m (종료 직전)
<출력>
```

### 2-4. 종료 요약

파일: [`docs/evidence/oom/oom-before-summary.txt`](../evidence/oom/oom-before-summary.txt)

```
exit_code: <137>  → <SIGKILL(9)>
alive:     <N>s
```

## 3. Root Cause Analysis (원인 분석)

<!-- 증거 → 추론 → OS 원리 순서. "바이너리 내부 코드" 를 아는 것처럼 쓰지 않는다. 관측으로 뒷받침되는 추론만. -->

**관측 사실.** (1) RSS 가 시간에 비례해 단조 증가하고 감소 구간이 없다. (2) CPU 는 안정적이므로 연산량 증가가 아니라 보유 데이터 증가다. (3) 종료 메시지가 애플리케이션 로그로 출력되었고 종료 코드가 <137> 이다. 즉 커널 OOM killer(`dmesg` 에 `Out of memory` 기록 없음 — 확인: `<dmesg 결과 또는 컨테이너라 확인 불가>`)가 아니라 **애플리케이션 자체의 MemoryGuard 정책**이 임계값 도달을 감지하고 스스로 종료했다.

**추론.** 애플리케이션이 작업 중 생성한 데이터를 힙(heap)에 누적하고 해제하지 않는 메모리 누수(memory leak) 가 있다. 가비지 컬렉션이 있는 런타임이라도 살아 있는 참조(리스트·캐시·딕셔너리 등)에 매달린 객체는 회수되지 않으므로 RSS 가 계속 늘어난다.

**OS 동작 원리.**
- 프로세스 가상 메모리는 text/data/bss/heap/stack 으로 나뉘며, 힙은 `brk`/`mmap` 으로 늘어난다. 할당된 페이지가 실제로 쓰이면 물리 페이지가 매핑되어 RSS(Resident Set Size) 가 증가한다. 관제의 `RSS` 와 `%MEM` 이 그것이다.
- 물리 메모리가 고갈되면 커널은 스왑으로 페이지를 내보내 시스템 전체가 느려지고(thrashing), 그래도 부족하면 OOM killer 가 `oom_score` 가 높은 프로세스를 SIGKILL 한다. 이 앱의 MemoryGuard 는 그 전에 **자기 프로세스만** 종료해 다른 프로세스를 보호하는 정책이다.
- SIGKILL(9) 은 핸들러로 가로챌 수 없어 즉시 종료되지만 정리 작업을 할 수 없다. 종료 코드 128+9=137 이 그 증거다. <실제 코드가 143 이면 SIGTERM 으로 수정>

## 4. Workaround & Verification (조치 및 검증)

**조치.** 환경변수 `MEMORY_LIMIT` 을 <128> → <512> 로 상향 (`scripts/run-scenario.sh oom-after MEMORY_LIMIT=512 …`). 그 외 변수는 동일.

**Before & After.**

| 항목 | Before `MEMORY_LIMIT=<128>` | After `MEMORY_LIMIT=<512>` |
|---|---|---|
| 생존 시간 | <N분 N초> | <N분 N초 / 30분 이상 생존 후 수동 종료> |
| 종료 코드 / 시그널 | <137 / SIGKILL> | <137 / 없음(수동)> |
| 종료 직전 RSS | <N>MB | <N>MB |
| 메모리 증가 속도 | <N> MB/분 | <N> MB/분 (동일 → 누수 자체는 그대로) |
| 종료 로그 | `<문구>` | `<문구 / 없음>` |

증거: [`oom-after-monitor.log`](../evidence/oom/oom-after-monitor.log), [`oom-after-app.log`](../evidence/oom/oom-after-app.log), [`oom-after-summary.txt`](../evidence/oom/oom-after-summary.txt)

**해석.** 한도를 올리면 생존 시간이 <N배> 늘지만 증가 속도는 같다. 즉 임계값 조정은 **임시 조치**이며 누수는 남아 있다.

**근본 해결 제안 (선택).**
- 작업 완료 시 보유 데이터 해제(또는 상한이 있는 캐시/큐로 교체) 하도록 애플리케이션 수정.
- 운영에서는 cgroup `memory.max`(또는 `docker --memory`) 로 외부 상한을 걸고, RSS 추이를 알림으로 감시해 재시작을 자동화.
