import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import threading
import time
from urllib.parse import urlsplit


WEB = Path(__file__).resolve().parent
SCRIPTS = WEB.parent / "scripts"
WORK = Path("/work")
EVIDENCE = WORK / "docs/evidence/rehearsal"
OBSERVATIONS = WORK / "diagnostics"
PORT = 8080
STATIC = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}
SETTINGS = {"leak": ("MEMORY_LIMIT", 50, 512), "cpu": ("CPU_MAX_OCCUPY", 10, 100)}
DEFAULTS = {"leak": ("64", "256"), "cpu": ("20", "100"), "deadlock": ("true", "false")}
REHEARSE = """source "$1/env.example.sh" && "$1/setup-agent-home.sh" &&
shift && exec "$@"
"""
METRICS = re.compile(r"^\[([^\]]+)\].*?CPU:([\d.]+|NA)%.*?RSS:([\d.]+)MB THR:(\d+)", re.MULTILINE)


def parse_command(command):
    if not isinstance(command, str) or not command.strip() or len(command) > 200:
        raise ValueError("명령을 200자 이내로 입력하세요.")
    mode, *args = shlex.split(command)
    if mode == "observe":
        if not 1 <= len(args) <= 3:
            raise ValueError("사용법: observe PID [표본 수] [간격(초)]")
        pid = args[0]
        count = args[1] if len(args) > 1 else "30"
        interval = args[2] if len(args) > 2 else "2"
        if not re.fullmatch(r"[1-9][0-9]{0,9}", pid):
            raise ValueError("PID는 양의 정수여야 합니다.")
        if not re.fullmatch(r"[1-9][0-9]{0,2}", count) or int(count) > 120:
            raise ValueError("표본 수는 1~120입니다.")
        if not re.fullmatch(r"(?:[0-9]|10)(?:\.[0-9]{1,2})?", interval) or not 0.2 <= float(interval) <= 10:
            raise ValueError("간격은 0.2~10초입니다.")
        if int(count) * float(interval) > 300:
            raise ValueError("관찰 시간은 최대 5분입니다.")
        return (["python3", str(SCRIPTS / "diagnose_process.py"), pid, "-n", count,
                 "-i", interval, "-o", str(OBSERVATIONS)], mode, int(count) * float(interval) + 10)
    if mode not in DEFAULTS or not 1 <= len(args) <= 2 or args[0] not in ("before", "after"):
        raise ValueError("사용법: leak|cpu|deadlock before|after [설정=값]")
    phase = args[0]
    variable = SETTINGS[mode][0] if mode in SETTINGS else "MULTI_THREAD_ENABLE"
    value = DEFAULTS[mode][phase == "after"]
    if len(args) == 2:
        key, _, value = args[1].partition("=")
        if key != variable:
            raise ValueError(f"{mode}에서 바꿀 수 있는 설정은 {variable}입니다.")
    if mode == "deadlock":
        if value not in ("true", "false"):
            raise ValueError("MULTI_THREAD_ENABLE은 true 또는 false입니다.")
    else:
        _, low, high = SETTINGS[mode]
        if not re.fullmatch(r"[1-9][0-9]{0,2}", value) or not low <= int(value) <= high:
            raise ValueError(f"{variable} 범위는 {low}~{high}입니다.")
    return (["bash", "-c", REHEARSE, "lab", str(SCRIPTS),
             str(SCRIPTS / "rehearsal/rehearse.sh"), mode, phase, f"{variable}={value}"], mode, 120)


def tail(path, limit=32_768):
    try:
        with path.open("rb") as stream:
            offset = max(0, stream.seek(0, 2) - limit)
            stream.seek(offset)
            if offset:
                stream.readline()
            return stream.read(limit).decode("utf-8", errors="replace")
    except FileNotFoundError:
        return ""


