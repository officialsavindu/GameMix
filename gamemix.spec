# PyInstaller spec — build with:  pyinstaller --noconfirm gamemix.spec
from PyInstaller.utils.hooks import collect_submodules

hidden = collect_submodules("comtypes") + collect_submodules("pycaw") + ["webrtcvad", "_webrtcvad"]

a = Analysis(
    ["main.py"],
    pathex=["."],
    datas=[("resources", "resources")],
    hiddenimports=hidden,
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="GameMix",
    icon="resources/icons/gamemix.ico",
    console=False,          # windowed app, logs go to %APPDATA%\GameMix\logs
    uac_admin=False,        # never needs administrator rights
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="GameMix", upx=False)
