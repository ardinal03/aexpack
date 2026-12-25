"""GNU gettext internationalization setup for AEXPack with language override support."""

from __future__ import annotations

import gettext
import json
import locale
import os
from pathlib import Path
from typing import Optional

DOMAIN = "aexpack"


def _find_locale_dir() -> str:
    repo_root = os.environ.get("AEXPACK_REPO_ROOT")
    if repo_root:
        candidate = Path(repo_root) / "po" / "locale"
        if candidate.is_dir():
            return str(candidate)
    # Also check relative to package source tree when run directly from repo
    local_candidate = Path(__file__).resolve().parents[2] / "po" / "locale"
    if local_candidate.is_dir():
        return str(local_candidate)
    return "/usr/share/locale"


def _read_configured_language() -> Optional[str]:
    env_lang = os.environ.get("AEXPACK_LANG", "").strip().lower()
    if env_lang in ("en", "id"):
        return env_lang

    xdg = os.environ.get("XDG_CONFIG_HOME")
    cfg = (Path(xdg) if xdg else (Path.home() / ".config")) / "aexpack" / "settings.json"
    if cfg.is_file():
        try:
            raw = json.loads(cfg.read_text(encoding="utf-8"))
            lang = str(raw.get("language", "auto")).strip().lower()
            if lang in ("en", "id"):
                return lang
        except (OSError, json.JSONDecodeError):
            pass
    return None


def init_i18n(language_override: Optional[str] = None) -> gettext.NullTranslations:
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass

    locale_dir = _find_locale_dir()
    gettext.bindtextdomain(DOMAIN, locale_dir)
    gettext.textdomain(DOMAIN)

    lang = language_override or _read_configured_language()
    if lang == "en":
        return gettext.NullTranslations()
    if lang:
        return gettext.translation(DOMAIN, localedir=locale_dir, languages=[lang], fallback=True)
    return gettext.translation(DOMAIN, localedir=locale_dir, fallback=True)


_translation = init_i18n()


def reload_i18n(language_override: Optional[str] = None) -> None:
    global _translation
    _translation = init_i18n(language_override=language_override)


def _(message: str) -> str:
    return _translation.gettext(message)


def ngettext(singular: str, plural: str, n: int) -> str:
    return _translation.ngettext(singular, plural, n)
