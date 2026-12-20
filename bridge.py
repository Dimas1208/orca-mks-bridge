"""Status and basic control page for an MKS WiFi printer, for Orca's "Device UI" field."""
from __future__ import annotations
import argparse
import json
import re
import socket
import threading
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

# Status polling sends only these read-only queries.
COMMANDS = ("M105", "M997", "M994", "M992", "M27")
CACHE_SECONDS = 4.0
MAX_NOZZLE, MAX_BED = 260, 110
MIN_EXTRUDE_TEMP = 180
JOG_STEPS = (0.1, 1, 10, 50)
FEED_XY, FEED_Z, FEED_E = 3000, 600, 600
FILAMENT_MM = (10, 50, 100)
DRIVE = "1:/"  # FlyingBear Ghost: files live on the 1:/ drive (as in the Cura plugin)
DONE_PROGRESS = 95

PAGE = (Path(__file__).parent / "page.html").read_text(encoding="utf-8")


def parse(text: str) -> dict[str, Any]:
    """Turn raw MKS replies into a status dict; missing values are None."""
    def temps(label: str) -> list[float] | None:
        m = re.search(rf"\b{label}:\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", text)
        return [float(m[1]), float(m[2])] if m else None

    state = re.search(r"M997 (IDLE|PRINTING|PAUSE)", text)
    name = re.search(r"M994 [^\r\n]*/([^/\r\n;]+);", text)
    elapsed = re.search(r"M992 (\d+):(\d+):(\d+)", text)
    progress = re.search(r"M27 (\d+)", text)
    return {
        "state": {"IDLE": "idle", "PRINTING": "printing", "PAUSE": "paused"}[state[1]] if state else None,
        "file": name[1] if name else None,
        "elapsed": int(elapsed[1]) * 3600 + int(elapsed[2]) * 60 + int(elapsed[3]) if elapsed else None,
        "progress": int(progress[1]) if progress else None,
        "nozzle": temps("T0") or temps("T"),
        "bed": temps("B"),
    }


def query(host: str, port: int = 8080, timeout: float = 8.0) -> dict[str, Any]:
    """Ask the printer once over a short-lived connection, so it is not held busy."""
    received = b""
    try:
        with socket.create_connection((host, port), timeout=timeout) as conn:
            conn.sendall("".join(f"{c}\r\n" for c in COMMANDS).encode())
            conn.settimeout(0.5)
            deadline = time.monotonic() + timeout
            # The M105 temperature line arrives last, after the M27 reply.
            while time.monotonic() < deadline and not (
                    re.search(rb"M27 \d+\r?\n", received) and re.search(rb"\bT0?:\s*[\d.]+\s*/", received)):
                try:
                    chunk = conn.recv(1024)
                except socket.timeout:  # not TimeoutError on Python 3.9
                    continue
                if not chunk:
                    break
                received += chunk
    except OSError as exc:
        return {"error": f"Принтер недоступен: {exc}"}
    if not received:
        return {"error": "Принтер не ответил (возможно, занят Cura)"}
    return parse(received.decode("utf-8", "replace"))


