# agent-leak-app 실습용 격리 리눅스 환경.
# macOS 호스트에서는 바이너리를 직접 실행할 수 없으므로 이 컨테이너 안에서 실행한다.
# Apple Silicon → arm64 컨테이너 + agent-app-leak-arm64, Intel → x86 컨테이너 + agent-app-leak-x86.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      procps htop psmisc iproute2 file unzip less vim-tiny python3 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY scripts/ /opt/lab/scripts/
COPY web/ /opt/lab/web/
RUN chmod +x /opt/lab/scripts/*.sh /opt/lab/scripts/rehearsal/*.sh \
      /opt/lab/scripts/rehearsal/mock-agent-leak-app

# ubuntu:24.04 에는 uid 1000 'ubuntu' 계정이 이미 있다. 그대로 일반 사용자로 쓴다 (root 실행 금지 조건).
USER ubuntu
WORKDIR /work
ENV AGENT_HOME=/home/ubuntu/agent-home
CMD ["bash"]
