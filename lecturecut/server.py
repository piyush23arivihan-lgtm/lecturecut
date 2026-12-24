"""Local dashboard server.

Standard library only, so it needs no extra install. It runs on the user's own
machine because that is where the video is - nothing is uploaded anywhere.
"""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .config import DEFAULTS, load_config
from .merge import discover_parts
from .pipeline import Job, STAGE_INFO, process
from .ui import PAGE

log = logging.getLogger("lecturecut.server")

VIDEO_EXT = (".mp4", ".mkv", ".mov", ".avi", ".m4v", ".ts", ".webm", ".flv", ".mts")
ROOT = Path(__file__).resolve().parent.parent


class LogTail(logging.Handler):
    """Keeps the last N log lines so the UI can show a live feed."""

    def __init__(self, n: int = 400):
        super().__init__()
        self.lines: deque[str] = deque(maxlen=n)
        self.seq = 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.seq += 1
            self.lines.append(f"{self.seq}\t{record.getMessage()}")
        except Exception:
            pass

    def since(self, seq: int) -> tuple[int, list[str]]:
        out = []
        for ln in list(self.lines):
            s, _, msg = ln.partition("\t")
            if int(s) > seq:
                out.append(msg)
        return self.seq, out


class State:
    """Everything the dashboard needs to render, behind one lock."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.cancel = False
        self.outdir = ROOT / "reviewed"
        self.jobs: list[dict] = []
        self.error: str | None = None
        self.finished_at: float | None = None

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "running": self.running,
                "cancelling": self.cancel,
                "outdir": str(self.outdir),
                "jobs": [dict(j) for j in self.jobs],
                "error": self.error,
            }


STATE = State()
TAIL = LogTail()


def _find_jobs(target: Path, outdir: Path, batch: bool) -> list[Job]:
    if batch:
        subs = [d for d in sorted(target.iterdir()) if d.is_dir() and not d.name.startswith(".")]
        jobs = []
        if subs:
            for d in subs:
                parts = [p for p in discover_parts(d, "*") if p.suffix.lower() in VIDEO_EXT]
                if parts:
                    jobs.append(Job(name=d.name, parts=parts, outdir=outdir / d.name))
        if not jobs:
            for p in discover_parts(target, "*"):
                if p.suffix.lower() in VIDEO_EXT:
                    jobs.append(Job(name=p.stem, parts=[p], outdir=outdir / p.stem))
        return jobs

    if target.is_dir():
        parts = [p for p in discover_parts(target, "*") if p.suffix.lower() in VIDEO_EXT]
        if not parts:
            return []
        return [Job(name=target.name, parts=parts, outdir=outdir / target.name)]
    return [Job(name=target.stem, parts=[target], outdir=outdir / target.stem)]


def preview_target(path_str: str, batch: bool) -> dict:
    """What would run, without running it - so the UI can show it before Start."""
    target = Path(path_str).expanduser()
    if not target.exists():
        return {"ok": False, "error": "That folder or file does not exist."}
    jobs = _find_jobs(target, STATE.outdir, batch)
    if not jobs:
        return {"ok": False, "error": "No video files found in there."}
    return {
        "ok": True,
        "lectures": [{"name": j.name, "parts": len(j.parts),
                      "files": [p.name for p in j.parts]} for j in jobs],
    }


def _build_cfg(opts: dict) -> dict:
    cfg = load_config(None)
    cfg["render"]["enabled"] = not opts.get("report_only")
    cfg["render"]["preview"] = True            # always: it is how you verify
    cfg["silence"]["threshold"] = float(opts.get("pause", 2.5))
    cfg["words"]["filler_action"] = "cut" if opts.get("cut_fillers") else "review"
    cfg["transcribe"]["model"] = opts.get("model") or "large-v3"
    if opts.get("fast"):
        cfg["transcribe"]["model"] = "small"
        cfg["events"]["enabled"] = False
        cfg["vision"]["enabled"] = False
    if opts.get("device") == "cpu":
        cfg["device"] = "cpu"
        cfg["transcribe"]["compute_type"] = "int8"
        cfg["encoder"] = "libx264"
    return cfg


def _worker(target: Path, batch: bool, opts: dict) -> None:
    cfg = _build_cfg(opts)
    outdir = STATE.outdir
    jobs = _find_jobs(target, outdir, batch)

    with STATE.lock:
        STATE.jobs = [{
            "name": j.name, "parts": len(j.parts), "status": "waiting",
            "stage": "", "label": "", "pct": 0, "summary": None, "error": None,
        } for j in jobs]
        STATE.running = True
        STATE.error = None
        STATE.cancel = False

    def set_job(name: str, **kw) -> None:
        with STATE.lock:
            for j in STATE.jobs:
                if j["name"] == name:
                    j.update(kw)
                    return

    try:
        for job in jobs:
            if STATE.cancel:
                set_job(job.name, status="cancelled")
                continue
            set_job(job.name, status="running", label="Starting", pct=1)

            progress = {"acc": 0.0}

            def on_event(ev: dict) -> None:
                share = STAGE_INFO.get(ev["stage"], ("", 0.0))[1]
                if ev["status"] in ("done", "cached"):
                    progress["acc"] += share
                pct = min(99, int(progress["acc"] * 100))
                set_job(ev["job"], label=ev["label"], stage=ev["stage"], pct=max(pct, 1))

            try:
                summary = process(job, cfg, on_event=on_event)
                set_job(job.name, status="done", pct=100,
                        label="Finished", summary=summary)
            except Exception as exc:
                log.error("[%s] failed: %s", job.name, exc)
                set_job(job.name, status="failed", error=str(exc), label="Failed")
    finally:
        with STATE.lock:
            STATE.running = False
            STATE.cancel = False
            STATE.finished_at = time.time()


def start_run(path_str: str, batch: bool, opts: dict) -> dict:
    if STATE.running:
        return {"ok": False, "error": "Already running."}
    target = Path(path_str).expanduser()
    if not target.exists():
        return {"ok": False, "error": "That folder or file does not exist."}
    if not _find_jobs(target, STATE.outdir, batch):
        return {"ok": False, "error": "No video files found in there."}
    threading.Thread(target=_worker, args=(target, batch, opts), daemon=True).start()
    return {"ok": True}


def pick_folder() -> dict:
    """Native folder picker. Run in a separate process: a Tk dialog inside the
    server thread fights with the event loop on some Windows setups."""
    code = (
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
        "p = filedialog.askdirectory(title='Choose the lecture folder')\n"
        "print(p or '')\n"
    )
    try:
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True,
                              text=True, timeout=300)
        path = (proc.stdout or "").strip().splitlines()
        path = path[-1] if path else ""
        if not path:
            return {"ok": False, "cancelled": True}
        return {"ok": True, "path": path}
    except Exception as exc:
        return {"ok": False, "error": f"Could not open the folder chooser: {exc}"}


def open_in_explorer(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        return {"ok": False, "error": "Not found"}
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------ access

KEY_FILE = ROOT / ".access_key"


def access_key() -> str:
    """Stable per-install key, so the team's bookmark keeps working across
    restarts. Regenerate by deleting the .access_key file."""
    try:
        existing = KEY_FILE.read_text(encoding="utf-8").strip()
        if len(existing) >= 6:
            return existing
    except OSError:
        pass
    import secrets, string
    alphabet = string.ascii_uppercase + string.digits
    alphabet = "".join(c for c in alphabet if c not in "O0I1")   # avoid lookalikes
    key = "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(2))
    try:
        KEY_FILE.write_text(key, encoding="utf-8")
    except OSError:
        pass
    return key


KEY = ""          # set in serve()
LAN = False


def lan_ip() -> str:
    """Best guess at this machine's address on the office network."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))     # no packets are actually sent
        return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        s.close()


