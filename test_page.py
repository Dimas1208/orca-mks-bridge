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


if __name__ == "__main__":
    unittest.main()
