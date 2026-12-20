"""Main dashboard page."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from app import theme
from app.widgets import ActivityMeter, BigButton, Card, InfoTile, StatusPill, VolumeRing, label
from core.controller import AppState, GameMixController
from core.discord_detector import DiscordStatus
from core.settings_store import DEFAULT_HOTKEYS
from core.vad import SENSITIVITY_LABELS

DISCORD_COLORS = {
    DiscordStatus.LISTENING: theme.SUCCESS,
    DiscordStatus.SPEAKING: theme.WARNING,
    DiscordStatus.WAITING: theme.DIM,
    DiscordStatus.DISABLED: theme.DIM,
    DiscordStatus.UNSUPPORTED: theme.DANGER,
    DiscordStatus.ERROR: theme.DANGER,
}


class DashboardPage(QWidget):
    def __init__(self, controller: GameMixController) -> None:
        super().__init__()
        self.setObjectName("Page")
        self.c = controller
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(18)

        # Header
        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("Dashboard", "PageTitle"))
        titles.addWidget(label("Spotify volume, managed automatically while you play.", "PageSubtitle"))
        header.addLayout(titles, 1)
        self.spotify_pill = StatusPill("Spotify")
        self.discord_pill = StatusPill("Discord")
        header.addWidget(self.spotify_pill, 0, Qt.AlignmentFlag.AlignTop)
        header.addSpacing(8)
        header.addWidget(self.discord_pill, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        # Hero row
        hero_row = QHBoxLayout()
        hero_row.setSpacing(18)
        hero = Card(object_name="HeroCard")
        hero.body.setContentsMargins(28, 24, 28, 24)
        hero_inner = QHBoxLayout()
        hero_inner.setSpacing(24)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(label("AUDIO MODE", "CardTitle"))
        self.mode_label = label("NORMAL")
        left.addWidget(self.mode_label)
        self.mode_desc = label("", "PageSubtitle", wrap=True)
        left.addWidget(self.mode_desc)
        left.addSpacing(10)
        self.profile_chip = label("", "Pill")
        chip_row = QHBoxLayout()
        chip_row.addWidget(self.profile_chip)
        chip_row.addStretch(1)
        left.addLayout(chip_row)
        self.game_caption = label("", "Caption")
        left.addWidget(self.game_caption)
        left.addStretch(1)
        hero_inner.addLayout(left, 1)
        self.ring = VolumeRing()
        hero_inner.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignVCenter)
        hero.body.addLayout(hero_inner)
        hero_row.addWidget(hero, 3)

        voice = Card("Discord voice activity")
        self.meter = ActivityMeter()
        voice.body.addWidget(self.meter, 1)
        self.voice_state = label("—", "ValueLarge")
        self.voice_caption = label("", "Caption", wrap=True)
        voice.body.addWidget(self.voice_state)
        voice.body.addWidget(self.voice_caption)
        hero_row.addWidget(voice, 2)
        root.addLayout(hero_row, 1)

        # Info tiles
        tiles = QGridLayout()
        tiles.setSpacing(18)
        self.tile_spotify = InfoTile("Spotify")
        self.tile_game = InfoTile("Active game")
        self.tile_profile = InfoTile("Profile")
        self.tile_detect = InfoTile("Voice detection")
        for i, t in enumerate((self.tile_spotify, self.tile_game, self.tile_profile, self.tile_detect)):
            tiles.addWidget(t, 0, i)
        for t in (self.tile_spotify, self.tile_game, self.tile_profile, self.tile_detect):
            t.setFixedHeight(118)
        root.addLayout(tiles)

        # Controls
        controls = QHBoxLayout()
        controls.setSpacing(18)
        self.btn_mute = BigButton("Mute music", DEFAULT_HOTKEYS["toggle_mute"], checkable=True, danger=True)
        self.btn_boost = BigButton("Boost", DEFAULT_HOTKEYS["toggle_boost"], checkable=True)
        self.btn_reset = BigButton("Reset volume", DEFAULT_HOTKEYS["reset"])
        self.btn_play = BigButton("Play / Pause", DEFAULT_HOTKEYS["play_pause"])
        self.btn_mute.clicked.connect(lambda: self.c.toggle_mute())
        self.btn_boost.clicked.connect(lambda: self.c.toggle_boost())
        self.btn_reset.clicked.connect(lambda: self.c.reset())
        self.btn_play.clicked.connect(lambda: self.c.play_pause())
        for b in (self.btn_mute, self.btn_boost, self.btn_reset, self.btn_play):
            controls.addWidget(b)
        root.addLayout(controls)

    def refresh(self, s: AppState) -> None:
        color = theme.MODE_COLORS[s.mode]
        self.mode_label.setText(s.mode.value)
        self.mode_label.setStyleSheet(f"font-size: 46px; font-weight: 800; letter-spacing: 2px; color: {color};")
        self.mode_desc.setText(theme.MODE_DESCRIPTIONS[s.mode])
        self.profile_chip.setText(f"{s.profile_name} profile")
        self.game_caption.setText(f"Detected game: {s.active_game_exe}" if s.active_game_exe
                                  else "No game running — using your default volumes")
        self.ring.set_values(s.spotify_volume, s.target_volume, color, s.spotify_connected)

        self.spotify_pill.set_status("Spotify connected" if s.spotify_connected else "Spotify not found",
                                     theme.SUCCESS if s.spotify_connected else theme.DANGER)
        dcolor = DISCORD_COLORS.get(s.discord_status, theme.DIM)
        self.discord_pill.set_status(f"Discord · {s.discord_status.value}", dcolor)

        active = s.discord_status in (DiscordStatus.LISTENING, DiscordStatus.SPEAKING)
        self.meter.push(s.discord_level_db, s.discord_speaking, active)
        self.voice_state.setText("Friend speaking" if s.discord_speaking else s.discord_status.value)
        self.voice_state.setStyleSheet(f"color: {theme.WARNING};" if s.discord_speaking else "")
        cfg = self.c.settings.get()
        captions = {
            DiscordStatus.WAITING: "Open Discord and join a voice channel.",
            DiscordStatus.DISABLED: "Discord ducking is turned off in Settings.",
            DiscordStatus.UNSUPPORTED: "Per-app capture needs Windows 11 (or Windows 10 build 20348+).",
            DiscordStatus.ERROR: s.discord_detail or "Capture failed — retrying.",
        }
        self.voice_caption.setText(captions.get(
            s.discord_status,
            f"Ducks after {cfg.speech_attack_ms} ms of speech, restores after {cfg.silence_release_ms} ms of silence."))

        vol = f"{round(s.spotify_volume * 100)}%" if s.spotify_volume is not None else "—"
        self.tile_spotify.set("Connected" if s.spotify_connected else "Not running",
                              f"Session volume {vol}" if s.spotify_connected else "Open Spotify and play a song",
                              theme.SUCCESS if s.spotify_connected else theme.MUTED)
        self.tile_game.set(s.profile_name if s.active_game_exe else "No game",
                           s.active_game_exe or "Waiting for a game to start")
        prof = self.c.policy_profile()
        self.tile_profile.set(prof.name, f"Normal {round(prof.normal_volume*100)}% · Duck {round(prof.duck_volume*100)}%"
                                         f" · Boost {round(prof.boost_volume*100)}%")
        self.tile_detect.set("On" if cfg.discord_ducking_enabled else "Off",
                             f"Sensitivity: {SENSITIVITY_LABELS[cfg.vad_sensitivity]}",
                             theme.SUCCESS if cfg.discord_ducking_enabled else theme.MUTED)

        for btn, checked in ((self.btn_mute, s.manual_mute), (self.btn_boost, s.manual_boost)):
            if btn.isChecked() != checked:
                btn.blockSignals(True)
                btn.setChecked(checked)
                btn.blockSignals(False)
        self.btn_mute.set_texts("Unmute music" if s.manual_mute else "Mute music", cfg.hotkeys.get("toggle_mute") or "No shortcut")
        self.btn_boost.set_texts("Boost on" if s.manual_boost else "Boost", cfg.hotkeys.get("toggle_boost") or "No shortcut")
        self.btn_reset.set_texts("Reset volume", cfg.hotkeys.get("reset") or "No shortcut")
        self.btn_play.set_texts("Play / Pause", cfg.hotkeys.get("play_pause") or "No shortcut")
