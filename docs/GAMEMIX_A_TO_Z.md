# GameMix: A-to-Z Engineering and Build Documentation

> A technical walkthrough of how GameMix is structured, how its major subsystems work together, how to set up a development environment, test the application, and package a Windows build.
>
> **Repository:** https://github.com/officialsavindu/GameMix  
> **Application:** Windows gaming audio controller  
> **Primary implementation:** Python 3.12+, PySide6, Windows audio APIs, SQLite, pytest

---

## 1. Project overview

GameMix was built to solve a practical gaming problem: background Spotify music is enjoyable during normal gameplay, but it can make it harder to hear teammates, game cues, or important audio during a tense moment.

GameMix controls the Spotify desktop application's audio-session volume while leaving the Windows master volume, game audio, Discord output, and physical microphone untouched.

Its key capabilities are:

- Reduce Spotify volume while another person is speaking in Discord.
- Restore Spotify volume after speech ends.
- Mute, boost, reset, and pause/resume Spotify using global shortcuts.
- Use single-key shortcuts as well as key combinations.
- Optionally block a configured shortcut key from reaching the foreground application.
- Detect active games and automatically apply per-game audio profiles.
- Apply smooth volume transitions instead of abrupt changes.
- Provide a PySide6 dashboard, settings pages, system tray controls, and startup behavior.
- Persist application settings and profiles in SQLite.
- Offer demo mode, automated tests, a manual hardware test checklist, and a PyInstaller build.

The central design decision is **scope control**: GameMix changes only Spotify's session volume. It does not become a general system mixer.

## 2. User problem and product requirements

Start with the user workflow rather than the technology.

A typical session looks like this:

1. The user launches Spotify and starts music.
2. The user opens GameMix.
3. GameMix finds the Spotify audio session and applies the active profile's normal volume.
4. The user joins a Discord voice channel.
5. When a friend speaks, GameMix detects speech in Discord's audio stream and temporarily lowers Spotify.
6. After a period of silence, GameMix restores the current profile volume.
7. The user can override the automatic behavior with mute, boost, reset, or playback shortcuts.
8. When a supported game becomes active, GameMix switches to that game's profile.

Requirements should be written as observable behavior:

| Requirement | Expected behavior |
|---|---|
| Spotify-only control | Only the Spotify audio session's volume changes |
| Discord ducking | Speech from Discord causes Spotify to use the profile ducking level |
| Silence recovery | Spotify returns to the correct current mode after speech |
| Manual mute | Spotify becomes silent until mute is toggled off or reset |
| Manual boost | Spotify uses the current profile's boost level |
| Priority rules | Manual mute always wins over speech and boost |
| Game profiles | A detected game selects its configured profile |
| Hotkeys | Configurable shortcuts work while the app is not focused |
| Persistence | Settings and profiles survive restarts |
| Safe shutdown | Threads, hooks, capture devices, and tray resources are stopped |
| Demo mode | UI can be explored without real Spotify or Discord integration |

Non-functional requirements include predictable resource use, robust reconnection, useful logs, safe failure behavior, testability without hardware, and clear unsupported-platform messaging.

## 3. Technology stack

The repository's current runtime dependencies are defined in `requirements.txt`.

| Technology | Purpose |
|---|---|
| Python | Application language and orchestration |
| PySide6 Essentials | Desktop UI and Qt event loop |
| pycaw | Windows Core Audio session integration |
| comtypes | COM initialization and Windows COM interfaces |
| psutil | Process discovery and process monitoring |
| NumPy | Audio frame/sample operations |
| webrtcvad-wheels | WebRTC voice activity detection |
| SQLite | Local settings and profile persistence |
| pytest | Automated unit and UI smoke tests |
| PyInstaller | Windows application packaging |

The Windows-specific implementation uses native Windows facilities through Python bindings and `ctypes`, including process-loopback capture and a low-level keyboard hook.

### Why this stack?

Python supports rapid development and has a strong ecosystem for Windows automation and audio tooling. PySide6 provides a native desktop application framework. SQLite avoids the need for a remote database or service. Separating Windows adapters from core logic means most policy behavior can be tested on machines that do not have the Windows integrations available.

## 4. Architecture at a glance

GameMix separates the application into four main layers:

1. **UI layer — `app/`**: Presents state and sends user commands.
2. **Core layer — `core/`**: Owns policies, coordination, detection logic, settings behavior, and the audio engine.
3. **Adapter layer — `adapters/`**: Connects the core to Windows, Spotify, process information, or mock implementations.
4. **Persistence and data models — `database/` and `models/`**: Store and represent application data.