class Run:
    def __init__(self, command, argv, mode, duration):
        self.command = command
        self.mode = mode
        self.duration = duration
        self.process = subprocess.Popen(
            argv, cwd=WORK, env={**os.environ, "MON_INTERVAL": "1", "LAB_EVIDENCE_ROOT": str(EVIDENCE.parent)},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", start_new_session=True,
        )
        self.lines = []
        self.folder = None
        self.code = None
        self.stop_reason = None
        self.finished = threading.Event()
        self.lock = threading.Lock()
        threading.Thread(target=self.read, daemon=True).start()
        threading.Thread(target=self.watch, daemon=True).start()

    def read(self):
        with self.process.stdout as stream:
            for line in stream:
                with self.lock:
                    self.lines.append(line)
                    self.lines = self.lines[-160:]
                    prefix = "Recording to " if self.mode == "observe" else "이번 실행의 증거 폴더: "
                    if line.startswith(prefix):
                        folder = Path(line.removeprefix(prefix).strip()).resolve()
                        root = OBSERVATIONS if self.mode == "observe" else EVIDENCE
                        if folder.parent == root.resolve():
                            self.folder = folder
        with self.lock:
            self.code = self.process.wait()
            self.finished.set()

    def watch(self):
        if not self.finished.wait(self.duration):
            self.stop("timeout")

    def stop(self, reason="stopped"):
        with self.lock:
            if self.process.poll() is not None or self.stop_reason:
                return
            self.stop_reason = reason
            try:
                self.process.send_signal(signal.SIGINT if self.mode == "observe" else signal.SIGTERM)
            except ProcessLookupError:
                pass
        threading.Thread(target=self.force_stop, daemon=True).start()

    def force_stop(self):
        if not self.finished.wait(15):
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def snapshot(self):
        with self.lock:
            folder, code, reason, lines = self.folder, self.code, self.stop_reason, "".join(self.lines)
        result = {"command": self.command, "status": "running" if code is None else "finished",
                  "exitCode": code, "stopReason": reason, "log": lines, "samples": [], "summary": None}
        if folder is None:
            return result
        try:
            if self.mode == "observe":
                data = tail(folder / "samples.csv", 262_144)
                result["samples"] = [
                    {"time": row["timestamp_utc"], "cpu": float(row["cpu_pct_one_core"]) if row["cpu_pct_one_core"] else None,
                     "rss": float(row["rss_mib"]), "threads": int(row["threads"])}
                    for row in csv.DictReader(io.StringIO(data)) if row.get("threads")
                ]
                summary = tail(folder / "summary.json")
                if summary:
                    result["summary"] = json.loads(summary)
            else:
                for path in folder.glob("*-app.log"):
                    result["log"] += "\n" + tail(path)
                for path in folder.glob("*-monitor.log"):
                    for match in METRICS.finditer(tail(path)):
                        ts, cpu, rss, threads = match.groups()
                        result["samples"].append({"time": ts, "cpu": None if cpu == "NA" else float(cpu),
                                                  "rss": float(rss), "threads": int(threads)})
                for path in folder.glob("*-summary.txt"):
                    for line in tail(path).splitlines():
                        match = re.match(r"^exit_code:\s+(\d+)", line)
                        if match:
                            result["exitCode"] = int(match[1])
        except (OSError, ValueError, KeyError):
            # Files can be between writes. The next poll reads a fresh snapshot.
            pass
        result["folder"] = str(folder.relative_to(WORK))
        return result


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        if self.command != "GET" or self.path != "/api/run" or code != 200:
            super().log_request(code, size)

    def reply(self, status, data, content_type="application/json"):
        if content_type == "application/json":
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def allowed_host(self):
        return self.headers.get("Host") in (f"localhost:{PORT}", f"127.0.0.1:{PORT}", f"[::1]:{PORT}")

    def do_GET(self):
        if not self.allowed_host():
            return self.reply(403, {"error": "localhost에서 열어주세요."})
        path = urlsplit(self.path).path
        if path in STATIC:
            name, content_type = STATIC[path]
            return self.reply(200, (WEB / name).read_bytes(), content_type)
        if path == "/api/run":
            with self.server.lock:
                run = self.server.run
            return self.reply(200, run.snapshot() if run else {"status": "idle"})
        self.reply(404, {"error": "찾을 수 없습니다."})

    def do_POST(self):
        if not self.allowed_host() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
            return self.reply(403, {"error": "이 화면에서 실행하세요."})
        if self.path not in ("/api/run", "/api/stop"):
            return self.reply(404, {"error": "찾을 수 없습니다."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 2048:
                raise ValueError("요청 형식이 올바르지 않습니다.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("요청 형식이 올바르지 않습니다.")
            with self.server.lock:
                run = self.server.run
                if self.path == "/api/stop":
                    if run:
                        run.stop()
                else:
                    if run and not run.finished.is_set():
                        return self.reply(409, {"error": "실행 중인 작업을 먼저 끝내세요."})
                    command = payload.get("command")
                    self.server.run = Run(command, *parse_command(command))
            self.reply(200, {"ok": True})
        except (ValueError, OSError) as exc:
            self.reply(400, {"error": str(exc)})

    def setup(self):
        super().setup()
        self.connection.settimeout(5)


class Server(ThreadingHTTPServer):
    def __init__(self, address):
        super().__init__(address, Handler)
        self.run = None
        self.lock = threading.Lock()


if __name__ == "__main__":
    def shutdown(_signal, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, shutdown)
    with Server(("0.0.0.0", PORT)) as server:
        print(f"Open http://localhost:{PORT}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            if server.run and not server.run.finished.is_set():
                server.run.stop("shutdown")
                server.run.finished.wait(16)
