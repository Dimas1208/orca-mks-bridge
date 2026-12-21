*English | [Русский](README.ru.md)*

# MKS Printer — OrcaSlicer plugin

An "MKS Printer" tab right inside OrcaSlicer for printers with an MKS WiFi
module (tested on a **Flying Bear Ghost 6**). Shows print status,
temperatures, the SD card file list, and a log of past prints — no separate
app, nothing running in the background.

> **For printers running Marlin firmware.** The MKS WiFi module talks to
> Marlin over the serial port, and the plugin works through that module. If
> your printer runs Klipper, you don't need it: Klipper has its own
> interface (Moonraker with Mainsail/Fluidd), and the plugin is not
> designed for it.

![MKS Printer tab inside OrcaSlicer](docs/screenshot-en.png)

## Features

- Bilingual UI (Russian / English) with a language switch in the header.
- Print status: progress, elapsed/remaining time, file name.
- Nozzle and bed temperatures — current values and a chart for the last
  20 minutes.
- Preheat to a target temperature.
- Head jog and home (G28).
- Filament load/unload — buttons are only active once the nozzle is hot,
  to avoid grinding a cold extruder gear.
- SD card file list: start a print or delete a file.
- Print log: what was printed, when, how long it took, how it ended.

## Installation (macOS)

1. Download `MKS.Printer.command` from [Releases](../../releases/latest).
2. Double-click it. A Terminal window opens and copies the plugin into
   OrcaSlicer's plugin folder.
   - If macOS refuses to run it ("unknown developer"), right-click it →
     **Open**.
   - OrcaSlicer must be closed while installing — the installer will remind
     you if it's running.
3. Launch OrcaSlicer. Open **Plugins → Browse plugins** (or the equivalent
   menu item) and enable the **MKS Printer** plugin. If the tab doesn't show
   up, check the number of visible plugin pages in
   **Preferences → General → Plugins**.
4. On first launch, approve the permission prompts (for the settings file
   and for network access to the printer).
5. On the **MKS Printer** tab, click ⚙, enter the printer's IP address and
   port (usually **8080**), and save.

You can find your printer's IP on the printer's screen, under network
settings, or in your router's list of connected devices.

### Windows

Download `MKS.Printer.bat` from [Releases](../../releases) and
double-click it — the installer locates OrcaSlicer's data folder
(`%APPDATA%\OrcaSlicer`) and copies the plugin there. Tested on Windows 10 with
OrcaSlicer 2.5.4.

### Linux

No installer yet. The plugin is a plain `.py` file; you can copy it
manually into OrcaSlicer's plugin folder on your system (same layout as on
macOS — `orca_plugins/mks_printer/mks_printer.py`) and enable it via
Plugins → Browse plugins → Install local plugin.

## Good to know

- The protocol was verified against one specific MKS WiFi firmware (Flying
  Bear Ghost 6). Other printers with an MKS module may respond differently
  to the SD file list or print/delete commands and might not work out of
  the box.
- The plugin has no safeguards against mistaken clicks beyond the built-in
  checks (e.g. filament buttons are disabled on a cold nozzle). Use it
  deliberately — it's direct access to machine commands.
- The author uses this on one printer and one OrcaSlicer version; it hasn't
  been broadly tested across hardware or OSes.

## If it doesn't work

In [Issues](../../issues), describe your printer model, MKS firmware
version, OrcaSlicer version, and whatever the **Diagnostics** tab in the
Plugins window shows (if the plugin failed to load at all) or the error
text shown on the **MKS Printer** tab.

If it works, tell us too: a short note in [Issues](../../issues) with your OS,
OrcaSlicer version and printer model helps others know what's been tested.

## Compatibility

| What | Status |
|---|---|
| OrcaSlicer 2.5.4 | tested |
| Flying Bear Ghost 6 (MKS WiFi, Marlin) | tested |
| Printers on Klipper | not applicable (use Moonraker) |
| macOS | tested, up to v1.2 |
| Windows 10 | tested on v1.1.1; v1.2 builds from the same sources but hasn't been run on Windows yet |
| Linux | no installer; not tested |
| Other printers with an MKS module | not tested |

Used it elsewhere? Tell us in [Issues](../../issues) and we'll add it here.

## Roadmap

Ideas, no dates:

- Check the printer's replies to commands instead of assuming that a sent
  command was carried out (needs the real replies recorded first).
- Hook into OrcaSlicer's send-to-print dialog, so the tab can open right
  after an upload.

## Building from source

Only Python 3 is required (standard library, no external packages):

```bash
python3 build_plugin.py
```

Produces `plugin/mks_printer/mks_printer.py` (the plugin itself — a single
file, as OrcaSlicer requires) and `plugin/Установить MKS Printer.command` /
`.bat` (installers with the plugin embedded, for macOS and Windows).

Tests: `python3 -m unittest`.

## License

MIT — see [LICENSE](LICENSE). Use, modify and distribute freely; the author
is not liable for any consequences of use.