The UI does not call Windows audio APIs directly. It communicates with `GameMixController`, which orchestrates the core.

### High-level component flow

```text
                         ┌───────────────────────┐
                         │       PySide6 UI      │
                         │ dashboard/settings/...│
                         └───────────┬───────────┘
                                     │ commands + state snapshots
                         ┌───────────▼───────────┐
                         │  GameMixController    │
                         │   coordination       │
                         └───┬──────┬───────┬────┘
                             │      │       │
                   ┌─────────▼┐  ┌──▼────┐ ┌▼───────────┐
                   │ Discord  │  │ Game  │ │  Hotkey    │
                   │ Detector │  │Detector│ │  Manager   │
                   └────┬─────┘  └──┬────┘ └┬───────────┘
                        │           │       │
                        └───────────┴───────┘
                                    │ events
                            ┌───────▼────────┐
                            │  AudioPolicy   │
                            │ priority rules │
                            └───────┬────────┘
                                    │ target volume
                            ┌───────▼────────┐
                            │  AudioEngine   │
                            │ worker / fades │
                            └───────┬────────┘
                                    │ adapter interface
                         ┌──────────▼──────────┐
                         │ Spotify audio adapter│
                         │ Windows or mock      │
                         └──────────────────────┘

       SettingsStore / ProfileManager ── SQLite database
```

## 5. Repository structure

The current repository is organized as follows:

```text
GameMix/
├── adapters/
│   ├── audio_session.py
│   ├── mock_audio.py
│   ├── process_monitor.py
│   ├── spotify.py
│   ├── windows_audio.py
│   ├── windows_hotkeys.py
│   ├── windows_keyboard_hook.py
│   ├── windows_loopback.py
│   └── windows_startup.py
├── app/
│   ├── dashboard.py
│   ├── icons.py
│   ├── profiles_page.py
│   ├── settings.py
│   ├── single_instance.py
│   ├── theme.py
│   ├── tray.py
│   ├── widgets.py
│   └── window.py
├── core/
│   ├── audio_engine.py
│   ├── audio_policy.py
│   ├── bootstrap.py
│   ├── controller.py
│   ├── demo_audio.py
│   ├── discord_detector.py
│   ├── game_detector.py
│   ├── hotkey_manager.py
│   ├── key_matcher.py
│   ├── logging_setup.py
│   ├── profile_manager.py
│   ├── settings_store.py
│   ├── vad.py
│   └── volume_fade.py
├── database/
│   ├── database.py
│   └── migrations.py
├── docs/
│   ├── HOTKEYS.md
│   ├── MANUAL_TEST_CHECKLIST.md
│   └── screenshots/
├── models/
│   ├── audio_state.py
│   └── profile.py
├── tests/
├── tools/
│   └── spotify_volume_poc.py
├── main.py
├── requirements.txt
├── requirements-build.txt
├── setup.bat
├── run_gamemix.bat
├── run_gamemix_debug.bat
├── run_demo.bat
├── run_poc.bat
├── run_tests.bat
├── build_exe.bat
└── gamemix.spec
```

### Responsibility map

- `main.py`: Parses command-line flags, configures logging, creates QApplication, enforces a single instance, builds the controller and connects shutdown.
- `core/bootstrap.py`: Constructs the dependency graph and selects real Windows adapters or demo/mock implementations.
- `core/controller.py`: Coordinates policy, detectors, profiles, settings, commands, events, and UI state.
- `core/audio_policy.py`: Pure priority decision logic.
- `core/audio_engine.py`: Applies target volume to the audio adapter, handles worker execution and transitions.
- `core/discord_detector.py`: Finds Discord, manages capture lifecycle, consumes audio frames, and emits speaking/status/level events.
- `core/vad.py`: Speech detection, sensitivity and timing behavior.
- `core/game_detector.py`: Finds running/foreground games and chooses profile mappings.
- `core/hotkey_manager.py`: Parses and validates shortcut bindings and manages a backend.
- `core/key_matcher.py`: Tracks key-down/up, modifiers, auto-repeat and suppression decisions.
- `core/profile_manager.py`: Creates, updates, lists and selects profiles.
- `core/settings_store.py`: Validates, caches and persists application settings.
- `adapters/windows_audio.py`: Windows implementation for Spotify session volume.
- `adapters/windows_loopback.py`: Discord process-loopback capture.
- `adapters/windows_keyboard_hook.py`: Low-level keyboard hook implementation.
- `adapters/process_monitor.py`: Process name, PID and foreground process discovery.
- `adapters/spotify.py`: Spotify playback control integration.
- `database/database.py` and `database/migrations.py`: SQLite connection, transactions and schema evolution.
- `app/`: UI, pages, widgets, theme, window, tray, and single-instance support.
- `tests/`: Automated tests for policy, engine, controller, detectors, hotkeys, VAD, profiles, Windows adapters and UI smoke behavior.

