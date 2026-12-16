
# ---- Orca plugin glue (appended by build_plugin.py) ----
import orca

import json
import re

# Settings and the print journal live in files next to each other in the home folder, so the plugin file
# itself is the same for every printer. No folder is created: Orca lets a plugin write files, not mkdir.
HOME = Path.home()
CONFIG_PATH = HOME / ".orca-mks-printer.json"
HISTORY_PATH = HOME / ".orca-mks-printer-history.jsonl"
DEFAULT_PORT = 8080
HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")

PAGE = r"""@PAGE@"""

# In the plugin page there is no HTTP server: fetch() is replaced by a message round trip to Python.
SHIM = """<script>
(() => {
  const pending = {}; let n = 0;
  orca.onMessage(m => { const done = pending[m.id]; if (done) { delete pending[m.id]; done(m); } });
  window.fetch = (url, opt) => new Promise(resolve => {
    const id = ++n;
    const t = setTimeout(() => { delete pending[id]; resolve({ok: false, status: 504, json: async () => ({error: "Плагин не ответил"})}); }, 25000);
    pending[id] = m => { clearTimeout(t); resolve({ok: m.code < 400, status: m.code, json: async () => m.data}); };
    orca.postMessage({id, url, body: opt && opt.body ? JSON.parse(opt.body) : null});
  });
})();
</script>"""

_service = None


def load_config() -> dict:
    """Saved printer address, or empty values when the plugin was not set up yet."""
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        host, port = str(data.get("host", "")), int(data.get("port", DEFAULT_PORT))
        if HOST_RE.match(host) and 0 < port < 65536:
            return {"host": host, "port": port}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return {"host": "", "port": DEFAULT_PORT}


def save_config(body: dict) -> tuple:
    """Validate and store the printer address, then point the running service at it."""
    host = str(body.get("host", "")).strip()
    try:
        port = int(body.get("port") or DEFAULT_PORT)
    except (TypeError, ValueError):
        port = 0
    if not HOST_RE.match(host) or not 0 < port < 65536:
        return 400, {"error": "Неверный адрес: нужен IP или имя хоста"}
    try:
        CONFIG_PATH.write_text(json.dumps({"host": host, "port": port}), encoding="utf-8")
    except OSError as exc:
        return 500, {"error": f"Не удалось сохранить настройки: {exc}"}
    svc = get_service()
    with svc.lock:
        svc.printer, svc.port = host, port
        svc.cache["data"] = None
    return 200, {"host": host, "port": port}


def get_service() -> "Service":
    global _service
    if _service is None:
        cfg = load_config()
        _service = Service(cfg["host"], cfg["port"], HISTORY_PATH)
    return _service


def route(msg: dict) -> tuple:
    """Same routes as the HTTP bridge; unknown paths are refused."""
    svc, url = get_service(), msg.get("url")
    if url == "/config":
        body = msg.get("body")
        return save_config(body) if isinstance(body, dict) else (200, load_config())
    if not svc.printer and url in ("/status", "/files", "/cmd"):
        return 200 if url == "/status" else 409, {"error": "Укажите IP принтера в настройках (⚙)"}
    if url == "/status":
        return svc.status()
    if url == "/files":
        return svc.files()
    if url == "/history":
        return svc.history()
    if url == "/cmd" and isinstance(msg.get("body"), dict):
        return svc.command(msg["body"])
    return 404, {"error": "Неизвестный запрос"}


class PrinterPage(orca.pages.PagesPluginCapabilityBase):
    def get_name(self):
        return "MKS Printer"

    def get_ui(self):
        return PAGE.replace("<main>", SHIM + "<main>", 1)

    def on_message(self, data):
        if isinstance(data, str):  # tolerate a host that hands over raw JSON text
            try:
                data = json.loads(data)
            except ValueError:
                return
        if not isinstance(data, dict) or "id" not in data:
            return

        def work():
            try:
                code, body = route(data)
            except Exception as exc:  # keep the tab alive whatever the printer does
                code, body = 500, {"error": f"Ошибка плагина: {exc}"}
            self.post_message({"id": data["id"], "code": code, "data": body})

        # Settings are a tiny local file: answer on the calling thread so the address form always appears.
        # Printer queries can take seconds, so those run on a worker thread.
        if data.get("url") == "/config":
            work()
            return
        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception:
            work()


@orca.plugin
class PrinterPlugin(orca.base):
    def register_capabilities(self):
        orca.request_permissions(
            fs_readwrite=[str(CONFIG_PATH), str(HISTORY_PATH), str(HISTORY_PATH) + ".current"],
            threading=True)
        orca.register_capability(PrinterPage)
