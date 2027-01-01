# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for YTM Playlist Studio (Linux AppImage onedir & Windows single-file EXE)."""

from __future__ import annotations

import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
PACKAGING = ROOT / "packaging"

BUILD_MODE = os.environ.get("YTM_BUILD_MODE", "onedir").strip().lower()
APP_NAME = os.environ.get("YTM_EXE_NAME", "ytm-playlist-studio").strip()

datas = [
    (str(SRC / "ytm_manager" / "i18n" / "locales" / "*.json"), "ytm_manager/i18n/locales"),
]
datas += collect_data_files("ytmusicapi")

hiddenimports = [
    "PySide6.QtSvg",
    "PySide6.QtNetwork",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "ytm_manager.i18n.locales",
]

ico_path = PACKAGING / "ytm-playlist-studio.ico"
icon_arg = str(ico_path) if ico_path.exists() else None

a = Analysis(
    [str(ROOT / "run.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "test"],
    noarchive=False,
)

pyz = PYZ(a.pure)

if BUILD_MODE == "onefile":
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name=APP_NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        icon=icon_arg,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=APP_NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        icon=icon_arg,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name=APP_NAME,
    )
