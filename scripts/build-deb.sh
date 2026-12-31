#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEFAULT_VERSION="$(sed -n 's/^APP_VERSION = "\([^"]*\)"/\1/p' "${REPO_ROOT}/src/aexpack/__init__.py" | head -n1)"
VERSION="${AEXPACK_VERSION:-${DEFAULT_VERSION:-1.0.0}}"
VERSION="${VERSION#v}"
if [[ ! "${VERSION}" =~ ^[0-9A-Za-z.+~-]+$ ]]; then
  echo "Invalid VERSION: ${VERSION}" >&2
  exit 1
fi
DEB_VERSION="${VERSION/-/~}"
PKG_NAME="aexpack"
ARCH="all"
STAGE_DIR="$(mktemp -d)"
chmod 0755 "${STAGE_DIR}"
trap 'rm -rf "${STAGE_DIR}"' EXIT

OUT_DIR="${REPO_ROOT}/dist"
mkdir -p "${OUT_DIR}"

# Directory structure
install -d -m 0755 "${STAGE_DIR}/DEBIAN"
install -d -m 0755 "${STAGE_DIR}/usr" "${STAGE_DIR}/usr/bin" "${STAGE_DIR}/usr/lib" "${STAGE_DIR}/usr/lib/python3" "${STAGE_DIR}/usr/lib/python3/dist-packages"
install -d -m 0755 "${STAGE_DIR}/usr/libexec"
install -d -m 0755 "${STAGE_DIR}/usr/share" "${STAGE_DIR}/usr/share/applications" "${STAGE_DIR}/usr/share/metainfo" "${STAGE_DIR}/usr/share/polkit-1" "${STAGE_DIR}/usr/share/polkit-1/actions"
install -d -m 0755 "${STAGE_DIR}/usr/share/icons" "${STAGE_DIR}/usr/share/icons/hicolor" "${STAGE_DIR}/usr/share/icons/hicolor/scalable" "${STAGE_DIR}/usr/share/icons/hicolor/scalable/apps"
install -d -m 0755 "${STAGE_DIR}/usr/share/locale"

# Compile gettext .po translations into .mo
/usr/bin/python3 "${REPO_ROOT}/scripts/compile-po.py" "${STAGE_DIR}/usr/share/locale"

# Python package
cp -r "${REPO_ROOT}/src/aexpack" "${STAGE_DIR}/usr/lib/python3/dist-packages/"
find "${STAGE_DIR}/usr/lib/python3/dist-packages/aexpack" -name "__pycache__" -type d -exec rm -rf {} +

# Stamp APP_VERSION when overridden via AEXPACK_VERSION
if [[ "${VERSION}" != "${DEFAULT_VERSION}" ]]; then
  sed -i "s/^APP_VERSION = \".*\"/APP_VERSION = \"${VERSION}\"/" "${STAGE_DIR}/usr/lib/python3/dist-packages/aexpack/__init__.py"
fi

# Launcher binary
cat > "${STAGE_DIR}/usr/bin/aexpack" <<'EOF'
#!/usr/bin/python3
import sys
from aexpack.main import main

if __name__ == "__main__":
    raise SystemExit(main())
EOF
chmod 0755 "${STAGE_DIR}/usr/bin/aexpack"

# Privileged helper & desktop integration
install -m 0755 "${REPO_ROOT}/src/aexpack/helper/aexpack_helper.py" "${STAGE_DIR}/usr/libexec/aexpack-helper"
install -m 0644 "${REPO_ROOT}/data/io.github.ardinal03.AEXPack.desktop.in" "${STAGE_DIR}/usr/share/applications/io.github.ardinal03.AEXPack.desktop"
install -m 0644 "${REPO_ROOT}/data/io.github.ardinal03.AEXPack.metainfo.xml" "${STAGE_DIR}/usr/share/metainfo/io.github.ardinal03.AEXPack.metainfo.xml"
install -m 0644 "${REPO_ROOT}/data/io.github.ardinal03.AEXPack.policy.in" "${STAGE_DIR}/usr/share/polkit-1/actions/io.github.ardinal03.AEXPack.policy"
install -m 0644 "${REPO_ROOT}/data/icons/io.github.ardinal03.AEXPack.svg" "${STAGE_DIR}/usr/share/icons/hicolor/scalable/apps/io.github.ardinal03.AEXPack.svg"

# Normalize strict permissions across staged tree
find "${STAGE_DIR}/usr" -type d -exec chmod 0755 {} +
find "${STAGE_DIR}/usr" -type f -exec chmod 0644 {} +
chmod 0755 "${STAGE_DIR}/usr/bin/aexpack" "${STAGE_DIR}/usr/libexec/aexpack-helper"

# DEBIAN/control
INSTALLED_KB="$(du -sk "${STAGE_DIR}/usr" | awk '{print $1}')"
cat > "${STAGE_DIR}/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${DEB_VERSION}
Section: admin
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${INSTALLED_KB}
Maintainer: ardinal03 <ardinal.arif.s@gmail.com>
Homepage: https://github.com/ardinal03/aexpack
Depends: python3 (>= 3.11), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, python3-apt, policykit-1 | pkexec
Description: AEXPack - Local-First Package and Maintenance Deck for Ubuntu GNOME
 A native GTK4/Libadwaita installed package and maintenance deck for Ubuntu
 GNOME Wayland (part of the AEX Ecosystem). Inspects Snap, APT, and optional
 Flatpak packages, visualizes disk usage, detects obsolete revisions, caches,
 snapshots, orphaned data, unused dependencies, residual configs, and old
 kernels, and cleans them safely with read-only APT simulation and dry-run
 previews.
EOF

OUT_DEB="${OUT_DIR}/${PKG_NAME}_${DEB_VERSION}_${ARCH}.deb"
dpkg-deb --root-owner-group --build "${STAGE_DIR}" "${OUT_DEB}"
echo "Built: ${OUT_DEB}"
