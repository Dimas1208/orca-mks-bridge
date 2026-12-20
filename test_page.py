from __future__ import annotations
import json, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).parent


def run_page(mode: str = "") -> dict:
    """Run the page script in Node with a fake DOM; return {"error": ..., "calls": [...]}."""
    html = (ROOT / "page.html").read_text(encoding="utf-8")
    script = re.findall(r"<script>(.*?)</script>", html, re.S)[-1]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.js"
        path.write_text(script, encoding="utf-8")
        out = subprocess.run(["node", str(ROOT / "page_harness.js"), str(path), mode],
                             capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PageScriptTest(unittest.TestCase):
    def test_starts_polling_with_storage(self) -> None:
        result = run_page()
        self.assertIsNone(result["error"])
        self.assertIn("/config", result["calls"])

    def test_start_does_not_request_the_file_list(self) -> None:
        # /files costs the printer a status query and M20: only on an explicit click
        self.assertNotIn("/files", run_page()["calls"])

    def test_survives_blocked_local_storage(self) -> None:
        # Orca's Windows webview denies localStorage; the script used to die before its first request
        result = run_page("block-localStorage")
        self.assertIsNone(result["error"])
        self.assertIn("/config", result["calls"])


def run_eta(points: list[list[int]]) -> float:
    """Run etaEnd() from page.html in Node over [[elapsed, percent], ...] and return its result."""
    html = (ROOT / "page.html").read_text(encoding="utf-8")
    fn = re.search(r"// ETA-BEGIN\n(.*?)// ETA-END", html, re.S)[1]
    code = f"const ETA_WINDOW=300,ETA_MIN=60;{fn}console.log(etaEnd({json.dumps([{'e': e, 'p': p} for e, p in points])}))"
    return float(subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30, check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class EtaTest(unittest.TestCase):
    def test_single_point_uses_whole_print_pace(self) -> None:
        self.assertAlmostEqual(run_eta([[100, 10]]), 1000)

    def test_recent_pace_beats_slow_start(self) -> None:
        # slow first 10 %, then 1 % per 30 s: the end is 87 % * 30 s ahead of the latest point
        pts = [[600, 10], [630, 11], [660, 12], [690, 13]]
        self.assertAlmostEqual(run_eta(pts), 690 + 87 * 30)

    def test_short_history_uses_whole_print_pace(self) -> None:
        # page opened mid-print: two points 5 s apart must not set the pace
        self.assertAlmostEqual(run_eta([[1714, 75], [1719, 76]]), 1719 + 24 * 1719 / 76)

    def test_stalled_percent_falls_back_to_older_point(self) -> None:
        # no progress in the last window: fall back to the pace of the whole print (too noisy otherwise)
        self.assertAlmostEqual(run_eta([[100, 10], [200, 20], [800, 21]]), 800 + 79 * 700 / 11)


def run_anchor(anchor: dict | None, elapsed: int, now: int) -> dict:
    """Run nextAnchor() from page.html in Node and return its result."""
    html = (ROOT / "page.html").read_text(encoding="utf-8")
    fn = re.search(r"// ANCHOR-BEGIN\n(.*?)// ANCHOR-END", html, re.S)[1]
    code = f"{fn}console.log(JSON.stringify(nextAnchor({json.dumps(anchor)},{elapsed},{now})))"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30, check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AnchorTest(unittest.TestCase):
    def test_first_poll_sets_anchor(self) -> None:
        self.assertEqual(run_anchor(None, 100, 5000), {"elapsed": 100, "at": 5000})

    def test_stale_elapsed_keeps_old_anchor(self) -> None:
        # M992 did not refresh between polls: the clock must not be set back
        old = {"elapsed": 100, "at": 5000}
        self.assertEqual(run_anchor(old, 100, 10000), old)

    def test_new_elapsed_moves_anchor(self) -> None:
        self.assertEqual(run_anchor({"elapsed": 100, "at": 5000}, 105, 10000), {"elapsed": 105, "at": 10000})


if __name__ == "__main__":
    unittest.main()


def run_clock(steps: list[tuple[dict, int]]) -> list[dict]:
    """Feed (poll, now) pairs through clockStep() from page.html in Node; return each state."""
    html = (ROOT / "page.html").read_text(encoding="utf-8")
    parts = [re.search(rf"// {m}-BEGIN\n(.*?)// {m}-END", html, re.S)[1] for m in ("ETA", "ANCHOR", "CLOCK")]
    code = (
        "".join(parts)
        + "const ETA_WINDOW=300,ETA_MIN=60;let s={est:null,anchor:null,hist:[],paused:false};const out=[];"
        + f"for(const [d,n] of {json.dumps(steps)}){{s=clockStep(s,d,n);out.push(s)}}"
        + "console.log(JSON.stringify(out))"
    )
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30, check=True).stdout)


def poll(state: str, progress: int, elapsed: int) -> dict:
    return {"state": state, "progress": progress, "elapsed": elapsed}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ClockTest(unittest.TestCase):
    def test_history_survives_pause(self) -> None:
        out = run_clock([(poll("printing", 10, 600), 0), (poll("paused", 10, 600), 5000), (poll("printing", 11, 660), 9000)])
        self.assertTrue(out[1]["paused"])
        self.assertEqual(len(out[1]["hist"]), 1)
        self.assertEqual(len(out[2]["hist"]), 2)
        self.assertFalse(out[2]["paused"])

    def test_resume_reanchors_at_resume_time(self) -> None:
        # elapsed is the same frozen value after resume: the pause length must not be added
        out = run_clock([(poll("printing", 10, 600), 0), (poll("paused", 10, 600), 5000), (poll("printing", 10, 600), 90000)])
        self.assertEqual(out[2]["anchor"], {"elapsed": 600, "at": 90000})

    def test_pause_without_history_builds_estimate(self) -> None:
        out = run_clock([(poll("paused", 10, 600), 0)])
        self.assertAlmostEqual(out[0]["est"]["total"], 6000)

    def test_other_states_reset(self) -> None:
        out = run_clock([(poll("printing", 10, 600), 0), (poll("idle", 0, 0), 5000)])
        self.assertEqual(out[1], {"est": None, "anchor": None, "hist": [], "paused": False})


def run_slew(shown: float | None, target: float, dt: float) -> float:
    """Run slew() from page.html in Node and return the displayed total."""
    html = (ROOT / "page.html").read_text(encoding="utf-8")
    fn = re.search(r"// SLEW-BEGIN\n(.*?)// SLEW-END", html, re.S)[1]
    code = f"{fn}console.log(JSON.stringify(slew({json.dumps(shown)},{target},{dt})))"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30, check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SlewTest(unittest.TestCase):
    def test_first_value_is_taken_as_is(self) -> None:
        self.assertEqual(run_slew(None, 1800, 1), 1800)

    def test_small_jump_is_spread_over_time(self) -> None:
        # 10 s correction, 2 s per second: one tick moves only 2 s
        self.assertEqual(run_slew(1800, 1810, 1), 1802)
        self.assertEqual(run_slew(1800, 1790, 1), 1798)

    def test_reaches_target_without_overshoot(self) -> None:
        self.assertEqual(run_slew(1800, 1801, 1), 1801)

    def test_large_jump_snaps(self) -> None:
        # early-print estimates are far off: no point crawling toward them
        self.assertEqual(run_slew(5400, 2100, 1), 2100)

    def test_no_time_no_move(self) -> None:
        self.assertEqual(run_slew(1800, 1810, 0), 1800)
