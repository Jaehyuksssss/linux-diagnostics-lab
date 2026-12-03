# [Bug] Deadlock - <멀티스레드 활성 시 워커 스레드 간 교착상태로 프로세스 무응답>

<!-- 작성 지침 (완성본에서는 지운다)
- "살아 있지만 멈춤" 은 두 시점 이상의 비교로만 증명된다. collect-deadlock-evidence.sh 의 샘플 1~3 을 모두 쓴다.
- 무한 루프(R 상태, CPU 높음) 와의 구분을 반드시 쓴다.
- 마지막 로그에서 "누가 무엇을 쥐고 무엇을 기다리는가" 표를 만들고 순환을 보인다.
-->

| 항목 | 값 |
|---|---|
| 장애 유형 | Deadlock (멀티스레드 자원 순환 대기) |
| 발생 일시 | <YYYY-MM-DD HH:MM:SS> (마지막 로그 시각 기준) |
| 실행 환경 | <…> |
| 바이너리 / 계정 | <…> |
| 적용 환경변수 | `MULTI_THREAD_ENABLE=<true>` `MEMORY_LIMIT=<512>` `CPU_MAX_OCCUPY=<100>` |
| 영향 | 프로세스는 살아 있으나(PID <N>) <N분> 이상 작업 진행·로그 기록 없음. 포트 15034 는 <리슨 유지/응답 없음> |

## 1. Description (현상 설명)

`MULTI_THREAD_ENABLE=true` 로 실행하면 <N분 N초> 까지는 워커 스레드 <N>개가 번갈아 작업 로그를 남기다가, <HH:MM:SS> 의 `<마지막 로그 문구>` 를 끝으로 로그가 완전히 멈춘다.
프로세스는 종료되지 않고 PID <N> 으로 남아 있으며, 이후 <N분> 동안 CPU 는 0%, RSS 는 <N>MB 로 변화가 없다. <Ctrl-C(SIGTERM) 에 반응하지 않아 5초 후 SIGKILL 로 정리했다 / SIGTERM 으로 종료되었다>.

## 2. Evidence & Logs (증거 자료)

증거 묶음: [`docs/evidence/deadlock/evidence-<시각>.txt`](../evidence/deadlock/evidence-<시각>.txt) (`scripts/collect-deadlock-evidence.sh agent-leak-app 30 3` 산출, 30초 간격 3회 샘플)

### 2-1. PID 존재

```
$ ps -ef | grep agent-leak-app
<출력>
$ pstree -p <PID>
<출력 — 스레드 {…} 들이 보임>
```

### 2-2. CPU/MEM 변화 정체 — 시간차 샘플

```
# evidence-*.txt 3-1 ~ 3-3 에서 옮김     샘플1 (HH:MM:SS)   샘플2 (+30s)   샘플3 (+60s)
State:                                  <S (sleeping)>     <S>            <S>
Threads:                                <N>                <N>            <N>
VmRSS:                                  <N kB>             <N kB>         <N kB>
ctxt_switches(all threads):             <N>                <N>            <N>     ← 증가 없음
```

```
# 스레드별 (샘플 2, 3 의 cpu_since_prev 는 샘플 사이 30초 동안 쓴 CPU 초)
tid       state  wchan                      cpu_ticks   cpu_since_prev(s)
<메인>    S      <wchan>                    <N>         0.00
<워커1>   S      futex_<…>                  <N>         0.00
<워커2>   S      futex_<…>                  <N>         0.00
# top -H 두 번째 프레임: 스레드별 %CPU 모두 0.0
```

![top -H 정체](../evidence/deadlock/01-top-H-stalled.png)

관제 로그 [`deadlock-before-monitor.log`](../evidence/deadlock/deadlock-before-monitor.log): <HH:MM:SS> 이후 <N>개 샘플에서 `CPU:0% RSS:<N>MB THR:<N>` 동일.

### 2-3. 로그 기록 정지

```
$ ls -l --time-style=full-iso <AGENT_LOG_DIR>/<로그파일>     # mtime <HH:MM:SS>
$ date                                                     # 현재 <HH:MM:SS> → <N분> 경과
$ tail -n 20 <로그파일>
<마지막 20줄 — "WAITING…", "BLOCKED…" 류 실제 문구 포함>
```

## 3. Root Cause Analysis (원인 분석)