class Journal:
    """Print history built from status polls; a job is closed when the printer goes idle."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.state_path = path.with_name(path.name + ".current") if path else None
        self.current: dict[str, Any] | None = None
        if self.state_path and self.state_path.exists():
            try:
                saved = json.loads(self.state_path.read_text(encoding="utf-8"))
            except ValueError:
                saved = None
            # a record without these fields would crash update(): treat it as "no print"
            if isinstance(saved, dict) and all(k in saved for k in ("file", "started", "elapsed", "progress", "seen")):
                self.current = saved

    def update(self, status: dict[str, Any], now: float | None = None) -> None:
        """Feed one status; errors and unknown states change nothing."""
        now = time.time() if now is None else now
        state, cur = status.get("state"), self.current
        if status.get("error") or state is None:
            return
        if state in ("printing", "paused") and status.get("file") and status.get("elapsed") is not None:
            elapsed = status["elapsed"]
            if cur is None or cur["file"] != status["file"] or elapsed < cur["elapsed"] - 5:
                if cur:
                    self._close()  # the previous job ended unseen
                cur = {"file": status["file"], "started": int(now - elapsed)}
            cur.update(elapsed=elapsed, progress=status.get("progress") or 0, seen=int(now))
            self.current = cur
            self._save()
        elif state == "idle" and cur:
            self._close()

    def _save(self) -> None:
        if self.state_path:
            self.state_path.write_text(json.dumps(self.current), encoding="utf-8")

    def _close(self) -> None:
        cur, self.current = self.current, None
        if self.path and cur:
            rec = {"file": cur["file"], "started": cur["started"], "ended": cur["seen"],
                   "duration": cur["elapsed"], "progress": cur["progress"],
                   "result": "done" if cur["progress"] >= DONE_PROGRESS else "stopped"}
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if self.state_path:
            self._save()  # current is None now: "null" marks "no print"; no delete (plugins may not delete files)

    def recent(self, count: int = 50) -> list[dict[str, Any]]:
        """Newest first."""
        if not self.path or not self.path.exists():
            return []
        records: list[dict[str, Any]] = []
        for line in reversed(self.path.read_text(encoding="utf-8").splitlines()):
            try:
                rec = json.loads(line)
            except ValueError:  # a line cut short by a power loss must not hide the rest
                continue
            if isinstance(rec, dict):
                records.append(rec)
            if len(records) == count:
                break
        return records


def _number(value: Any, low: float, high: float, name: str) -> int:
    """Validate a whole-number setting from the page."""
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{name}: допустимо {low}–{high}")
    return value


def build(action: str, params: dict[str, Any], status: dict[str, Any]) -> list[str]:
    """Build G-code lines for a whitelisted action.

    Raises PermissionError unless the printer is known to be idle, ValueError
    for anything outside the allowed values.
    """
    if status.get("state") != "idle":
        raise PermissionError("Управление доступно только когда принтер в ожидании")
    if action == "preheat":
        lines = []
        if "nozzle" in params:
            lines.append(f"M104 S{_number(params['nozzle'], 0, MAX_NOZZLE, 'сопло')}")
        if "bed" in params:
            lines.append(f"M140 S{_number(params['bed'], 0, MAX_BED, 'стол')}")
        if not lines:
            raise ValueError("Не указана температура")
        return lines
    if action == "cooldown":
        return ["M104 S0", "M140 S0"]
    if action == "home":
        axes = {"xy": "G28 X Y", "z": "G28 Z", "all": "G28"}.get(params.get("axes"))
        if axes is None:
            raise ValueError("Неизвестные оси")
        return [axes]
    if action == "jog":
        axis, dist = params.get("axis"), params.get("dist")
        if axis not in ("x", "y", "z") or isinstance(dist, bool) or not isinstance(dist, (int, float)):
            raise ValueError("Неверное движение")
        if abs(dist) not in JOG_STEPS:
            raise ValueError("Недопустимый шаг")
        feed = FEED_Z if axis == "z" else FEED_XY
        return ["G91", f"G0 {axis.upper()}{dist:g} F{feed}", "G90"]
    if action == "filament":
        direction, mm = params.get("dir"), params.get("mm")
        if direction not in ("load", "unload") or mm not in FILAMENT_MM:
            raise ValueError("Неверные параметры филамента")
        nozzle = status.get("nozzle")
        if not nozzle or nozzle[0] < MIN_EXTRUDE_TEMP:
            raise ValueError(f"Сопло холоднее {MIN_EXTRUDE_TEMP} °C — сначала нагрейте")
        sign = "" if direction == "load" else "-"
        return ["G91", f"G1 E{sign}{mm} F{FEED_E}", "G90"]
    raise ValueError("Неизвестное действие")


def list_files(host: str, port: int, timeout: float = 6.0) -> tuple[list[str] | None, str | None]:
    """Read the SD card listing (M20); returns (names, error)."""
    received = b""
    try:
        with socket.create_connection((host, port), timeout=timeout) as conn:
            conn.sendall(b"M20\r\n")
            conn.settimeout(0.5)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline and b"End file list" not in received:
                try:
                    chunk = conn.recv(2048)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                received += chunk
    except OSError as exc:
        return None, f"Принтер недоступен: {exc}"
    text = received.decode("utf-8", "replace")
    if "Begin file list" not in text or "End file list" not in text:
        return None, "Принтер не прислал список файлов"
    body = text.split("Begin file list", 1)[1].split("End file list", 1)[0]
    names = [line.strip() for line in body.splitlines()]
    return [n for n in names if n.lower().endswith((".gcode", ".gco", ".g"))], None


def file_action(action: str, name: Any, files: list[str]) -> list[str]:
    """G-code for starting or deleting a file; the name must be one the printer listed."""
    if not isinstance(name, str) or name not in files:
        raise ValueError("Такого файла нет на карте")
    if action == "print_file":
        return [f"M23 {DRIVE}{name}", "M24"]
    return [f"M30 {name}"]


def send(host: str, port: int, lines: list[str], timeout: float = 3.0, gap: float = 0.0) -> str | None:
    """Send G-code lines (one write, or one per line with a pause); return an error text or None."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as conn:
            if gap:
                for line in lines:
                    conn.sendall(f"{line}\r\n".encode())
                    time.sleep(gap)
            else:
                conn.sendall("".join(f"{line}\r\n" for line in lines).encode())
            conn.settimeout(1.0)
            try:
                conn.recv(1024)
            except socket.timeout:
                pass
    except OSError as exc:
        return f"Принтер недоступен: {exc}"
    return None


