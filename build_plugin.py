"""Build the single-file Orca plugin: python3 build_plugin.py [out-dir]. Also writes the macOS installer next to it. The printer IP is set in the plugin page."""
from __future__ import annotations
import re
import sys
from pathlib import Path

HEADER = '''# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "MKS Printer"
# description = "Status and control panel for Marlin printers with an MKS WiFi module: temperatures graph, SD files, print journal."
# author = "local"
# version = "1.0.0"
# ///
'''


def build(root: Path) -> str:
    """Return the plugin source assembled from bridge.py, page.html and plugin_glue.py."""
    bridge = (root / "bridge.py").read_text(encoding="utf-8")
    bridge = bridge.split('if __name__ == "__main__":')[0]
    bridge = re.sub(r"^PAGE = .*\n", "", bridge, flags=re.M)
    bridge = bridge.replace("from __future__ import annotations\n", "", 1)
    page = (root / "page.html").read_text(encoding="utf-8")
    assert '"""' not in page and "<main>" in page
    glue = (root / "plugin_glue.py").read_text(encoding="utf-8")
    glue = glue.replace("@PAGE@", page)
    return HEADER + "from __future__ import annotations\n" + bridge + glue


if __name__ == "__main__":
    root = Path(__file__).parent
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "plugin" / "mks_printer"
    out.mkdir(parents=True, exist_ok=True)
    (out / "mks_printer.py").write_text(build(root), encoding="utf-8")
    print(out / "mks_printer.py")
    # Self-installing macOS launcher with the plugin embedded.
    plugin = (out / "mks_printer.py").read_text(encoding="utf-8")
    assert "MKS_PLUGIN_EOF_7f3a" not in plugin
    installer = out.parent / "Установить MKS Printer.command"
    installer.write_text((root / "installer_template.sh").read_text(encoding="utf-8").replace("@PLUGIN@\n", plugin.rstrip("\n") + "\n"), encoding="utf-8")
    installer.chmod(0o755)
    print(installer)
    # Self-installing Windows launcher with the plugin embedded.
    assert "@@MKS_PLUGIN_START@@" not in plugin
    installer_win = out.parent / "Установить MKS Printer.bat"
    win_text = (root / "installer_template_windows.bat").read_text(encoding="utf-8").replace("@PLUGIN@\n", plugin.rstrip("\n") + "\n")
    # CRLF обязателен для cmd.exe (многострочные блоки, метки)
    installer_win.write_bytes(win_text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))
    print(installer_win)
