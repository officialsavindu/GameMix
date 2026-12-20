# GameMix — Windows Gaming Audio Controller

GameMix manages **only Spotify's volume** while you game:

- Lowers Spotify when a friend talks on **Discord** and restores it after they stop
- **Global shortcuts**: single keys (M, B, R, P) or combinations, with an optional *Block key* mode
- **Game profiles** (Valorant, Roblox, Default + your own) that switch automatically
- Smooth fades, system tray, launch on startup

Windows master volume, Discord, microphone and game volumes are never changed.

---

## Quick start (Command Prompt, not PowerShell)

1. Install **Python 3.12 or newer** from python.org and tick **"Add python.exe to PATH"**.
2. Open the `gamemix` folder, type `cmd` in the File Explorer address bar, press Enter.
3. `setup.bat` installs everything into a local `.venv` folder.
4. `run_tests.bat` should end with all tests **passed**.
5. Open Spotify and play something, then `run_gamemix.bat`.

| File | Purpose |
|---|---|
| `run_gamemix_debug.bat` | Run with a console and verbose logs |
| `run_demo.bat` | Simulated Spotify and Discord, to explore the UI without them |
| `run_poc.bat` | Low-level check: proves only Spotify's session changes |
| `build_exe.bat` | Builds `dist\GameMix\GameMix.exe` with PyInstaller |

Logs: `%APPDATA%\GameMix\logs\gamemix.log` · Database: `%APPDATA%\GameMix\gamemix.db`

## Requirements

- Windows 10/11 64-bit, Spotify Desktop, Discord Desktop
- **Discord voice detection needs Windows 11, or Windows 10 build 20348+** (per-app audio capture).
  On older builds the dashboard shows *Unsupported*; GameMix never falls back to listening to all audio.
- No administrator rights needed.

## Shortcuts

| Default | Action |
|---|---|
| Ctrl + Alt + M | Toggle Spotify mute |
| Ctrl + Alt + D | Toggle music boost |
| Ctrl + Alt + R | Reset to normal profile volume |
| Ctrl + Alt + P | Pause / resume Spotify |
| Ctrl + Alt + G | Show / hide GameMix |

Change them in **Settings → Global shortcuts**. Single keys like `M` are allowed.

- **Pass-through** (default): GameMix reacts and the game still receives the key.
- **Block key**: GameMix swallows the key, so other apps and games don't receive it while GameMix runs.
- Single keys also fire while typing in chat (lower-case only; Shift+M doesn't trigger M).
- Shortcuts don't work inside games running as administrator.

Details and Windows limitations: [docs/HOTKEYS.md](docs/HOTKEYS.md).

## Audio priority

1. Manual mute → 0%
2. Discord speech → profile ducking volume
3. Manual boost → profile boost volume
4. Active game profile → profile normal volume
5. Default profile → default volume

## Architecture

```
main.py                  entry point (Qt app, tray, single instance)
app/                     PySide6 UI only — talks to GameMixController, never to Windows APIs
core/                    UI-independent logic
  audio_engine.py        Spotify session volume, fades, reconnect (worker thread)
  audio_policy.py        pure priority rules
  controller.py          wires detectors + hotkeys + policy -> engine
  discord_detector.py    capture -> VAD -> speaking on/off
  game_detector.py       picks the active profile
  hotkey_manager.py      parse / conflict-check / register shortcuts
  key_matcher.py         key-down/up, auto-repeat and blocking rules for the keyboard hook
adapters/                Windows integrations behind small interfaces
  windows_audio.py           pycaw ISimpleAudioVolume on Spotify.exe only
  windows_loopback.py        WASAPI process-loopback capture of Discord
  windows_keyboard_hook.py   WH_KEYBOARD_LL global shortcuts (default)
  windows_hotkeys.py         legacy RegisterHotKey backend (unused)
  spotify.py process_monitor.py windows_startup.py mock_audio.py
database/  models/  tests/  tools/spotify_volume_poc.py
docs/MANUAL_TEST_CHECKLIST.md  docs/HOTKEYS.md
```

Privacy: Discord audio is analysed in memory in 20 ms frames and discarded — never recorded,
saved or uploaded. GameMix only reads process **names** and never touches game memory.

## Screenshots (demo mode)

![Dashboard](docs/screenshots/dashboard.png)
![Profiles](docs/screenshots/profiles.png)
![Shortcuts](docs/screenshots/shortcuts.png)
