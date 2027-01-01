#!/usr/bin/env bash
# Build a portable Linux x86_64 AppImage for YTM Playlist Studio.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${1:-0.1.0}"
APP_DIR="${ROOT_DIR}/build/AppDir"
OUT_APPIMAGE="${ROOT_DIR}/dist/YTM-Playlist-Studio-${VERSION}-linux-x86_64.AppImage"

cd "${ROOT_DIR}"

echo "==> Generating app icons"
QT_QPA_PLATFORM=offscreen python3 packaging/make_icons.py

echo "==> Building PyInstaller onedir bundle"
YTM_BUILD_MODE=onedir YTM_EXE_NAME=ytm-playlist-studio \
  pyinstaller --noconfirm --clean packaging/ytm_playlist_studio.spec

echo "==> Assembling AppDir"
rm -rf "${APP_DIR}"
mkdir -p "${APP_DIR}/usr/bin" \
         "${APP_DIR}/usr/share/applications" \
         "${APP_DIR}/usr/share/icons/hicolor/256x256/apps"

cp -a "${ROOT_DIR}/dist/ytm-playlist-studio/." "${APP_DIR}/usr/bin/"

# Strip host-ABI system libraries from _internal/ (standard AppImage excludelist).
# Keeping build-host libstdc++/GLib/EGL/Mesa inside the AppImage breaks newer distro GPU
# drivers (e.g. Mesa radeonsi/libLLVM needing newer GLIBCXX) and host GIO/dconf modules.
INTERNAL_DIR="${APP_DIR}/usr/bin/_internal"
if [[ -d "${INTERNAL_DIR}" ]]; then
  echo "==> Pruning AppImage-excluded host system libraries from _internal/"
  EXCLUDE_PATTERNS=(
    "libstdc++.so*"
    "libgcc_s.so*"
    "libglib-2.0.so*"
    "libgobject-2.0.so*"
    "libgio-2.0.so*"
    "libgmodule-2.0.so*"
    "libgthread-2.0.so*"
    "libEGL*.so*"
    "libGL.so*"
    "libGLX*.so*"
    "libGLdispatch*.so*"
    "libOpenGL*.so*"
    "libGLESv2*.so*"
    "libvulkan*.so*"
    "libdrm*.so*"
    "libgbm*.so*"
    "libwayland-*.so*"
    "libX11*.so*"
    "libxcb.so*"
    "libxkbcommon*.so*"
    "libfontconfig*.so*"
    "libfreetype*.so*"
    "libasound*.so*"
    "libdbus-1*.so*"
  )
  for pat in "${EXCLUDE_PATTERNS[@]}"; do
    find "${INTERNAL_DIR}" -maxdepth 1 \( -type f -o -type l \) -name "${pat}" -print -delete
  done
fi

cp "${ROOT_DIR}/packaging/ytm-playlist-studio.png" "${APP_DIR}/ytm-playlist-studio.png"
cp "${ROOT_DIR}/packaging/ytm-playlist-studio.png" \
   "${APP_DIR}/usr/share/icons/hicolor/256x256/apps/ytm-playlist-studio.png"
cp "${ROOT_DIR}/packaging/ytm-playlist-studio.svg" "${APP_DIR}/ytm-playlist-studio.svg"

cat > "${APP_DIR}/ytm-playlist-studio.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=YTM Playlist Studio
Comment=Desktop playlist manager for YouTube Music
Exec=ytm-playlist-studio
Icon=ytm-playlist-studio
Categories=AudioVideo;Audio;Music;Utility;
Terminal=false
StartupWMClass=YTM Playlist Studio
EOF
cp "${APP_DIR}/ytm-playlist-studio.desktop" \
   "${APP_DIR}/usr/share/applications/ytm-playlist-studio.desktop"

cat > "${APP_DIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(dirname "$(readlink -f "${0}")")"
# Prevent host Qt libraries in LD_LIBRARY_PATH from colliding with bundled PySide6
unset LD_LIBRARY_PATH
export QT_PLUGIN_PATH="${HERE}/usr/bin/_internal/PySide6/Qt/plugins"
# Ubuntu 24.04+ restricts unprivileged userns for AppImage-mounted Chromium sandboxes
export QTWEBENGINE_DISABLE_SANDBOX="${QTWEBENGINE_DISABLE_SANDBOX:-1}"
exec "${HERE}/usr/bin/ytm-playlist-studio" "$@"
EOF
chmod +x "${APP_DIR}/AppRun"

APPIMAGETOOL="${ROOT_DIR}/build/appimagetool-x86_64.AppImage"
if [[ ! -f "${APPIMAGETOOL}" ]]; then
  echo "==> Downloading appimagetool"
  curl -fsSL -o "${APPIMAGETOOL}" \
    "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
  chmod +x "${APPIMAGETOOL}"
fi

echo "==> Packaging ${OUT_APPIMAGE}"
mkdir -p "${ROOT_DIR}/dist"
ARCH=x86_64 "${APPIMAGETOOL}" --appimage-extract-and-run "${APP_DIR}" "${OUT_APPIMAGE}"
chmod +x "${OUT_APPIMAGE}"
echo "==> Done: ${OUT_APPIMAGE}"