def list_dir(path_str: str) -> dict:
    """Folder listing for remote users, who cannot use the native picker
    because that would open a dialog on the server's own screen."""
    try:
        if not path_str:
            # top level: drives on Windows, home and root elsewhere
            roots = []
            if sys.platform.startswith("win"):
                for letter in "CDEFGHIJKLMNOPQRSTUVWXYZAB":
                    d = Path(f"{letter}:\\")
                    if d.exists():
                        roots.append({"name": f"{letter}:", "path": str(d), "videos": 0})
            else:
                for d in (Path.home(), Path("/")):
                    roots.append({"name": str(d), "path": str(d), "videos": 0})
            return {"ok": True, "path": "", "parent": None, "dirs": roots, "videos": 0}

        here = Path(path_str).expanduser().resolve()
        if not here.is_dir():
            return {"ok": False, "error": "Not a folder."}

        dirs = []
        for child in sorted(here.iterdir(), key=lambda c: c.name.lower()):
            try:
                if not child.is_dir() or child.name.startswith("."):
                    continue
                n = sum(1 for f in child.iterdir()
                        if f.is_file() and f.suffix.lower() in VIDEO_EXT)
                dirs.append({"name": child.name, "path": str(child), "videos": n})
            except (PermissionError, OSError):
                continue
        here_videos = sum(1 for f in here.iterdir()
                          if f.is_file() and f.suffix.lower() in VIDEO_EXT)
        parent = str(here.parent) if here.parent != here else ""
        return {"ok": True, "path": str(here), "parent": parent,
                "dirs": dirs, "videos": here_videos}
    except PermissionError:
        return {"ok": False, "error": "No permission to open that folder."}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


