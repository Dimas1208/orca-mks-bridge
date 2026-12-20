from __future__ import annotations
import json, tempfile, socket, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path
import bridge

PRINTING = ("T:214.6 /215.0 B:59.8 /60.0 T0:214.6 /215.0 T1:0.0 /0.0 @:0 B@:0\r\nok\r\n"
            "M997 PRINTING\r\nM994 1:/cube.gcode;12345\r\nM992 01:02:03\r\nM27 25\r\n")
IDLE_HOT = ("T:210.0 /0.0 B:25.0 /0.0 T0:210.0 /0.0 T1:0.0 /0.0 @:0 B@:0\r\nok\r\n"
            "M997 IDLE\r\nM994 \r\nM992 00:00:00\r\nM27 0\r\n")
IDLE_COLD = IDLE_HOT.replace("T0:210.0", "T0:25.0").replace("T:210.0", "T:25.0")


class FakePrinter:
    """Fake MKS module on localhost: records every connection's bytes."""

    def __init__(self, status: str) -> None:
        self.status, self.seen = status, []
        self.files = ["a.gcode", "My part.gcode", "notes.txt"]
        self.srv = socket.create_server(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self) -> None:
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        with conn:
            data = conn.recv(1024)
            self.seen.append(data)
            if b"M20" in data:
                conn.sendall(("Begin file list\r\n" + "".join(f + "\r\n" for f in self.files)
                              + "End file list\r\nok\r\n").encode())
            elif b"M105" in data:
                # Real MKS order: temperatures arrive last, after M27.
                i = self.status.find("M997")
                conn.sendall(self.status[i:].encode())
                time.sleep(0.3)
                conn.sendall(self.status[:i].encode())
            else:
                conn.sendall(b"ok\r\n")
            try:
                conn.settimeout(2)
                more = conn.recv(1024)
                if more:
                    self.seen.append(more)
            except OSError:
                pass

    def commands(self) -> list[str]:
        """Everything sent that is not a status poll."""
        return [l for d in self.seen if b"M105" not in d for l in d.decode().split("\r\n") if l]


class ParseTest(unittest.TestCase):
    def test_parse_printing(self) -> None:
        s = bridge.parse(PRINTING)
        self.assertEqual((s["state"], s["file"], s["progress"], s["elapsed"]),
                         ("printing", "cube.gcode", 25, 3723))
        self.assertEqual(s["nozzle"], [214.6, 215.0])
        self.assertEqual(s["bed"], [59.8, 60.0])

    def test_parse_garbage_and_idle(self) -> None:
        self.assertIsNone(bridge.parse("junk")["state"])
        self.assertEqual(bridge.parse("M997 IDLE\r\n")["state"], "idle")

    def test_parse_malformed_number_does_not_raise(self) -> None:
        # one broken field must not take the whole status down
        s = bridge.parse("M997 PRINTING\r\nM27 40\r\nT0:1.2.3 /200\r\nB:. /60\r\n")
        self.assertEqual((s["state"], s["progress"]), ("printing", 40))
        self.assertIsNone(s["nozzle"])
        self.assertIsNone(s["bed"])

    def test_query_sends_only_read_commands(self) -> None:
        p = FakePrinter(PRINTING)
        self.assertEqual(bridge.query("127.0.0.1", p.port)["progress"], 25)
        self.assertEqual(p.seen[0].split(), [b"M105", b"M997", b"M994", b"M992", b"M27"])

    def test_query_waits_for_late_temperatures(self) -> None:
        s = bridge.query("127.0.0.1", FakePrinter(IDLE_HOT).port)
        self.assertEqual((s["state"], s["nozzle"], s["bed"]), ("idle", [210.0, 0.0], [25.0, 0.0]))

    def test_query_without_temperatures_returns_none_not_error(self) -> None:
        no_temp = "M997 IDLE\r\nM994 ;0\r\nM992 00:00:00\r\nM27 0\r\n"
        s = bridge.query("127.0.0.1", FakePrinter(no_temp).port, timeout=1.0)
        self.assertEqual((s.get("state"), s.get("nozzle"), s.get("error")), ("idle", None, None))

    def test_unreachable(self) -> None:
        self.assertIn("error", bridge.query("127.0.0.1", 1))


