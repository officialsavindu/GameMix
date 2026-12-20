"""CRUD for game profiles, persisted in SQLite."""
from __future__ import annotations

import logging
import sqlite3
import threading
from typing import Callable

from database.database import Database
from models.profile import Profile, normalize_exe

log = logging.getLogger("gamemix.profiles")


class ProfileError(ValueError):
    pass


class ProfileManager:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._lock = threading.RLock()
        self._listeners: list[Callable[[], None]] = []

    def add_listener(self, cb: Callable[[], None]) -> None:
        self._listeners.append(cb)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                log.exception("profile listener failed")

    # ---------------------------------------------------------------- reads
    def list_profiles(self) -> list[Profile]:
        rows = self._db.query(
            "SELECT id, name, normal_volume, duck_volume, boost_volume, transition_ms, is_default"
            " FROM profiles ORDER BY is_default DESC, name COLLATE NOCASE"
        )
        exes: dict[int, list[str]] = {}
        for pid, exe in self._db.query("SELECT profile_id, executable FROM profile_executables"):
            exes.setdefault(pid, []).append(exe)
        return [
            Profile(name, nv, dv, bv, int(t), tuple(exes.get(pid, ())), bool(d), pid)
            for pid, name, nv, dv, bv, t, d in rows
        ]

    def default_profile(self) -> Profile:
        for p in self.list_profiles():
            if p.is_default:
                return p
        raise ProfileError("Default profile missing")

    def get(self, name: str) -> Profile | None:
        for p in self.list_profiles():
            if p.name.lower() == name.lower():
                return p
        return None

    def executable_map(self) -> dict[str, Profile]:
        return {exe: p for p in self.list_profiles() for exe in p.executables}

    # --------------------------------------------------------------- writes
    def create(self, profile: Profile) -> Profile:
        if profile.is_default:
            raise ProfileError("Only one Default profile is allowed")
        with self._lock:
            self._check_exe_conflicts(profile, exclude_id=None)
            try:
                with self._db.transaction() as conn:
                    cur = conn.execute(
                        "INSERT INTO profiles(name, normal_volume, duck_volume, boost_volume, transition_ms, is_default)"
                        " VALUES (?,?,?,?,?,0)",
                        (profile.name, profile.normal_volume, profile.duck_volume, profile.boost_volume, profile.transition_ms),
                    )
                    new_id = cur.lastrowid
                    conn.executemany(
                        "INSERT INTO profile_executables(profile_id, executable) VALUES (?,?)",
                        [(new_id, e) for e in profile.executables],
                    )
            except sqlite3.IntegrityError as exc:
                raise ProfileError(f"A profile named '{profile.name}' already exists") from exc
        log.info("profile created", extra={"fields": {"name": profile.name}})
        self._notify()
        return profile.with_changes(id=new_id)

    def update(self, profile: Profile) -> Profile:
        if profile.id is None:
            raise ProfileError("Profile has no id")
        with self._lock:
            existing = {p.id: p for p in self.list_profiles()}.get(profile.id)
            if existing is None:
                raise ProfileError("Profile not found")
            if existing.is_default and profile.executables:
                raise ProfileError("The Default profile cannot have executables")
            self._check_exe_conflicts(profile, exclude_id=profile.id)
            try:
                with self._db.transaction() as conn:
                    conn.execute(
                        "UPDATE profiles SET name=?, normal_volume=?, duck_volume=?, boost_volume=?, transition_ms=?"
                        " WHERE id=?",
                        (profile.name, profile.normal_volume, profile.duck_volume, profile.boost_volume,
                         profile.transition_ms, profile.id),
                    )
                    conn.execute("DELETE FROM profile_executables WHERE profile_id=?", (profile.id,))
                    conn.executemany(
                        "INSERT INTO profile_executables(profile_id, executable) VALUES (?,?)",
                        [(profile.id, e) for e in profile.executables],
                    )
            except sqlite3.IntegrityError as exc:
                raise ProfileError(f"A profile named '{profile.name}' already exists") from exc
        self._notify()
        return profile.with_changes(is_default=existing.is_default)

    def delete(self, profile_id: int) -> None:
        with self._lock:
            target = {p.id: p for p in self.list_profiles()}.get(profile_id)
            if target is None:
                raise ProfileError("Profile not found")
            if target.is_default:
                raise ProfileError("The Default profile cannot be deleted")
            with self._db.transaction() as conn:
                conn.execute("DELETE FROM profiles WHERE id=?", (profile_id,))
        self._notify()

    def _check_exe_conflicts(self, profile: Profile, exclude_id: int | None) -> None:
        owners = {exe: p for p in self.list_profiles() if p.id != exclude_id for exe in p.executables}
        for exe in profile.executables:
            if normalize_exe(exe) in owners:
                raise ProfileError(f"{exe} is already assigned to '{owners[exe].name}'")
