# Linux 장애 진단 랩

프로세스가 느려지거나 멈췄을 때 뭘 먼저 볼지 연습하려고 만든 랩. 모의 앱으로 메모리 증가, CPU 과점유, 데드락을 재현할 수 있다. 이미 돌아가는 프로세스는 PID만 알면 따로 관찰할 수 있다.

## 돌려보기

Windows나 macOS라면 Docker Desktop을 켠다. 이 폴더에서 다음 두 줄을 실행한다.

```sh
docker compose -f docker/compose.yml up -d --build
docker compose -f docker/compose.yml exec lab bash
```

컨테이너 안에서 처음 한 번:

```bash
chmod +x scripts/*.sh scripts/rehearsal/*.sh scripts/rehearsal/mock-agent-leak-app
[ -f scripts/env.sh ] || cp scripts/env.example.sh scripts/env.sh
source scripts/env.sh
scripts/setup-agent-home.sh
```

비교하고 싶은 실험을 하나씩 돌린다.

```bash
scripts/rehearsal/rehearse.sh leak before MEMORY_LIMIT=64
scripts/rehearsal/rehearse.sh cpu before CPU_MAX_OCCUPY=20
scripts/rehearsal/rehearse.sh deadlock before MULTI_THREAD_ENABLE=true
```

로그는 실행할 때마다 `docs/evidence/rehearsal/` 아래 새 폴더에 쌓인다. 먼저 `*-summary.txt`에서 종료 이유를 보고, 해당 시각의 `*-app.log`와 `*-monitor.log`를 맞춰 본다.

교착 실험은 앱이 멈춘 채로 남는다. 다른 터미널에서 같은 컨테이너에 들어가 아래 명령의 `1234`를 실행 화면에 나온 PID로 바꾼다. 결과를 받은 뒤 첫 터미널에서 Ctrl+C를 누른다.

```bash
EVIDENCE_DIR=docs/evidence/rehearsal scripts/collect-deadlock-evidence.sh 1234 5 3
```

비교할 때는 `after`로 실행하고 설정은 하나만 바꾼다. 예를 들어 데드락에서는 `MULTI_THREAD_ENABLE=true`를 그대로 두고 명령 앞에 `MOCK_LOCK_ORDERED=true`를 붙이면, 두 워커가 같은 순서로 잠금을 잡았을 때 어떻게 되는지 볼 수 있다. 메모리나 CPU 실험이 계속 돌아가면 정해 둔 시간까지만 보고 Ctrl+C로 끝낸다.

## 이미 떠 있는 프로세스 보기

대상 프로세스가 보이는 Linux 셸에서 실행한다. 컨테이너 안에 있는 프로세스라면 같은 컨테이너에 접속해서 PID를 확인한다.

```bash
ps -eo pid,comm
python3 scripts/diagnose_process.py 1234 --samples 30 --interval 2
```

`diagnostics/` 아래에 실행별 폴더가 생긴다. `samples.csv`에는 시각, 프로세스 상태, CPU, RSS, 스레드 수가 찍힌다. CPU는 첫 줄이 비어 있고, 두 번째 줄부터 직전 표본과 비교한 값이 들어간다. 코어 하나가 100%다. `summary.json`에서는 기록한 표본 수와 최대값, 수집을 끝낸 이유를 볼 수 있다.

수집기는 `/proc`만 읽는다. 대상이 중간에 종료되거나 같은 PID가 다른 프로세스에 넘어가면 그 지점까지의 기록을 남긴다. 다른 사용자의 프로세스는 시스템 설정에 따라 읽지 못할 수 있다.

## 기록할 때 참고

- [관찰 체크리스트](docs/guide/01-observation-checklist.md) · [진단 노트](docs/diagnostics-notes.md)
- [기록 템플릿](docs/issues/) · [별도 바이너리로 실행하는 법](docs/guide/00-binary-diagnostics.md)

컨테이너 정리는 호스트에서 `docker compose -f docker/compose.yml down`.