## 6. Development environment setup

### Supported environment

The repository's README specifies:

- Windows 10 or Windows 11, 64-bit.
- Python 3.12 or newer.
- Spotify Desktop.
- Discord Desktop for voice ducking.
- Windows 11 or Windows 10 build 20348+ for the current Discord per-process loopback capability.

The actual Windows APIs are not available on other operating systems. Demo mode and mock adapters are provided so some UI and core behavior can be explored outside the full Windows integration environment.

### Install Python

1. Install Python 3.12 or newer.
2. Enable **Add python.exe to PATH** in the installer.
3. Open Command Prompt and run:

```bat
python --version
```

Confirm that the command reports Python 3.12 or newer.

### Clone and install

```bat
git clone https://github.com/officialsavindu/GameMix.git
cd GameMix
setup.bat
```

The setup script creates a local `.venv` if it does not exist, activates it, upgrades pip and installs `requirements.txt`.

Run automated tests:

```bat
run_tests.bat
```

Launch the actual application:

```bat
run_gamemix.bat
```

Launch with verbose logging:

```bat
run_gamemix_debug.bat
```

Launch demo mode:

```bat
run_demo.bat
```

Use Command Prompt for the included batch scripts. The README's quick-start workflow is written for Command Prompt.

## 7. Start-up sequence and dependency injection

The application begins in `main.py`.

The entry point:

1. Parses `--minimized`, `--demo`, `--debug`, and optional `--db` arguments.
2. Creates the application data directory under `%APPDATA%\GameMix` (or a home-directory fallback).
3. Configures file logging.
4. Creates the Qt application and sets its application name.
5. Acquires a single-instance lock.
6. Calls `build_controller()` from `core/bootstrap.py`.
7. Constructs the main window and system tray.
8. Connects hotkey-originated UI requests to the Qt thread using a Qt signal.
9. Connects application exit to controller shutdown.
10. Starts the controller and enters the Qt event loop.

### Why use a bootstrap module?

The UI should not decide which low-level Windows implementation to construct. `core/bootstrap.py` is the composition root: it creates settings and profiles, selects adapters, creates the engine and controller, and attaches detector and hotkey services.

Real mode on Windows selects the Windows audio adapter, Spotify control, Windows keyboard hook, process monitor, and process-loopback capture.

Demo mode—or a non-Windows run—selects mock audio, null Spotify playback control, fake hotkeys, and synthetic audio.

This approach is dependency injection: the core receives implementations that satisfy the interfaces it expects.

## 8. Spotify-only volume control

This is one of the most important engineering constraints in GameMix.

Windows exposes audio sessions for individual applications. GameMix uses the Spotify session rather than changing the master output volume.

The Windows adapter in `adapters/windows_audio.py` uses pycaw and the Windows Core Audio interfaces. It locates the Spotify process/session and operates on the Spotify session volume interface.

### Why this matters

Changing the Windows master volume would reduce the game, Discord, browser, and every other application. That would defeat the product's purpose.

The adapter boundary should expose a small set of operations to the core, such as reading and setting the target application's volume, while hiding COM and Windows-specific details.

### Proof-of-concept first

The repository includes `tools/spotify_volume_poc.py` and `run_poc.bat`. The purpose is to validate the critical assumption independently before relying on it throughout the application.

The manual checklist expects the user to:

1. Play music in Spotify.
2. Open Windows Volume Mixer.
3. Run the proof of concept.
4. Confirm Spotify's session slider is the one affected.
5. Confirm the Windows master volume and other application sliders remain unchanged.

Do not treat a successful import or a connected COM object as proof of correct behavior. Verify the actual session in Windows.

### Reconnection

Spotify may be closed and reopened while GameMix is running. The engine/adapter path therefore needs to tolerate a missing session and reconnect when Spotify becomes available. The manual test checklist explicitly covers this scenario.

## 9. Audio policy: the source of truth

GameMix does not scatter volume decisions across UI buttons and detectors. Its priority rules are centralized in `core/audio_policy.py`.

