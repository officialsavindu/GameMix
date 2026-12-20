# GameMix — Manual Windows test checklist

These need real Windows audio, so the automated tests can't cover them. Mark each line
PASS or FAIL. For any FAIL, include `%APPDATA%\GameMix\logs\gamemix.log`.

**Setup:** Windows version (`winver`) = ________ · Python = ________

## 1. Install
- [ ] `setup.bat` completes (note any `webrtcvad-wheels` install error)
- [ ] `run_tests.bat`: all passed, 0 skipped

## 2. Spotify-only volume (Phase 1)
- [ ] Spotify playing → `run_poc.bat` lists `Spotify.exe`, verify prints `RESULT: PASS`
- [ ] Windows Volume Mixer open: only the Spotify slider moves during verify
- [ ] Spotify's own in-app volume slider does not change

## 3. App start and tray
- [ ] `run_gamemix.bat` opens the window. Dashboard shows *Spotify connected*, volume goes to 70%
- [ ] Running it a second time does not open a second copy; the existing window comes forward
- [ ] Clicking X hides to the tray (balloon tip / icon still there)
- [ ] Tray menu: Open, Mute, Boost, Restore, Pause/resume, Exit all work
- [ ] Exit fully closes the app (gone from Task Manager within ~3 s)

## 4. Mute, boost and reset (dashboard buttons and shortcuts)
- [ ] Ctrl+Alt+M → MUTED, 0%. Again → back to the previous mode
- [ ] Ctrl+Alt+D → BOOSTED, 85%. Again → NORMAL 70%
- [ ] Ctrl+Alt+R clears mute and boost → 70%
- [ ] Ctrl+Alt+P pauses and resumes **Spotify** (a YouTube tab in your browser is not affected)
- [ ] Ctrl+Alt+G shows and hides the window
- [ ] Shortcuts work while a game is in the foreground (try in Valorant/Roblox)
- [ ] Fades sound smooth (no clicks)

## 4b. Single-key shortcuts (keyboard hook)
Set Settings → Global shortcuts to M / B / R / P and press Save.
- [ ] Dashboard/Settings show **✓ Active** for all four (no "Shortcuts unavailable" error)
- [ ] In a game, **tap M** → MUTED. Tap again → back. One tap = one toggle
- [ ] **Hold M** for 3 seconds → toggles only once (no flicker from key repeat)
- [ ] Pass-through (Block key off): M also does its normal in-game action (e.g. opens the map)
- [ ] Turn **Block key** on for M → a confirmation appears. Confirm → in-game M no longer does anything, GameMix still mutes
- [ ] With M blocked, typing "m" in Notepad/Discord types nothing. Turn Block key off → typing works again
- [ ] Shift+M (capital M) while typing does **not** mute
- [ ] With the GameMix window focused, typing in the profile name box does not trigger shortcuts
- [ ] Ctrl+Alt+G (combo) still shows/hides the window
- [ ] Two actions set to the same key → error shown, Save refused
- [ ] Game running **as administrator** (if you have one): note whether shortcuts work in it (expected: no)
- [ ] Typing feels normal everywhere (no lag) with GameMix running and Discord ducking active
- [ ] Exit GameMix → keys behave normally again (hook removed)

## 5. Discord voice ducking (Windows 11 / build 20348+)
- [ ] Discord open, not in a call → status *Listening* or *Waiting*, no ducking
- [ ] Friend talks in voice → DUCKING (20%) within ~0.2–0.3 s
- [ ] Friend stops → back to 70% about 1 s later
- [ ] Your own voice does **not** trigger ducking
- [ ] Discord join/leave/message sounds → note whether they trigger (should mostly not)
- [ ] Music from another app/YouTube does not trigger ducking (only Discord is captured)
- [ ] Boost on, friend talks → 20%. Stops → 85% again
- [ ] Mute on, friend talks → stays 0%
- [ ] Sensitivity Low vs Very high noticeably changes quiet-voice detection
- [ ] Fully quit Discord → *Waiting for Discord*, music restored. Reopen → *Listening* again
- [ ] On Windows 10 older than build 20348: dashboard shows *Unsupported*, nothing else breaks

## 6. Game profiles
- [ ] Start Valorant → profile *Valorant* and volume follows its settings
- [ ] Start Roblox → *Roblox*, ducking 30%, fade 500 ms
- [ ] Both running → the foreground game's profile wins. Alt-tab to desktop keeps the last game
- [ ] Close the game → *Default* within ~3 s
- [ ] Create a profile with **From running apps…**, start that game → it activates
- [ ] Edit the active profile's normal volume and save → applies immediately
- [ ] Profiles survive an app restart

## 7. Settings
- [ ] Setting two actions to the same shortcut shows an error and Save is refused
- [ ] Recording a new shortcut in the box works (global shortcuts pause while typing)
- [ ] *Launch on startup* → sign out and back in → GameMix is in the tray
- [ ] *Start minimised* → launches to the tray only

## 8. Robustness
- [ ] Start GameMix with Spotify closed → *Spotify not found*, no errors. Open Spotify → connects
- [ ] Quit and reopen Spotify while GameMix runs → reconnects and applies the volume
- [ ] Switch output device (speakers ↔ headset) while playing → note whether control continues
- [ ] Sleep/resume the PC → still working
- [ ] CPU in Task Manager while idle: ________ % (expected around 1% or less)
