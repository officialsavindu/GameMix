import pytest

from core.profile_manager import ProfileError, ProfileManager
from core.settings_store import DEFAULT_HOTKEYS, SettingsStore
from database.database import Database
from models.profile import Profile


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


def test_builtin_profiles_seeded(db):
    pm = ProfileManager(db)
    names = {p.name: p for p in pm.list_profiles()}
    assert set(names) == {"Default", "Valorant", "Roblox"}
    assert names["Roblox"].duck_volume == 0.30 and names["Roblox"].transition_ms == 500
    assert names["Valorant"].boost_volume == 0.85
    assert "valorant-win64-shipping.exe" in names["Valorant"].executables
    assert pm.default_profile().is_default


def test_crud_roundtrip_and_persistence(tmp_path):
    path = tmp_path / "p.db"
    db = Database(path)
    pm = ProfileManager(db)
    created = pm.create(Profile("CS2", 0.6, 0.15, 0.9, 250, ("cs2.exe",)))
    pm.update(created.with_changes(normal_volume=0.55, executables=("cs2.exe", "csgo.exe")))
    db.close()
    pm2 = ProfileManager(Database(path))
    cs = pm2.get("cs2")
    assert cs.normal_volume == 0.55 and cs.executables == ("cs2.exe", "csgo.exe")
    pm2.delete(cs.id)
    assert pm2.get("CS2") is None


def test_duplicate_name_rejected(db):
    pm = ProfileManager(db)
    with pytest.raises(ProfileError):
        pm.create(Profile("valorant"))


def test_executable_cannot_belong_to_two_profiles(db):
    pm = ProfileManager(db)
    with pytest.raises(ProfileError, match="Valorant"):
        pm.create(Profile("Other", executables=("VALORANT-Win64-Shipping.exe",)))


def test_default_cannot_be_deleted_or_get_exes(db):
    pm = ProfileManager(db)
    d = pm.default_profile()
    with pytest.raises(ProfileError):
        pm.delete(d.id)
    with pytest.raises(ProfileError):
        pm.update(d.with_changes(executables=("x.exe",)))
    pm.update(d.with_changes(normal_volume=0.5))
    assert pm.default_profile().normal_volume == 0.5


def test_executable_map(db):
    m = ProfileManager(db).executable_map()
    assert m["robloxplayerbeta.exe"].name == "Roblox"


def test_listener_called_on_change(db):
    pm = ProfileManager(db)
    calls = []
    pm.add_listener(lambda: calls.append(1))
    pm.create(Profile("Apex", executables=("r5apex.exe",)))
    assert calls


def test_settings_defaults_and_save(tmp_path):
    db = Database(tmp_path / "s.db")
    store = SettingsStore(db)
    s = store.get()
    assert s.hotkeys == DEFAULT_HOTKEYS
    assert (s.speech_attack_ms, s.silence_release_ms) == (150, 1000)
    store.update(vad_sensitivity=9, silence_release_ms=1500, hotkeys={"toggle_mute": "Ctrl+Shift+M"})
    db.close()
    again = SettingsStore(Database(tmp_path / "s.db")).get()
    assert again.vad_sensitivity == 3  # clamped
    assert again.silence_release_ms == 1500
    assert again.hotkeys["toggle_mute"] == "Ctrl+Shift+M"
    assert again.hotkeys["toggle_boost"] == "Ctrl+Alt+D"
    assert again.hotkey_suppress == {a: False for a in DEFAULT_HOTKEYS}


def test_hotkey_suppress_persists_and_ignores_unknown_actions(tmp_path):
    db = Database(tmp_path / "k.db")
    SettingsStore(db).update(hotkeys={"toggle_mute": "M"}, hotkey_suppress={"toggle_mute": True, "bogus": True})
    db.close()
    again = SettingsStore(Database(tmp_path / "k.db")).get()
    assert again.hotkeys["toggle_mute"] == "M"
    assert again.hotkey_suppress["toggle_mute"] is True and "bogus" not in again.hotkey_suppress


def test_migrations_idempotent(tmp_path):
    path = tmp_path / "m.db"
    Database(path).close()
    db = Database(path)
    assert len(ProfileManager(db).list_profiles()) == 3
