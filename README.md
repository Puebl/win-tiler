# WinTiler

Smart window manager for Windows: snap the focused window into a grid with global hotkeys.

- Global hotkeys (configurable): halves, thirds, quarters, move to next monitor
- Grid snapping (3x3 by default), per-monitor work area aware
- No admin required (uses user-space hooks)

## Hotkeys (default)
- Ctrl+Alt+H / J / K / L — left / down / up / right halves
- Ctrl+Alt+Y / U / B / N — top-left / top-right / bottom-left / bottom-right quarters
- Ctrl+Alt+1..9 — snap to 3x3 grid cells
- Ctrl+Alt+ArrowLeft/Right — move window to prev/next monitor
- Ctrl+Alt+M — maximize to work area (toggle)
- Ctrl+Alt+Q — quit

## Run
```
pip install -r requirements.txt
python main.py
```

Optional: edit `config.toml` to change grid size and hotkeys.
