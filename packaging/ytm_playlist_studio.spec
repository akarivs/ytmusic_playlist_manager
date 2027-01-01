# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for YTM Playlist Studio (Linux AppImage & Windows portable onedir bundle)."""

from __future__ import annotations

import os
import sys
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

if sys.platform == "win32":
    # Force QtNetwork on Windows to use the native SChannel TLS plugin (qschannelbackend.dll)
    # instead of qopensslbackend.dll, which dynamically probes libssl-3-x64.dll / libcrypto-3-x64.dll
    # and can clash with different OpenSSL 3.x versions installed in C:\Windows\System32.
    # Python's own _ssl extension uses libssl-3.dll / libcrypto-3.dll and remains unaffected.
    _win_excluded_dlls = {
        "qopensslbackend.dll",
        "libssl-3-x64.dll",
        "libcrypto-3-x64.dll",
    }
    a.binaries = [
        entry
        for entry in a.binaries
        if Path(entry[0]).name.lower() not in _win_excluded_dlls
    ]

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
