from __future__ import annotations
import sys, tempfile, threading, time, types, unittest
from pathlib import Path
import build_plugin
from test_bridge import FakePrinter, IDLE_COLD

ROOT = Path(__file__).parent


def load_plugin(config_dir: Path) -> dict:
    """config_dir stands in for the home folder."""
    """Exec the generated plugin against a stub `orca` module and return its namespace."""
    registered, perms = [], {}
    orca = types.ModuleType("orca")
    orca.base = type("Base", (), {})
    orca.plugin = lambda cls: cls
    orca.register_capability = registered.append
    orca.request_permissions = lambda **kw: perms.update(kw)

    class PagesBase:
        def __init__(self) -> None:
            self.sent: list = []
        def post_message(self, data) -> None:
            self.sent.append(data)
    orca.pages = types.SimpleNamespace(PagesPluginCapabilityBase=PagesBase)
    sys.modules["orca"] = orca
    ns: dict = {"__name__": "mks_plugin"}
    exec(compile(build_plugin.build(ROOT), "mks_printer.py", "exec"), ns)
    ns["CONFIG_PATH"] = config_dir / "cfg.json"
    ns["HISTORY_PATH"] = config_dir / "hist.jsonl"
    ns["_registered"], ns["_perms"] = registered, perms
    return ns


class PluginTest(unittest.TestCase):
    def setUp(self) -> None:
        self.p = FakePrinter(IDLE_COLD)
        self.dir = Path(tempfile.mkdtemp())
        self.ns = load_plugin(self.dir)
        self.ns["PrinterPlugin"]().register_capabilities()
        self.page = self.ns["_registered"][0]()
        self.configure(self.p.port)

    def configure(self, port: int) -> None:
        r = self.ask({"id": 0, "url": "/config", "body": {"host": "127.0.0.1", "port": port}})
        self.assertEqual(r["code"], 200)

    def ask(self, msg: dict) -> dict:
        self.page.on_message(msg)
        for _ in range(100):
            if self.page.sent:
                return self.page.sent.pop()
            time.sleep(0.1)
        self.fail("no reply")

    def test_registration_and_permissions(self) -> None:
        self.assertEqual(self.page.get_name(), "MKS Printer")
        self.assertTrue(self.ns["_perms"]["threading"])
        self.assertEqual(self.ns["_perms"]["fs_readwrite"], [str(self.ns["CONFIG_PATH"]), str(self.ns["HISTORY_PATH"]), str(self.ns["HISTORY_PATH"]) + ".current"])
        self.assertNotIn("network_socket", self.ns["_perms"])

    def test_ui_has_shim_before_page_script(self) -> None:
        ui = self.page.get_ui()
        self.assertLess(ui.index("window.fetch"), ui.index("async function poll"))
        self.assertNotIn("import orca", ui)

    def test_status_and_files_via_messages(self) -> None:
        r = self.ask({"id": 1, "url": "/status"})
        self.assertEqual((r["id"], r["code"], r["data"]["state"]), (1, 200, "idle"))
        r = self.ask({"id": 2, "url": "/files"})
        self.assertEqual(r["data"]["files"], ["a.gcode", "My part.gcode"])

    def test_command_and_unknown_route(self) -> None:
        r = self.ask({"id": 3, "url": "/cmd", "body": {"action": "home", "axes": "all"}})
        self.assertEqual(r["code"], 200)
        self.assertIn("G28", self.p.commands())
        self.assertEqual(self.ask({"id": 4, "url": "/etc/passwd"})["code"], 404)
        self.assertEqual(self.ask({"id": 5, "url": "/cmd", "body": "x"})["code"], 404)

    def test_unconfigured_plugin_asks_for_address(self) -> None:
        ns = load_plugin(Path(tempfile.mkdtemp()))
        ns["PrinterPlugin"]().register_capabilities()
        page = ns["_registered"][0]()
        page.on_message({"id": 1, "url": "/status"})
        for _ in range(100):
            if page.sent:
                break
            time.sleep(0.1)
        r = page.sent.pop()
        self.assertIn("IP", r["data"]["error"])
        page.on_message({"id": 2, "url": "/config"})
        time.sleep(0.5)
        self.assertEqual(page.sent.pop()["data"]["host"], "")

    def test_config_validation_and_persistence(self) -> None:
        for bad in ({"host": "a b"}, {"host": "1.2.3.4;rm"}, {"host": ""}, {"host": "1.2.3.4", "port": 99999}):
            self.assertEqual(self.ask({"id": 9, "url": "/config", "body": bad})["code"], 400, bad)
        self.assertEqual(self.ask({"id": 10, "url": "/config"})["data"], {"host": "127.0.0.1", "port": self.p.port})
        self.assertTrue((self.dir / "cfg.json").exists())
        ns = load_plugin(self.dir)  # a fresh load reads the saved address
        self.assertEqual(ns["load_config"]()["host"], "127.0.0.1")


if __name__ == "__main__":
    unittest.main()
