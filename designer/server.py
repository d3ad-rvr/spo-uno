#!/usr/bin/env python3
"""Private Codespaces server for the student visual designer (stdlib only)."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json, secrets, subprocess, threading, time, os, signal

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "SPOUno"
BACKUPS = ROOT / ".git" / "spo-designer"
# A template copy has a normal .git directory; use home for other layouts.
if not (ROOT / ".git").is_dir():
    BACKUPS = Path.home() / ".spo-designer" / ROOT.name
BACKUPS.mkdir(parents=True, exist_ok=True)
TOKEN = secrets.token_urlsafe(32)
LOCK = threading.RLock()
APP = None
LOG = BACKUPS / "run.log"
FILES = {"xaml": PROJECT / "MainPage.xaml", "cs": PROJECT / "MainPage.xaml.cs",
         "model": BACKUPS / "model.json"}

def stop_app():
    global APP
    if APP and APP.poll() is None:
        try:
            os.killpg(APP.pid, signal.SIGTERM)
            APP.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(APP.pid, signal.SIGKILL)
            APP.wait()
        except ProcessLookupError:
            pass
    APP = None

def snapshot():
    stamp = str(time.time_ns())
    folder = BACKUPS / stamp
    folder.mkdir()
    for key, path in FILES.items():
        if path.exists():
            (folder / key).write_bytes(path.read_bytes())
    return stamp

def save_files(data):
    if not all(isinstance(data.get(k), str) for k in ("xaml", "cs")) or not isinstance(data.get("model"), dict):
        raise ValueError("Неверный формат данных.")
    if len(data["xaml"]) > 300000 or len(data["cs"]) > 300000:
        raise ValueError("Файлы слишком большие.")
    stamp = snapshot()
    for key in ("xaml", "cs", "model"):
        path = FILES[key]
        value = json.dumps(data[key], ensure_ascii=False, indent=2) if key == "model" else data[key]
        tmp = path.with_suffix(path.suffix + ".designer-tmp")
        tmp.write_text(value, encoding="utf-8")
        tmp.replace(path)
    return stamp

class Handler(BaseHTTPRequestHandler):
    def send_json(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        if self.path == "/":
            raw = (Path(__file__).parent / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(raw)
        elif self.path == "/api/token":
            self.send_json({"token": TOKEN})
        elif self.path == "/api/status":
            with LOCK:
                running = APP is not None and APP.poll() is None
                code = APP.poll() if APP is not None else None
                log = ""
                if LOG.exists():
                    with LOG.open("rb") as f:
                        f.seek(max(0, LOG.stat().st_size - 24000))
                        log = f.read().decode("utf-8", errors="replace")
                self.send_json({"running": running, "exitCode": code, "log": log})
        elif self.path == "/api/load":
            with LOCK:
                model = json.loads(FILES["model"].read_text()) if FILES["model"].exists() else None
                self.send_json({"model": model, "xaml": FILES["xaml"].read_text(), "cs": FILES["cs"].read_text()})
        else:
            self.send_error(404)
    def do_POST(self):
        global APP
        if self.headers.get("X-Designer-Token") != TOKEN:
            return self.send_json({"error": "Откройте конструктор заново."}, 403)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 <= n <= 1500000:
                raise ValueError("Слишком большой запрос.")
            data = json.loads(self.rfile.read(n) or b"{}")
            with LOCK:
                if self.path == "/api/save":
                    stamp = save_files(data)
                    return self.send_json({"ok": True, "backup": stamp})
                if self.path == "/api/run":
                    stop_app()
                    with LOG.open("wb") as out:
                        APP = subprocess.Popen(
                            ["dotnet", "run", "--project", str(PROJECT / "SPOUno.csproj"),
                             "-f", "net10.0-browserwasm", "--", "--urls", "http://0.0.0.0:5000"],
                            cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
                    return self.send_json({"ok": True})
                if self.path == "/api/stop":
                    stop_app()
                    return self.send_json({"ok": True})
                if self.path == "/api/restore":
                    stamp = data.get("backup", "")
                    if not isinstance(stamp, str) or not stamp.isdecimal():
                        raise ValueError("Неверный номер резервной копии.")
                    folder = BACKUPS / stamp
                    if not (folder / "xaml").exists() or not (folder / "cs").exists():
                        raise ValueError("Копия не найдена.")
                    snapshot()
                    for k, path in FILES.items():
                        src = folder / k
                        if src.exists():
                            path.write_bytes(src.read_bytes())
                        elif k == "model" and path.exists():
                            path.unlink()
                    return self.send_json({"ok": True})
                return self.send_json({"error":"Неизвестная команда."}, 404)
        except Exception as e:
            return self.send_json({"error": str(e)}, 400)

if __name__ == "__main__":
    print("SPO Designer: порт 8000. Оставляйте порты приватными.", flush=True)
    try:
        ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        with LOCK:
            stop_app()