class BuildTest(unittest.TestCase):
    hot = {"state": "idle", "nozzle": [210.0, 0.0]}
    cold = {"state": "idle", "nozzle": [25.0, 0.0]}

    def test_preheat_and_cooldown(self) -> None:
        self.assertEqual(bridge.build("preheat", {"nozzle": 200, "bed": 60}, self.cold),
                         ["M104 S200", "M140 S60"])
        self.assertEqual(bridge.build("cooldown", {}, self.hot), ["M104 S0", "M140 S0"])

    def test_temperature_limits(self) -> None:
        for p in ({"nozzle": 400}, {"bed": 200}, {"nozzle": -5}, {"nozzle": "hot"}, {}):
            with self.assertRaises(ValueError):
                bridge.build("preheat", p, self.cold)

    def test_home(self) -> None:
        self.assertEqual(bridge.build("home", {"axes": "xy"}, self.cold), ["G28 X Y"])
        self.assertEqual(bridge.build("home", {"axes": "z"}, self.cold), ["G28 Z"])
        self.assertEqual(bridge.build("home", {"axes": "all"}, self.cold), ["G28"])
        with self.assertRaises(ValueError):
            bridge.build("home", {"axes": "e"}, self.cold)

    def test_jog_restores_absolute_mode(self) -> None:
        self.assertEqual(bridge.build("jog", {"axis": "x", "dist": -10}, self.cold),
                         ["G91", "G0 X-10 F3000", "G90"])
        self.assertEqual(bridge.build("jog", {"axis": "z", "dist": 0.1}, self.cold),
                         ["G91", "G0 Z0.1 F600", "G90"])

    def test_jog_allows_z_50(self) -> None:
        self.assertEqual(bridge.build("jog", {"axis": "z", "dist": 50}, self.cold),
                         ["G91", "G0 Z50 F600", "G90"])
        self.assertEqual(bridge.build("jog", {"axis": "z", "dist": -50}, self.cold)[1], "G0 Z-50 F600")

    def test_jog_rejects_odd_values(self) -> None:
        for p in ({"axis": "e", "dist": 1}, {"axis": "x", "dist": 7},
                  {"axis": "z", "dist": 7}, {"axis": "x", "dist": "1;M112"}):
            with self.assertRaises(ValueError):
                bridge.build("jog", p, self.cold)

    def test_filament_needs_hot_nozzle(self) -> None:
        self.assertEqual(bridge.build("filament", {"dir": "load", "mm": 50}, self.hot),
                         ["G91", "G1 E50 F600", "G90"])
        self.assertEqual(bridge.build("filament", {"dir": "unload", "mm": 10}, self.hot)[1],
                         "G1 E-10 F600")
        with self.assertRaises(ValueError):
            bridge.build("filament", {"dir": "load", "mm": 50}, self.cold)
        with self.assertRaises(ValueError):
            bridge.build("filament", {"dir": "load", "mm": 500}, self.hot)

    def test_refuses_unless_idle(self) -> None:
        for st in ({"state": "printing", "nozzle": [210, 0]}, {"state": "paused", "nozzle": [210, 0]},
                   {"state": None, "nozzle": None}, {"error": "x"}):
            with self.assertRaises(PermissionError):
                bridge.build("jog", {"axis": "x", "dist": 1}, st)

    def test_unknown_action(self) -> None:
        with self.assertRaises(ValueError):
            bridge.build("M112", {}, self.hot)


class HttpBase:
    def start(self, status: str):
        self.p = FakePrinter(status)
        self.hist = Path(tempfile.mkdtemp()) / "history.jsonl"
        httpd = bridge.make_server("127.0.0.1", self.p.port, 0, history_path=self.hist)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.shutdown)
        self.url = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(self, body: dict, headers: dict | None = None):
        h = {"Content-Type": "application/json", "X-Bridge": "1"} if headers is None else headers
        req = urllib.request.Request(self.url + "/cmd", json.dumps(body).encode(), h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def get(self, path: str):
        try:
            with urllib.request.urlopen(self.url + path) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)


class HttpTest(HttpBase, unittest.TestCase):
    def test_page_and_status_cache(self) -> None:
        self.start(PRINTING)
        self.assertIn(b"<html", urllib.request.urlopen(self.url + "/").read())
        self.assertEqual(self.p.seen, [])
        for _ in range(2):
            self.assertEqual(json.load(urllib.request.urlopen(self.url + "/status"))["progress"], 25)
        self.assertEqual(len(self.p.seen), 1)

    def test_command_sent_when_idle(self) -> None:
        self.start(IDLE_HOT)
        code, _ = self.post({"action": "jog", "axis": "y", "dist": 1})
        self.assertEqual(code, 200)
        self.assertEqual(self.p.commands(), ["G91", "G0 Y1 F3000", "G90"])

    def test_nothing_sent_while_printing(self) -> None:
        self.start(PRINTING)
        code, _ = self.post({"action": "preheat", "nozzle": 200, "bed": 60})
        self.assertEqual(code, 409)
        self.assertEqual(self.p.commands(), [])

    def test_cold_filament_rejected(self) -> None:
        self.start(IDLE_COLD)
        self.assertEqual(self.post({"action": "filament", "dir": "load", "mm": 10})[0], 400)
        self.assertEqual(self.p.commands(), [])

    def test_requires_custom_header(self) -> None:
        self.start(IDLE_HOT)
        code, _ = self.post({"action": "home", "axes": "all"}, {"Content-Type": "text/plain"})
        self.assertEqual(code, 403)
        self.assertEqual(self.p.seen, [])

    def test_rejects_foreign_host_header(self) -> None:
        self.start(IDLE_HOT)
        code, _ = self.post({"action": "home", "axes": "all"},
                            {"Content-Type": "application/json", "X-Bridge": "1", "Host": "evil.example"})
        self.assertEqual(code, 403)
        self.assertEqual(self.p.seen, [])


