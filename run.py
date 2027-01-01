#!/usr/bin/env python3
"""Convenience launcher for YTM Playlist Studio with external Qt LD_LIBRARY_PATH isolation."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _isolate_external_qt_libs() -> None:
    """Prevent system/C++ Qt installations in LD_LIBRARY_PATH from colliding with PySide6."""
    if getattr(sys, "frozen", False) or sys.platform != "linux":
        return
    if os.environ.get("_YTM_STUDIO_LD_ISOLATED") == "1":
        return
    ld_path = os.environ.get("LD_LIBRARY_PATH", "")
    if not ld_path:
        return
    parts = [p for p in ld_path.split(":") if p]
    filtered = [p for p in parts if "qt" not in p.lower()]
    if len(filtered) != len(parts):
        env = os.environ.copy()
        env["_YTM_STUDIO_LD_ISOLATED"] = "1"
        if filtered:
            env["LD_LIBRARY_PATH"] = ":".join(filtered)
        else:
            env.pop("LD_LIBRARY_PATH", None)
        os.execve(sys.executable, [sys.executable, *sys.argv], env)


_isolate_external_qt_libs()

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ytm_manager.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