The current priority order is:

1. Manual mute → 0%.
2. Discord speech while ducking is enabled → profile ducking volume.
3. Manual boost → profile boost volume.
4. Otherwise → profile normal volume.

The active profile is either the detected game's profile or Default.

This ordering is deliberate. Manual mute must win even when Discord speech is detected. Speech ducking must take precedence over boost so conversation remains audible. Once speech ends, the policy should return to boost if boost is still enabled.

### Decision function

The policy is designed as pure logic: it receives state inputs and a profile and produces an audio decision. It does not enumerate Windows devices, access the database, create threads, or render UI.

That makes it straightforward to test combinations of inputs.

Example decision table:

| Manual mute | Discord speaking | Boost | Result |
|---|---|---|---|
| On | No | No | 0% |
| On | Yes | Yes | 0% |
| Off | Yes | No | Ducking volume |
| Off | Yes | Yes | Ducking volume |
| Off | No | Yes | Boost volume |
| Off | No | No | Normal profile volume |

The mute transition is capped at 120 ms in the policy to make it feel immediate without an abrupt click.

## 10. Audio engine and smooth transitions

`core/audio_engine.py` is responsible for carrying out the policy's decision.

Keep the distinction clear:

- **Policy** decides what the target volume should be.
- **Engine** moves the real Spotify session toward that target.
- **Adapter** performs the platform-specific volume operation.

The engine runs audio work away from the UI thread. It receives state changes, applies volume targets, reports connection and volume status, and supports smooth transitions and reconnection behavior.

### Why a worker thread?

Windows audio discovery and device/session calls should not block the Qt event loop. If the UI thread waits on slow audio operations, the window may freeze or controls may feel delayed.

### Fades

A fade moves volume from its current value to a target over a configured interval. This reduces unpleasant jumps and audio clicks.

The repository also includes `core/volume_fade.py`, which isolates fade calculations for testing.

When implementing a fade system, test:

- Start and end values.
- Zero-duration or very short transitions.
- Replacing an in-progress target.
- Mute behavior.
- Repeated state updates.
- Engine shutdown while a transition is active.

The exact implementation details should be read alongside the current `core/audio_engine.py` and `core/volume_fade.py`; this document describes their architectural responsibilities rather than reproducing every line of code.

## 11. Discord voice detection pipeline

The Discord subsystem is more than checking whether Discord is running. The objective is to determine whether a remote participant is speaking, without recording or uploading the conversation.

The current pipeline is:

```text
Discord process discovery
        │
        ▼
Find Discord root process / PID
        │
        ▼
Windows process-loopback capture
        │
        ▼
Read short audio frames
        │
        ▼
Prepare samples for VAD
        │
        ▼
WebRTC Voice Activity Detection
        │
        ▼
Attack / release timing and sensitivity
        │
        ▼
Speaking state callback
        │
        ▼
GameMixController.on_speaking(...)
        │
        ▼
AudioPolicy recalculates target
        │
        ▼
AudioEngine changes Spotify volume
```

### Process-loopback capture

`adapters/windows_loopback.py` provides the Windows-specific capture implementation. It targets the Discord process tree rather than capturing all system output.

This is critical: if GameMix listened to the entire output device, music from Spotify or game sounds could be mistaken for a person speaking.

The application has process names configured for Discord variants, including stable, PTB and Canary names.

### Voice Activity Detection

`core/vad.py` and the WebRTC VAD dependency classify short audio frames as speech or non-speech. VAD is not speech recognition: it does not need to transcribe words or identify what someone said.

Sensitivity controls how readily quieter speech is accepted.

### Attack and release timing

Real voice audio is not perfectly continuous. A person can pause briefly between words. If GameMix instantly restored music during every small gap, the volume would pump up and down.

Two timing controls reduce this:

- **Speech attack:** how long speech evidence must persist before entering ducking mode.
- **Silence release:** how long silence must persist before restoring normal/boost volume.

The settings model validates these values so they remain within configured bounds.

### Privacy

The README states that Discord audio is analysed in memory in 20 ms frames and discarded. It is not recorded, saved or uploaded. GameMix reads process names and does not inspect game memory.

Keep this promise true in future versions. Avoid adding audio recording, network transmission, or persistent audio buffers unless the product's privacy model is deliberately redesigned and clearly disclosed.

### Compatibility behavior

The repository documents Discord voice detection as requiring Windows 11 or Windows 10 build 20348+ for the required per-process audio capture capability. On unsupported Windows versions, the UI should report the unsupported state rather than silently falling back to capturing all system audio.