class FilesTest(HttpBase, unittest.TestCase):
    def test_list_only_gcode_when_idle(self) -> None:
        self.start(IDLE_COLD)
        code, data = self.get("/files")
        self.assertEqual((code, data["files"]), (200, ["a.gcode", "My part.gcode"]))

    def test_list_refused_while_printing(self) -> None:
        self.start(PRINTING)
        self.assertEqual(self.get("/files")[0], 409)
        self.assertFalse(any(b"M20" in d for d in self.p.seen))

    def test_print_file_from_list(self) -> None:
        self.start(IDLE_COLD)
        code, _ = self.post({"action": "print_file", "name": "My part.gcode"})
        self.assertEqual(code, 200)
        self.assertEqual(self.p.commands(), ["M20", "M23 1:/My part.gcode", "M24"])

    def test_delete_file_from_list(self) -> None:
        self.start(IDLE_COLD)
        self.assertEqual(self.post({"action": "delete_file", "name": "a.gcode"})[0], 200)
        self.assertIn("M30 a.gcode", self.p.commands())

    def test_unknown_or_unsafe_name_rejected(self) -> None:
        self.start(IDLE_COLD)
        for name in ("zzz.gcode", "a.gcode\r\nG28", "../a.gcode", "notes.txt", 5, ""):
            self.assertEqual(self.post({"action": "print_file", "name": name})[0], 400, name)
        self.assertFalse(any(c.startswith(("M23", "M24", "M30", "G28")) for c in self.p.commands()))

    def test_print_file_refused_while_printing(self) -> None:
        self.start(PRINTING)
        self.assertEqual(self.post({"action": "print_file", "name": "a.gcode"})[0], 409)
        self.assertEqual(self.p.commands(), [])


class JournalTest(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(tempfile.mkdtemp()) / "h.jsonl"
        self.j = bridge.Journal(self.path)

    def st(self, state, progress=0, elapsed=0, file="x.gcode"):
        return {"state": state, "progress": progress, "elapsed": elapsed, "file": file}

    def test_finished_print_is_recorded(self) -> None:
        self.j.update(self.st("printing", 5, 100), now=1000.0)
        self.j.update(self.st("printing", 99, 4000), now=4900.0)
        self.j.update(self.st("idle"), now=5000.0)
        rec = self.j.recent()[0]
        self.assertEqual((rec["file"], rec["duration"], rec["result"]), ("x.gcode", 4000, "done"))
        self.assertEqual(self.j.recent()[0]["progress"], 99)

    def test_stopped_print(self) -> None:
        self.j.update(self.st("printing", 30, 600), now=1000.0)
        self.j.update(self.st("idle"), now=1100.0)
        self.assertEqual(self.j.recent()[0]["result"], "stopped")

    def test_error_and_idle_without_job_change_nothing(self) -> None:
        self.j.update({"error": "x"}, now=1.0)
        self.j.update(self.st("idle"), now=2.0)
        self.assertEqual(self.j.recent(), [])

    def test_survives_restart(self) -> None:
        self.j.update(self.st("printing", 50, 2000), now=1000.0)
        j2 = bridge.Journal(self.path)
        j2.update(self.st("idle"), now=9000.0)
        self.assertEqual(j2.recent()[0]["file"], "x.gcode")


    def test_corrupt_history_line_is_skipped(self) -> None:
        self.path.write_text('{"file": "a.gcode", "duration": 1}\n{"file": "b.gc\n{"file": "c.gcode", "duration": 3}\n',
                             encoding="utf-8")
        self.assertEqual([r["file"] for r in self.j.recent()], ["c.gcode", "a.gcode"])

    def test_broken_state_file_is_ignored(self) -> None:
        # valid JSON, but not a job record: must not crash on the next poll
        state = self.path.with_name(self.path.name + ".current")
        state.write_text('{"file": "x.gcode"}', encoding="utf-8")
        j = bridge.Journal(self.path)
        self.assertIsNone(j.current)
        j.update(self.st("printing", 5, 100), now=1000.0)
        self.assertEqual(j.current["file"], "x.gcode")


class HistoryHttpTest(HttpBase, unittest.TestCase):
    def test_history_endpoint(self) -> None:
        self.start(PRINTING)
        self.get("/status")
        code, data = self.get("/history")
        self.assertEqual((code, data["history"], data["current"]["file"]), (200, [], "cube.gcode"))


if __name__ == "__main__":
    unittest.main()