**관측 사실.** (1) PID 존재, 상태 `S`, 모든 스레드 CPU 0%, RSS·컨텍스트 스위치 정체 → 실행도 대기도 아닌 **영구 수면**. (2) 워커 스레드의 커널 대기 지점이 `futex_*` → 사용자 공간 락(mutex) 획득 대기. <wchan 이 0 으로만 나왔다면 이 항목 대신 "상태 S + CPU 0 + 컨텍스트 스위치 불변" 으로 논증> (3) 마지막 로그가 서로 다른 스레드가 서로 다른 자원을 기다린다고 기록.

**무한 루프와의 구분.** 무한 루프(라이브락 포함)라면 상태 `R`, CPU 가 높고 컨텍스트 스위치가 계속 증가한다. 여기서는 정반대이므로 "바쁘게 도는 것" 이 아니라 "기다리다 멈춘 것" 이다.

**순환 대기 추론 (마지막 로그 근거).**

| 스레드 | 보유 자원 (로그 근거) | 대기 자원 (로그 근거) |
|---|---|---|
| <Worker-1> | <Lock-A> — `<… acquired A 류 문구>` | <Lock-B> — `<… WAITING B 류 문구>` |
| <Worker-2> | <Lock-B> — `<…>` | <Lock-A> — `<…>` |

<Worker-1> 은 B 를 쥔 <Worker-2> 를, <Worker-2> 는 A 를 쥔 <Worker-1> 을 기다린다. 어느 쪽도 자기 자원을 놓지 않으므로 **순환 대기** 가 완성되어 둘 다 영원히 진행하지 못한다.

**교착상태 4조건과의 대응.**

| 조건 | 이 장애에서의 충족 근거 |
|---|---|
| 상호 배제 (Mutual Exclusion) | 락 A/B 는 한 번에 한 스레드만 보유 (`futex` 대기가 그 증거) |
| 점유 대기 (Hold and Wait) | 각 워커가 하나를 쥔 채 다른 하나를 요청 (표) |
| 비선점 (No Preemption) | OS 나 런타임이 보유 중인 락을 강제로 빼앗지 않음. 로그에 해제 기록 없음 |
| 순환 대기 (Circular Wait) | Worker-1 → B → Worker-2 → A → Worker-1 |

네 조건이 동시에 성립해야 교착상태가 발생하며, 그 중 하나만 깨도 예방된다 (예: 락 획득 순서 고정으로 순환 대기 제거, `try-lock`+타임아웃으로 점유 대기 제거).

## 4. Workaround & Verification (조치 및 검증)

**조치.** `MULTI_THREAD_ENABLE` 을 `true` → `false` 로 변경해 재실행. 그 외 동일.

| 항목 | Before `MULTI_THREAD_ENABLE=true` | After `MULTI_THREAD_ENABLE=false` |
|---|---|---|
| 스레드 수 (`Threads:`) | <N> | <N> |
| 마지막 로그 이후 정체 | <N분> 이상 (관찰 종료까지) | 정체 없음 — 로그 <N>줄/분 유지 |
| 워커 wchan | `futex_*` | <`hrtimer_nanosleep` 등 / 해당 없음> |
| 작업 완료 여부 | 미완료 | <완료 / 계속 진행> |
| 프로세스 종료 방식 | summary: `stopped_by_user: 1 (<SIGTERM / SIGTERM(무응답)→SIGKILL>)` | <자연 종료 / 다른 정책에 의한 종료 / 수동> |

증거: [`deadlock-after-app.log`](../evidence/deadlock/deadlock-after-app.log), [`deadlock-after-monitor.log`](../evidence/deadlock/deadlock-after-monitor.log)

**해석.** 단일 스레드에서는 자원을 동시에 경쟁하는 주체가 없어 점유 대기·순환 대기가 성립할 수 없다. 데드락은 사라지지만 병렬성도 사라지므로 **회피책이지 해결책이 아니다**.

**근본 해결 제안 (선택).**
- 모든 스레드가 락을 같은 전역 순서(A → B)로만 획득하도록 규약화 (순환 대기 제거).
- 두 번째 락은 타임아웃 있는 `try-lock` 으로 얻고 실패 시 첫 락을 놓고 재시도 (점유 대기 제거).
- 운영에서는 "로그 mtime 이 N분 이상 갱신되지 않으면 경보 + 스레드 덤프 수집" 하는 외부 워치독.