## 12. Game detection and profiles

Game profiles let the user define different audio behavior for different games.

A profile can contain values such as:

- Normal Spotify volume.
- Ducking volume.
- Boost volume.
- Transition duration.
- Executable names used to associate a running game with the profile.

`core/game_detector.py` monitors processes and foreground application information. It maps detected executable names to profiles and notifies the controller when the active game changes.

The controller switches the active policy profile. The policy then uses the new profile values for subsequent decisions.

### Foreground-game rule

When multiple games are open, the foreground game should win. When the user alt-tabs to the desktop, the documented manual test expects the last active game's profile to remain until another game is selected or the game closes.

When the game closes, the detector should return to Default.

### Profile persistence

`core/profile_manager.py` owns profile CRUD and mapping behavior. Profiles are persisted in SQLite and survive application restarts.

When a profile is edited while active, listeners allow the current state to be recalculated without requiring a full application restart.

## 13. Global shortcuts and keyboard handling

GameMix supports combinations such as Ctrl+Alt+M and configurable single keys such as M.

The repository uses a low-level Windows keyboard hook as the default backend. A legacy RegisterHotKey adapter remains in the codebase but is documented as unused by the current default path.

### Why a low-level hook?

The standard RegisterHotKey API is suitable for many key combinations, but the product also needs single-key bindings and optional suppression of a key so the foreground game does not receive it.

The low-level hook receives keyboard events and passes the event information into a testable key-matching layer.

### Keep the hook callback small

Windows expects low-level hook callbacks to return promptly. The implementation therefore keeps the callback path small and queues matched actions for a dispatcher thread.

The callback should not perform expensive UI work, database operations, or long-running audio calls.

### Key matching responsibilities

`core/key_matcher.py` handles the logic that can be unit-tested without installing a real Windows hook:

- Key down and key up.
- Modifier matching.
- Auto-repeat protection.
- Matching configured bindings.
- Injected event handling.
- Whether a matched key should be suppressed.

The backend translates Win32 events into these decisions.

### Pass-through and Block key

- **Pass-through:** GameMix reacts, then allows the key to continue to the foreground application.
- **Block key:** GameMix reacts and suppresses the key so the foreground application does not receive it.

Blocking is powerful and potentially disruptive. Make its status visible, provide a clear way to disable it, and test that normal keyboard behavior returns after GameMix exits.

### Thread boundary

A hotkey may fire on a non-UI thread. The entry point uses a Qt signal bridge to route window visibility requests safely to the Qt GUI thread. Maintain this rule: do not manipulate Qt widgets directly from the low-level hook thread.

### Known limitations from the project README

- Shortcuts may not work inside games running as administrator when GameMix is not elevated.
- Single-key shortcuts can also fire while typing in chat.
- Shift+M does not trigger the lower-case M binding.
- Blocking a key means the foreground application will not receive that key while the binding is active.

These are product trade-offs that must be documented, not hidden.

## 14. Settings and persistence

GameMix stores settings and profiles locally in SQLite.

The database layer in `database/database.py`:

- Opens the SQLite database.
- Enables foreign keys.
- Uses WAL mode for file-backed databases.
- Serializes access with a re-entrant lock.
- Provides explicit transaction handling.
- Applies database migrations.

The default database path is:

```text
%APPDATA%\GameMix\gamemix.db
```

Settings are represented by a typed `AppSettings` dataclass in `core/settings_store.py`. The store loads known values, validates them, caches the current settings, and writes updates to the database.

### Validation matters

Never trust persisted or UI-provided settings. Validate values before applying them. The current settings model clamps values such as VAD sensitivity, speech attack, silence release, and process polling interval, and restricts hotkey action names to known actions.

### Database migrations

Keep schema changes versioned through `database/migrations.py`. Do not rely on the current database being empty. A user upgrading GameMix may already have settings and profiles that must remain intact.

## 15. UI, dashboard, tray, and single-instance behavior

The PySide6 application is separated from the core.

The `app/` package includes:

- Dashboard for current connection, volume and mode information.
- Profiles page for game profiles.
- Settings page for Discord detection, shortcuts, startup and other configuration.
- Shared widgets and icons.
- Theme and styles.
- Main window.
- System tray menu and controls.
- Single-instance behavior.

The main application sets `quitOnLastWindowClosed(False)`, allowing the window to hide while the application remains active in the tray.

