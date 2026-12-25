#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="${REPO_ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"
export AEXPACK_DEV_MODE="1"
export AEXPACK_REPO_ROOT="${REPO_ROOT}"

# Ensure gettext .mo translations are compiled for dev mode
if [[ ! -f "${REPO_ROOT}/po/locale/id/LC_MESSAGES/aexpack.mo" || "${REPO_ROOT}/po/id.po" -nt "${REPO_ROOT}/po/locale/id/LC_MESSAGES/aexpack.mo" ]]; then
    /usr/bin/python3 "${REPO_ROOT}/scripts/compile-po.py" "${REPO_ROOT}/po/locale" >/dev/null
fi

exec /usr/bin/python3 -m aexpack "$@"