# ------------------------------------------------------------------ HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "lecturecut"

    def log_message(self, *a) -> None:      # keep the console quiet
        pass

    # -- access control
    def _is_local(self) -> bool:
        return self.client_address[0] in ("127.0.0.1", "::1")

    def _authorised(self) -> bool:
        if not LAN or self._is_local():
            return True
        q = dict(x.split("=", 1) for x in urlparse(self.path).query.split("&") if "=" in x)
        if unquote(q.get("key", "")) == KEY:
            return True
        if self.headers.get("X-Access-Key") == KEY:
            return True
        cookie = self.headers.get("Cookie") or ""
        return f"lckey={KEY}" in cookie

    def _deny(self) -> None:
        body = (
            "<!DOCTYPE html><meta charset=utf-8>"
            "<title>lecturecut</title>"
            "<body style=\"font:16px system-ui;max-width:420px;margin:12vh auto;"
            "padding:0 20px;line-height:1.6\">"
            "<h2 style=\"margin:0 0 10px\">Access code needed</h2>"
            "<p style=\"color:#666\">Ask whoever set this up for the link with the "
            "access code in it. It looks like:</p>"
            "<p><code>http://&lt;address&gt;:8420/?key=XXXX-XXXX</code></p>"
            "<form onsubmit=\"location.search='?key='+encodeURIComponent(k.value);"
            "return false\"><input id=k placeholder=\"XXXX-XXXX\" "
            "style=\"font:15px ui-monospace;padding:9px 11px;width:170px\">"
            "<button style=\"font:15px system-ui;padding:9px 15px;margin-left:6px\">"
            "Open</button></form></body>"
        ).encode()
        self.send_response(401)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # -- helpers
    def _json(self, obj, code: int = 200) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _html(self, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    def _safe_output_path(self, rel: str) -> Path | None:
        """Only ever serve from inside the output directory."""
        base = STATE.outdir.resolve()
        try:
            target = (base / unquote(rel)).resolve()
            target.relative_to(base)
        except (ValueError, OSError):
            return None
        return target if target.is_file() else None

    def _serve_file(self, path: Path) -> None:
        """With Range support, so video seeking works in the player."""
        size = path.stat().st_size
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        partial = False

        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng.strip())
            if m:
                g1, g2 = m.group(1), m.group(2)
                if g1:
                    start = int(g1)
                    if g2:
                        end = min(int(g2), size - 1)
                elif g2:                       # suffix range: last N bytes
                    start = max(0, size - int(g2))
                if start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                partial = True

        length = end - start + 1
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()

        with path.open("rb") as fh:
            fh.seek(start)
            left = length
            while left > 0:
                chunk = fh.read(min(256 * 1024, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return           # player seeked away; normal
                left -= len(chunk)

    # -- routes
    def do_GET(self) -> None:
        route = urlparse(self.path)
        p = route.path

        if not self._authorised():
            return self._deny()

        if p in ("/", "/index.html"):
            # remember the key so refreshes and video requests carry it
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if LAN and not self._is_local():
                self.send_header("Set-Cookie",
                                 f"lckey={KEY}; Path=/; Max-Age=2592000; SameSite=Lax")
            self.end_headers()
            self.wfile.write(body)
            return

        if p == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return

        if p == "/api/state":
            seq = 0
            q = dict(x.split("=", 1) for x in route.query.split("&") if "=" in x)
            try:
                seq = int(q.get("log_seq", 0))
            except ValueError:
                seq = 0
            new_seq, lines = TAIL.since(seq)
            snap = STATE.snapshot()
            snap["log_seq"] = new_seq
            snap["log"] = lines
            snap["is_local"] = self._is_local()
            snap["lan"] = LAN
            return self._json(snap)

        if p.startswith("/files/"):
            f = self._safe_output_path(p[len("/files/"):])
            if not f:
                return self._json({"error": "not found"}, 404)
            return self._serve_file(f)

        return self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        if not self._authorised():
            return self._json({"ok": False, "error": "Access code needed."}, 401)
        p = urlparse(self.path).path
        body = self._body()

        if p == "/api/pick":
            if not self._is_local():
                return self._json({"ok": False, "error":
                    "The folder chooser only works on the computer running this. "
                    "Use Browse instead."})
            return self._json(pick_folder())

        if p == "/api/browse":
            return self._json(list_dir(body.get("path", "")))

        if p == "/api/preview":
            return self._json(preview_target(body.get("path", ""), bool(body.get("batch"))))

        if p == "/api/start":
            return self._json(start_run(body.get("path", ""), bool(body.get("batch")),
                                        body.get("options") or {}))

        if p == "/api/cancel":
            with STATE.lock:
                STATE.cancel = True
            return self._json({"ok": True})

        if p == "/api/open":
            if not self._is_local():
                return self._json({"ok": False, "error":
                    "That opens a window on the host computer, not yours."})
            return self._json(open_in_explorer(body.get("path", "")))

        if p == "/api/outdir":
            path = (body.get("path") or "").strip()
            if path:
                with STATE.lock:
                    STATE.outdir = Path(path).expanduser()
            return self._json({"ok": True, "outdir": str(STATE.outdir)})

        if p == "/api/quit":
            threading.Thread(target=lambda: (time.sleep(0.4), os._exit(0)),
                             daemon=True).start()
            return self._json({"ok": True})

        return self._json({"error": "not found"}, 404)


def _free_port(preferred: int = 8420) -> int:
    for port in [preferred, 0]:
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            return s.getsockname()[1]
        except OSError:
            continue
        finally:
            s.close()
    return 8420


def serve(port: int | None = None, open_browser: bool = True,
          outdir: Path | None = None, lan: bool = False) -> None:
    root = logging.getLogger("lecturecut")
    root.setLevel(logging.INFO)
    TAIL.setLevel(logging.INFO)
    root.addHandler(TAIL)
    logging.getLogger("ultralytics").setLevel(logging.ERROR)

    if outdir:
        STATE.outdir = Path(outdir).expanduser()
    STATE.outdir.mkdir(parents=True, exist_ok=True)

    global KEY, LAN
    LAN = lan
    KEY = access_key() if lan else ""

    port = port or _free_port()
    host = "0.0.0.0" if lan else "127.0.0.1"
    httpd = ThreadingHTTPServer((host, port), Handler)
    local_url = f"http://127.0.0.1:{port}/"

    print()
    print("  ================================================")
    print("    lecturecut dashboard is running")
    print()
    if lan:
        share = f"http://{lan_ip()}:{port}/?key={KEY}"
        print("    On THIS computer:")
        print(f"      {local_url}")
        print()
        print("    Share this with your team - they open it")
        print("    in any browser on the same WiFi:")
        print()
        print(f"      {share}")
        print()
        print(f"    Access code: {KEY}")
        print("    (saved in .access_key - delete that file to")
        print("     generate a new code)")
        print()
        print("    If Windows asks about the firewall, click")
        print("    Allow access - otherwise nobody can connect.")
    else:
        print(f"    {local_url}")
        print()
        print("    Only this computer can open it.")
        print("    To share with your team, run DASHBOARD_LAN.bat")
    print()
    print("    Keep this window open while you use it.")
    print("    Close it when you are done.")
    print("  ================================================")
    print()

    if open_browser:
        threading.Thread(target=lambda: (time.sleep(0.8), webbrowser.open(local_url)),
                         daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  Stopped.")