The single-instance helper prevents multiple controllers from fighting over the same Spotify session or registering duplicate hooks. If a second launch is attempted, it asks the existing instance to bring its window forward.

### UI-state pattern

The controller exposes immutable state snapshots and listeners. The UI renders the latest snapshot and invokes controller commands. Keep the UI declarative: display the state, do not recalculate the audio priority in widgets.

## 16. Demo mode and mock adapters

Demo mode is important because developers and reviewers may not have Spotify, Discord, or the right Windows audio environment available.

The demo path uses:

- Mock Spotify audio adapter.
- Null Spotify playback control.
- Fake hotkey backend.
- Synthetic voice frames from `core/demo_audio.py`.
- A separate demo database path by default.

This lets the UI demonstrate speaking/ducking transitions without capturing actual Discord audio.

Run it with:

```bat
run_demo.bat
```

Or:

```bat
.venv\Scripts\python.exe main.py --demo
```

Keep demo behavior clearly labelled. A simulated connection must never be presented as proof that the Windows adapter works on a real machine.

## 17. Logging and diagnostics

GameMix configures logs under:

```text
%APPDATA%\GameMix\logs\gamemix.log
```

Use logs to capture lifecycle events, adapter connection/disconnection, detector status, hotkey registration failures, and unexpected exceptions.

Good diagnostics should answer:

- Did the application start?
- Which mode is active: real or demo?
- Did Spotify's session become available?
- Did Discord process discovery succeed?
- Is process-loopback capture supported?
- Why did a hotkey fail to register?
- Did a worker or device fail to stop?

Avoid logging private audio content. Log state transitions and errors, not captured speech or raw audio.

Debug launch:

```bat
run_gamemix_debug.bat
```

## 18. Testing strategy

GameMix has a pytest suite covering the platform-independent logic and selected adapter/UI behavior. The repository includes tests for:

- Audio engine.
- Audio policy.
- Controller.
- Discord detector.
- Game detection.
- Hotkeys.
- Key matching.
- Keyboard hook backend.
- Profiles.
- UI smoke behavior.
- VAD.
- Volume fades.
- Windows audio adapter.
- Windows modules.

Run:

```bat
run_tests.bat
```

### Unit tests vs real Windows tests

Automated tests can verify policy decisions, event sequencing, state transitions, validation and mock behavior. They cannot fully prove that a given Windows machine exposes the expected audio session or that a real Discord call produces clean process-loopback frames.

For that reason, the repository also contains `docs/MANUAL_TEST_CHECKLIST.md`.

### Essential manual acceptance tests

1. **Spotify isolation:** verify only the Spotify session volume moves.
2. **Reconnect:** close and reopen Spotify while GameMix is running.
3. **Speech ducking:** a remote participant speaks and Spotify ducks; silence restores it.
4. **Priority:** mute remains at zero during speech; speech overrides boost; boost resumes after speech.
5. **Game profile:** launch a game and verify its profile becomes active.
6. **Multiple games:** foreground game selection behaves as documented.
7. **Hotkeys:** pass-through and Block key behavior are correct.
8. **Shutdown:** hook and worker threads stop, and keys behave normally after exit.
9. **Unsupported OS:** Discord detection reports unsupported without unsafe fallback.
10. **Startup and tray:** single instance, minimize, tray, and startup options work.

For every failed manual test, record the Windows version, steps, expected result, actual result, and relevant log excerpt.

## 19. Build a distributable application

GameMix includes `requirements-build.txt`, `gamemix.spec`, and `build_exe.bat` for PyInstaller packaging.

The spec file:

- Starts from `main.py`.
- Collects required comtypes and pycaw submodules.
- Includes WebRTC VAD modules.
- Bundles the resources directory.
- Excludes unnecessary Qt modules and pytest.
- Uses the GameMix icon.
- Builds a windowed application without a console.
- Does not request administrator privileges.

Build using the included script:

```bat
build_exe.bat
```

The README indicates the output is:

```text
dist\GameMix\GameMix.exe
```

This is a PyInstaller onedir-style distribution, not necessarily a single self-contained executable. Test the entire output folder on a clean Windows environment.

### Release checklist

- Run automated tests.
- Complete the manual checklist.
- Build from a clean environment.
- Test on a second Windows machine or clean VM.
- Confirm all required runtime files are included.
- Confirm the app does not require administrator privileges.
- Verify application data and logs are written under the expected user profile.
- Test install, launch, update and uninstall behavior.
- Publish a version number and clear release notes.
- Explain Windows and Discord compatibility requirements.

