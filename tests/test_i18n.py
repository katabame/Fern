"""Every message has an English translation with the same placeholders."""

import ast
import string
from pathlib import Path

import pytest

from fern import i18n
from fern.locale.en import EN

SRC = Path(__file__).parent.parent / "src" / "fern"


def message_keys() -> dict[str, str]:
    """tr("…") literals in the source, with where they are."""
    keys = {}
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tr"
                    and node.args and isinstance(node.args[0], ast.Constant)):
                keys.setdefault(node.args[0].value, f"{path.relative_to(SRC)}:{node.lineno}")
    return keys


def fields(s: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(s) if name}


def test_every_message_is_translated():
    missing = {k: where for k, where in message_keys().items() if k not in EN}
    assert not missing, "add these to src/fern/locale/en.py:\n" + "\n".join(f"{w}: {k!r}" for k, w in missing.items())


def test_translations_keep_placeholders():
    wrong = [k for k, v in EN.items() if fields(k) != fields(v)]
    assert not wrong


def test_no_unused_translations():
    unused = set(EN) - set(message_keys())
    assert not unused, f"remove from src/fern/locale/en.py: {sorted(unused)}"


def test_tr_in_both_languages(monkeypatch):
    msg = "[green]✓[/] {server_line} は最新です"
    assert i18n.tr(msg, server_line="paper") == "[green]✓[/] paper は最新です"
    monkeypatch.setattr(i18n, "LANG", "en")
    assert i18n.tr(msg, server_line="paper") == "[green]✓[/] paper is up to date"
    assert i18n.tr("no such key {x}", x=1) == "no such key 1"  # falls back to the source text


@pytest.mark.parametrize(
    ("env", "config", "expected"),
    [
        ({"FERN_LANG": "en", "LANG": "ja_JP.UTF-8"}, "ja", "en"),  # the environment variable wins
        ({"LANG": "en_US.UTF-8"}, "ja", "ja"),  # then the config
        ({"LANG": "ja_JP.UTF-8"}, None, "ja"),  # then the OS locale
        ({"LC_ALL": "C", "LANG": "ja_JP.UTF-8"}, None, "en"),
        ({}, None, "en"),
    ],
)
def test_language_detection(monkeypatch, tmp_path, env, config, expected):
    for var in ("FERN_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    if config:
        (tmp_path / "fern").mkdir()
        (tmp_path / "fern" / "config.toml").write_text(f'language = "{config}"\n')
    monkeypatch.setattr(i18n.os, "name", "posix")
    assert i18n.detect() == expected
