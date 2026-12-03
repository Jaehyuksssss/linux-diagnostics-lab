const byId = (id) => document.getElementById(id);
const input = byId("command");
const start = byId("start");
const stop = byId("stop");
const log = byId("log");
const error = byId("error");
let current = { status: "idle" };
let online = false;
let changing = false;
let requestVersion = 0;

for (const button of document.querySelectorAll("[data-command]")) {
  button.addEventListener("click", () => {
    input.value = button.dataset.command;
    input.focus();
    if (input.value.includes("PID")) {
      input.setSelectionRange(input.value.indexOf("PID"), input.value.indexOf("PID") + 3);
    }
  });
}

function chart(id, values, color) {
  const canvas = byId(id);
  const scale = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  ctx.strokeStyle = "#303c4c";
  ctx.beginPath();
  ctx.moveTo(0, height - 3);
  ctx.lineTo(width, height - 3);
  ctx.stroke();
  if (!values.some(Number.isFinite)) return;

  const peak = Math.max(1, ...values.filter(Number.isFinite));
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.lineWidth = 2;
  let previous = null;
  for (let index = 0; index < values.length; index++) {
    const value = values[index];
    if (!Number.isFinite(value)) {
      previous = null;
      continue;
    }
    const x = 3 + (width - 6) * index / Math.max(values.length - 1, 1);
    const y = height - 3 - (height - 7) * value / peak;
    ctx.beginPath();
    if (previous) {
      ctx.moveTo(...previous);
      ctx.lineTo(x, y);
      ctx.stroke();
    } else {
      ctx.arc(x, y, 2, 0, 2 * Math.PI);
      ctx.fill();
    }
    previous = [x, y];
  }
}

function updateButtons() {
  start.disabled = !online || changing || current.status === "running";
  stop.disabled = !online || changing || current.status !== "running" || Boolean(current.stopReason);
}

function render(run) {
  current = run;
  const status = run.status === "running"
    ? (run.stopReason ? "중단 중" : "실행 중")
    : (run.status === "finished" ? "완료" : "대기 중");
  byId("status").textContent = online ? status : "연결 끊김";
  updateButtons();
  if (!online) return;
  const samples = run.samples || [];
  const latest = samples.at(-1);
  byId("cpu").textContent = latest?.cpu == null ? "—" : `${latest.cpu.toFixed(1)}%`;
  byId("rss").textContent = latest ? `${latest.rss.toFixed(1)} MiB` : "—";
  byId("threads").textContent = latest?.threads ?? "—";
  byId("sample-count").textContent = samples.length ? `표본 ${samples.length}개` : "";
  chart("cpu-chart", samples.map((item) => item.cpu), "#7ee0bb");
  chart("rss-chart", samples.map((item) => item.rss), "#8eafff");
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 24;
  const message = run.log || (run.status === "running" ? "명령을 실행하는 중…" : "명령을 실행하면 여기에 로그가 표시됩니다.");
  if (log.textContent !== message) {
    log.textContent = message;
    if (follow) log.scrollTop = log.scrollHeight;
  }
  const reasons = {
    completed: "관찰 완료", process_exited: "대상 종료", pid_reused: "PID 재사용",
    interrupted: "사용자 중단", sampling_error: "수집 오류", stopped: "사용자 중단",
    timeout: "시간 제한", shutdown: "서버 종료",
  };
  const detail = reasons[run.stopReason || run.summary?.status];
  byId("result").textContent = run.status === "finished"
    ? [detail, run.exitCode == null ? null : `종료 코드 ${run.exitCode}`].filter(Boolean).join(" · ")
    : "";
  const folder = byId("folder");
  folder.hidden = !run.folder;
  folder.textContent = run.folder ? `저장 위치  ${run.folder}` : "";
}

async function readRun() {
  const version = requestVersion;
  try {
    const response = await fetch("/api/run");
    if (!response.ok) throw new Error("서버 연결을 확인하세요.");
    const run = await response.json();
    if (version !== requestVersion) return;
    online = true;
    render(run);
  } catch {
    if (version !== requestVersion) return;
    online = false;
    render(current);
  }
}

async function send(path, payload) {
  changing = true;
  requestVersion++;
  updateButtons();
  error.hidden = true;
  try {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "요청을 처리하지 못했습니다.");
  } catch (cause) {
    error.textContent = cause.message;
    error.hidden = false;
  } finally {
    await readRun();
    changing = false;
    updateButtons();
  }
}

byId("command-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!start.disabled) send("/api/run", { command: input.value });
});
stop.addEventListener("click", () => send("/api/stop", {}));
window.addEventListener("resize", () => render(current));

async function poll() {
  if (!changing) await readRun();
  setTimeout(poll, 1000);
}
poll();