class Service:
    """Printer operations shared by the HTTP bridge and the Orca plugin: every call returns (code, data)."""

    def __init__(self, printer: str, printer_port: int, history_path: Path | None = None) -> None:
        self.printer, self.port = printer, printer_port
        self.lock = threading.Lock()
        self.cache: dict[str, Any] = {"at": 0.0, "data": None}
        self.journal = Journal(history_path)

    def status(self) -> tuple[int, dict[str, Any]]:
        with self.lock:
            cache = self.cache
            if cache["data"] is None or time.monotonic() - cache["at"] > CACHE_SECONDS:
                fresh = query(self.printer, self.port)
                old = cache["data"] or {}
                # While heating the firmware answers M105 late: keep the last known values.
                for key in ("nozzle", "bed"):
                    if not fresh.get("error") and fresh.get(key) is None and old.get(key):
                        fresh[key] = old[key]
                cache["data"] = fresh
                cache["at"] = time.monotonic()
                self.journal.update(fresh)
            return 200, cache["data"]

    def files(self) -> tuple[int, dict[str, Any]]:
        """SD listing; M20 is sent only after a fresh status says idle."""
        with self.lock:
            status = query(self.printer, self.port)
            self.journal.update(status)
            if status.get("error"):
                return 502, {"error": status["error"]}
            if status.get("state") != "idle":
                return 409, {"error": "Файлы доступны только когда принтер в ожидании"}
            names, err = list_files(self.printer, self.port)
            self.cache["data"] = None
        return (502, {"error": err}) if err else (200, {"files": names})

    def history(self) -> tuple[int, dict[str, Any]]:
        with self.lock:
            return 200, {"history": self.journal.recent(), "current": self.journal.current}

    def command(self, req: Any) -> tuple[int, dict[str, Any]]:
        """Run one whitelisted action; works only on a fresh idle status."""
        try:
            req = dict(req)
            action = req.pop("action")
        except (ValueError, KeyError, AttributeError, TypeError):
            return 400, {"error": "Неверный запрос"}
        with self.lock:
            status = query(self.printer, self.port)  # fresh state, never the cache
            self.journal.update(status)
            try:
                if action in ("print_file", "delete_file"):
                    if status.get("state") != "idle":
                        raise PermissionError("Файлы доступны только когда принтер в ожидании")
                    names, list_err = list_files(self.printer, self.port)
                    if list_err:
                        return 502, {"error": list_err}
                    lines = file_action(action, req.get("name"), names or [])
                else:
                    lines = build(action, req, status)
            except PermissionError as exc:
                return 409, {"error": str(exc)}
            except ValueError as exc:
                return 400, {"error": str(exc)}
            err = send(self.printer, self.port, lines, gap=0.3 if action == "print_file" else 0.0)
            self.cache["data"] = None
        return (502, {"error": err}) if err else (200, {"ok": True})


def make_server(printer: str, printer_port: int, listen_port: int,
                history_path: Path | None = None) -> ThreadingHTTPServer:
    """Build the local HTTP server around Service."""
    service = Service(printer, printer_port, history_path)

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code: int, body: bytes, kind: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data: dict[str, Any]) -> None:
            self._reply(code, json.dumps(data).encode(), "application/json")

        def _host_ok(self) -> bool:
            port = self.server.server_address[1]
            return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def do_POST(self) -> None:
            # A page on another site cannot add this header without a CORS
            # preflight, which this server never approves.
            if self.path != "/cmd" or not self._host_ok() or self.headers.get("X-Bridge") != "1":
                return self._json(403, {"error": "Запрещено"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                req = json.loads(self.rfile.read(min(length, 4096)))
            except ValueError:
                return self._json(400, {"error": "Неверный запрос"})
            self._json(*service.command(req))

        def do_GET(self) -> None:
            if not self._host_ok():
                return self._json(403, {"error": "Запрещено"})
            routes = {"/status": service.status, "/files": service.files, "/history": service.history}
            if self.path in routes:
                return self._json(*routes[self.path]())
            self._reply(200, PAGE.encode(), "text/html; charset=utf-8")

        def log_message(self, *args: Any) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", listen_port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("printer", help="printer IP address")
    ap.add_argument("--listen", type=int, default=8899)
    args = ap.parse_args()
    make_server(args.printer, 8080, args.listen,
                history_path=Path(__file__).with_name("history.jsonl")).serve_forever()
