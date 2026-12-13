"""Changing settings by name, as `fern config` and the TUI's /config do."""

import pytest

from fern import settings
from fern.config import Config


def test_apply_each_setting():
    cfg = Config()
    settings.apply(cfg, "prerelease", "on")
    settings.apply(cfg, "auto-update", "TRUE")
    settings.apply(cfg, "language", "en")
    settings.apply(cfg, "curseforge-key", " abcd1234 ")
    assert (cfg.allow_prerelease, cfg.auto_update, cfg.language, cfg.curseforge_api_key) == (True, True, "en", "abcd1234")
    settings.apply(cfg, "prerelease", "off")
    settings.apply(cfg, "language", "auto")
    settings.apply(cfg, "curseforge-key", None)
    assert (cfg.allow_prerelease, cfg.language, cfg.curseforge_api_key) == (False, None, None)
    settings.apply(cfg, "server-memory", "4g")
    assert cfg.server_memory == "4G"
    settings.apply(cfg, "server-memory", "none")
    assert cfg.server_memory is None


@pytest.mark.parametrize(("key", "value"), [("prerelease", "maybe"), ("prerelease", None), ("language", "fr"), ("nope", "1"), ("server-memory", "lots")])
def test_bad_input_is_rejected_without_changes(key, value):
    cfg = Config(allow_prerelease=True)
    with pytest.raises(settings.SettingError):
        settings.apply(cfg, key, value)
    assert cfg.allow_prerelease and cfg.language is None


def test_lines_hide_most_of_the_key(monkeypatch):
    monkeypatch.delenv("FERN_LANG", raising=False)
    text = "\n".join(settings.lines(Config(curseforge_api_key="abcd1234secret", auto_update=True)))
    assert "abcd…" in text and "secret" not in text
    assert "auto-update    = on" in text
