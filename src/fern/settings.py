"""Reading and changing the user settings by name: shared by `fern config` and the TUI's /config."""

import os
import re

from fern import i18n
from fern.config import Config, config_path
from fern.i18n import tr

KEYS = ("curseforge-key", "prerelease", "auto-update", "language", "server-memory")
ON, OFF = ("on", "true", "yes", "1"), ("off", "false", "no", "0")


class SettingError(ValueError):
    pass


def _bool(key: str, value: str | None) -> bool:
    v = (value or "").strip().lower()
    if v in ON:
        return True
    if v in OFF:
        return False
    raise SettingError(tr('{key} は on / off のいずれかです', key=key))


def apply(cfg: Config, key: str, value: str | None) -> None:
    """Change one setting on ``cfg`` (not saved). Raises SettingError for bad input."""
    if key == "curseforge-key":
        cfg.curseforge_api_key = (value or "").strip() or None
    elif key == "prerelease":
        cfg.allow_prerelease = _bool(key, value)
    elif key == "auto-update":
        cfg.auto_update = _bool(key, value)
    elif key == "language":
        v = (value or "auto").strip().lower()
        if v not in (*i18n.LANGUAGES, "auto"):
            raise SettingError(tr('language は ja / en / auto のいずれかです'))
        cfg.language = None if v == "auto" else v
    elif key == "server-memory":
        v = (value or "").strip().upper()
        if v in ("NONE", "DEFAULT"):
            v = ""
        if v and not re.fullmatch(r"\d+[KMG]", v):
            raise SettingError(tr('server-memory は 4G や 2048M のように指定します (none で Java の既定)'))
        cfg.server_memory = v or None
    else:
        raise SettingError(tr('不明な設定: {key}  ({keys})', key=key, keys=" / ".join(KEYS)))


def lines(cfg: Config) -> list[str]:
    """The settings as Rich markup lines, ending with the config file's path."""
    key = cfg.curseforge_api_key
    lang = cfg.language or tr('auto (OS に合わせる: {lang})', lang=i18n.system_language())
    out = [
        tr('curseforge-key = {x}', x=tr('設定済み ({head}…)', head=key[:4]) if key else tr('[dim]未設定[/]')),
        f"prerelease     = {'on' if cfg.allow_prerelease else 'off'}",
        tr('auto-update    = {auto_update}  [dim](単体バイナリのみ: TUI 起動時に Fern を自動更新)[/]',
           auto_update="on" if cfg.auto_update else "off"),
        f"language       = {lang}",
        tr('server-memory  = {memory}  [dim](fern server start のメモリ)[/]', memory=cfg.server_memory or tr('Java の既定')),
    ]
    if os.environ.get("FERN_LANG"):
        out.append(tr('[dim]環境変数 FERN_LANG={value} が優先されます[/]', value=os.environ["FERN_LANG"]))
    out.append(f"[dim]{config_path()}[/]")
    return out