## 20. Security, privacy, and reliability

GameMix is a local desktop application, but it still needs careful engineering.

### Least privilege

The application is designed not to require administrator rights. Do not add elevation unless a specific requirement makes it unavoidable. The low-level hook's limitations with elevated foreground applications should be documented rather than addressed by automatically elevating the whole app.

### Audio privacy

Discord audio should be handled in memory only. Do not add audio uploads or recordings without an explicit product decision and transparent user consent.

### Process inspection

GameMix uses process names and process information for detection. It does not need to read game memory or modify game processes.

### Safe failure behavior

- If Discord is unavailable, restore or preserve the correct non-ducked policy state.
- If process-loopback capture is unsupported, show an explicit status.
- If Spotify is unavailable, keep the app usable and reconnect later.
- If a hotkey conflicts, show which action failed.
- If a worker fails, log the exception and shut down cleanly.
- If a stored setting is invalid, validate or fall back safely.

## 21. Common troubleshooting

### Setup cannot find Python

Install Python 3.12+ and enable Add Python to PATH. Close and reopen Command Prompt, then run `python --version`.

### Spotify is not detected

Confirm Spotify Desktop is running and playing audio. Check Windows Volume Mixer for a Spotify session. Inspect the application log and run the repository's Spotify proof-of-concept.

### Discord status is Unsupported

Check Windows version with `winver`. The current process-loopback implementation documents Windows 11 or Windows 10 build 20348+ as a requirement.

### Discord speech does not trigger ducking

Check that Discord is running and that the correct process is detected. Review sensitivity, speech attack and silence release settings. Use verbose logs and the manual test checklist. Confirm that the captured process stream contains the expected remote participant audio.

### Hotkeys do not work in a game

Check whether the game is running as administrator. Verify the binding is active and not duplicated. Test the key in a normal desktop application. Review the detailed limitations in `docs/HOTKEYS.md`.

### Keyboard input is swallowed

Check whether Block key is enabled for that binding. Disable suppression in settings. Exit GameMix if necessary; the hook should be removed during shutdown.

### Audio sounds abrupt

Review profile transition duration and the volume-fade behavior. Reproduce with a known profile and capture logs.

## 22. Development workflow for extending GameMix

When adding a feature, follow the existing boundaries.

1. Write a user-visible requirement and define acceptance criteria.
2. Decide which layer owns the behavior.
3. Put platform-independent decisions in `core/`.
4. Put Windows API calls in `adapters/`.
5. Keep Qt widgets in `app/`.
6. Persist new settings through `SettingsStore` and version schema changes with migrations.
7. Add unit tests with mock dependencies.
8. Add manual acceptance steps for behavior that requires Windows audio, real Spotify, or Discord.
9. Update README and the relevant technical documentation.
10. Run tests and manually verify the integrated workflow.

### Example: adding a new audio mode

- Add the mode and inputs to the model.
- Extend the pure policy decision function.
- Add controller commands/state if required.
- Ensure the engine receives the resulting target volume.
- Add tests for priority interactions.
- Add a UI control that invokes the controller rather than modifying the adapter directly.
- Document how the mode interacts with mute and speech ducking.

### Example: adding another game profile

- Add the profile through ProfileManager.
- Associate executable names with the profile.
- Ensure GameDetector can resolve the process.
- Test foreground selection and game exit.
- Verify that edits to the active profile update the audio target.

## 23. Design decisions and trade-offs

| Decision | Benefit | Trade-off |
|---|---|---|
| Spotify-only session volume | Game audio and voice remain unchanged | Depends on Spotify session discovery |
| Process-loopback Discord capture | Avoids listening to unrelated system output | Windows-version/API compatibility |
| WebRTC VAD | Lightweight speech/non-speech classification | Sensitivity and false-positive tuning |
| Central audio policy | Predictable priority behavior and easy testing | New modes must be added to one policy model |
| Worker-based engine | Keeps blocking audio work away from UI | Thread lifecycle and synchronization complexity |
| Low-level keyboard hook | Single-key and suppression support | Must keep callback fast; elevated apps can be a limitation |
| SQLite | Local, simple persistence | Migrations and corruption handling still matter |
| Mock/demo adapters | Development without live integrations | Demo success does not prove real Windows behavior |

## 24. Current limitations to communicate honestly

The current README and manual checklist document important constraints:

