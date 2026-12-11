"""Message translation. The Japanese text in the source is the message key.

``tr("{name} は最新です", name=m.name)`` returns the Japanese text, or its English
translation from ``fern.locale.en`` when the language is English. The language is fixed
when this module is imported (module-level labels are built at import time):

  1. FERN_LANG environment variable ("ja" / "en")
  2. ``language`` in ~/.config/fern/config.toml
  3. the OS locale (LC_ALL / LC_MESSAGES / LANG): Japanese if it starts with "ja", else English
"""

from __future__ import annotations

import os
import tomllib

from fern.config import config_path

LANGUAGES = ("ja", "en")
LANGUAGE_NAMES = {"ja": "日本語", "en": "English"}


def _normalize(value: str | None) -> str | None:
    value = (value or "").strip().lower()
    if not value or value == "auto":
        return None
    return "ja" if value.startswith("ja") else "en"


def system_language() -> str:
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if value := os.environ.get(var):
            return "ja" if value.lower().startswith("ja") else "en"
    if os.name == "nt":
        try:
            import ctypes
            import locale

            name = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")  # type: ignore[attr-defined]
            return "ja" if name.startswith("ja") else "en"
        except Exception:  # noqa: BLE001
            pass
    return "en"


def configured_language() -> str | None:
    """The ``language`` setting from config.toml (None = follow the OS)."""
    try:
        return _normalize(tomllib.loads(config_path().read_text("utf-8")).get("language"))
    except (OSError, ValueError):
        return None


def detect() -> str:
    return _normalize(os.environ.get("FERN_LANG")) or configured_language() or system_language()


LANG = detect()
_catalog: dict[str, str] | None = None


def set_language(lang: str) -> None:
    """Switch the language for messages produced from now on (labels built at import stay)."""
    global LANG
    LANG = lang if lang in LANGUAGES else "en"


def tr(_text: str, /, **kw: object) -> str:
    global _catalog
    text = _text
    if LANG == "en":
        if _catalog is None:
            from fern.locale.en import EN

            _catalog = EN
        text = _catalog.get(_text, _text)
    return text.format(**kw) if kw else text
