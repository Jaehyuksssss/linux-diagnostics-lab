# Linux 장애 진단

메모리 사용량 증가, CPU 과점유, 데드락을 재현하는 Linux 실습용 저장소. 실행 중인 프로세스의 상태도 PID로 기록할 수 있다.

## 웹 화면

저장소 루트에서 컨테이너를 시작한 뒤 [localhost:8080](http://localhost:8080)을 연다.

```sh
docker compose -f docker/compose.yml up -d --build
```

예제 버튼을 누르거나 명령을 직접 입력한다.

```text
leak before MEMORY_LIMIT=64
cpu before CPU_MAX_OCCUPY=20
deadlock before MULTI_THREAD_ENABLE=true
observe 1234 30 2
```

`observe`의 숫자는 컨테이너 안 PID, 표본 수, 수집 간격(초)이다. PID는 `docker compose -f docker/compose.yml exec lab ps -eo pid,comm`으로 확인한다. 로그와 측정값은 실행 중에도 화면에서 볼 수 있다. 실습 작업에는 2분 제한이 있고 중간에 **중단**할 수 있다.

## 터미널 실습

저장소 루트에서 컨테이너를 시작한다. Windows와 macOS에서는 Docker Desktop을 먼저 켠다.

```sh
docker compose -f docker/compose.yml up -d --build
docker compose -f docker/compose.yml exec lab bash
```

컨테이너 안에서 초기 설정을 한다.

```bash
chmod +x scripts/*.sh scripts/rehearsal/*.sh scripts/rehearsal/mock-agent-leak-app
[ -f scripts/env.sh ] || cp scripts/env.example.sh scripts/env.sh
source scripts/env.sh
scripts/setup-agent-home.sh
```

아래 명령은 하나씩 실행한다.

```bash
scripts/rehearsal/rehearse.sh leak before MEMORY_LIMIT=64
scripts/rehearsal/rehearse.sh cpu before CPU_MAX_OCCUPY=20
scripts/rehearsal/rehearse.sh deadlock before MULTI_THREAD_ENABLE=true
```

실행 로그와 종료 요약은 `docs/evidence/rehearsal/`에 저장된다. 데드락을 관찰할 때는 [진단 연습 가이드](docs/guide/03-diagnostics-practice.md)를 참고한다. 실행을 멈추려면 Ctrl+C를 누른다.

## PID로 상태 기록하기

대상 PID가 보이는 Linux 셸에서 `1234`를 실제 PID로 바꿔 실행한다.

```bash
python3 scripts/diagnose_process.py 1234 --samples 30 --interval 2
```

`diagnostics/`에 CPU 사용률, RSS, 스레드 수를 담은 CSV와 수집 요약 JSON이 생긴다.

컨테이너를 정리하려면 호스트에서 `docker compose -f docker/compose.yml down`을 실행한다.