- The project targets Windows 10/11, not macOS or Linux for full functionality.
- Discord voice detection requires the documented Windows process-loopback capability.
- Global hotkeys may not work inside applications running with higher privileges.
- Single-key hotkeys can conflict with normal typing unless the user chooses their bindings and suppression behavior carefully.
- Block key intentionally prevents the foreground application from receiving the configured key.
- The current default hotkey backend is the low-level keyboard hook; the RegisterHotKey backend is legacy/unused.
- Real audio behavior still requires manual testing on supported Windows hardware.
- The application controls Spotify's session volume; it is not a universal audio mixer.

Do not claim broader compatibility or reliability than testing supports.

## 25. Further engineering improvements

These are potential future improvements, not claims about features already implemented:

1. **Release automation:** Build and test Windows artifacts in GitHub Actions.
2. **Installer and updater:** Provide a signed installer and controlled update flow.
3. **Crash diagnostics:** Offer an opt-in diagnostic bundle with sensitive data excluded.
4. **Device-change tests:** Improve automated coverage for audio device removal and reappearance.
5. **Compatibility matrix:** Test Windows builds, Spotify versions, Discord variants, and common game privilege levels.
6. **Hotkey UX:** Add clearer warnings for single-key conflicts and a recovery path for accidental suppression.
7. **Audio telemetry:** Display capture health, frame drops, reconnect state and VAD confidence without storing audio.
8. **Accessibility:** Keyboard navigation, contrast validation and screen-reader labels.
9. **Packaging verification:** Automated clean-machine smoke tests for packaged builds.
10. **Documentation:** Add architecture diagrams, supported-platform policy, release notes and known-issues tracking.

Prioritize reliability and onboarding before adding more modes. A small audio controller that works predictably is better than a larger one that randomly loses its capture device or hotkeys.

## 26. Final system flow

The full behavior can be summarized as:

```text
User launches GameMix
        │
        ▼
main.py initializes Qt, logging and single-instance lock
        │
        ▼
bootstrap.py constructs adapters, stores, engine and controller
        │
        ▼
controller starts engine, game detector, Discord detector and hotkeys
        │
        ├────────────── Spotify session discovered
        │
        ├────────────── Discord process audio captured
        │                         │
        │                         ▼
        │                    VAD detects speech
        │                         │
        ├────────────── Game detector selects profile
        │                         │
        ├────────────── User invokes a hotkey or UI command
        │                         │
        ▼                         ▼
              AudioPolicy computes priority decision
                              │
                              ▼
                       AudioEngine applies target
                              │
                              ▼
                 Windows Spotify session volume changes
                              │
                              ▼
                    Controller publishes state to UI
```

## 27. Conclusion

GameMix is not simply a volume slider with a gaming-themed interface. Its engineering challenge is coordinating multiple asynchronous systems—Windows audio sessions, process-specific audio capture, voice activity detection, game detection, global keyboard events, persistent settings, and a responsive desktop UI—without allowing those systems to interfere with one another.

The most important architectural principles are:

- Keep policy separate from platform integration.
- Keep Windows APIs behind adapters.
- Keep the UI out of the audio engine.
- Use explicit priority rules for all volume decisions.
- Keep callbacks short and move work to the appropriate worker.
- Test pure logic automatically and real device behavior manually.
- Treat privacy and clean shutdown as product requirements.

That separation is what makes GameMix understandable, testable, and maintainable as it grows.

---

## Appendix A — Useful repository commands

```bat
:: Install dependencies
setup.bat

:: Run automated tests
run_tests.bat

:: Start real application
run_gamemix.bat

:: Start with debug logs
run_gamemix_debug.bat

:: Start demo mode
run_demo.bat

:: Run Spotify session proof-of-concept
run_poc.bat

:: Build packaged application
build_exe.bat
```

## Appendix B — Primary source files

For implementation-level study, read these files in this order:

1. `main.py`
2. `core/bootstrap.py`
3. `core/controller.py`
4. `core/audio_policy.py`
5. `core/audio_engine.py`
6. `adapters/windows_audio.py`
7. `core/discord_detector.py`
8. `adapters/windows_loopback.py`
9. `core/vad.py`
10. `core/game_detector.py`
11. `core/hotkey_manager.py`
12. `core/key_matcher.py`
13. `adapters/windows_keyboard_hook.py`
14. `core/profile_manager.py`
15. `core/settings_store.py`
16. `database/database.py`
17. `tests/` and `docs/MANUAL_TEST_CHECKLIST.md`

This document is an architectural and development guide based on the repository's current structure and documentation. For exact implementation behavior, the source code and manual test results remain authoritative.
