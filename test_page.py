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

    def test_survives_blocked_local_storage(self) -> None:
        # Orca's Windows webview denies localStorage; the script used to die before its first request
        result = run_page("block-localStorage")
        self.assertIsNone(result["error"])
        self.assertIn("/config", result["calls"])


def run_eta(points: list[list[int]]) -> float:
    """Run etaEnd() from page.html in Node over [[elapsed, percent], ...] and return its result."""
    html = (ROOT / "page.html").read_text(encoding="utf-8")
    fn = re.search(r"// ETA-BEGIN\n(.*?)// ETA-END", html, re.S)[1]
    code = f"const ETA_WINDOW=300;{fn}console.log(etaEnd({json.dumps([{'e': e, 'p': p} for e, p in points])}))"
    return float(subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30, check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class EtaTest(unittest.TestCase):
    def test_single_point_uses_whole_print_pace(self) -> None:
        self.assertAlmostEqual(run_eta([[100, 10]]), 1000)

    def test_recent_pace_beats_slow_start(self) -> None:
        # slow first 10 %, then 1 % per 10 s: the end is 90 % * 10 s ahead of the latest point
        pts = [[600, 10], [610, 11], [620, 12], [630, 13]]
        self.assertAlmostEqual(run_eta(pts), 630 + 87 * 10)

    def test_stalled_percent_falls_back_to_older_point(self) -> None:
        # no progress in the last window: fall back to the pace of the whole print (too noisy otherwise)
        self.assertAlmostEqual(run_eta([[100, 10], [200, 20], [800, 21]]), 800 + 79 * 700 / 11)


if __name__ == "__main__":
    unittest.main()
