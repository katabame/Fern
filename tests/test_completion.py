"""Shell completion scripts generated from the CLI parser."""

import shutil
import subprocess

import pytest

from fern.cli import build_parser
from fern.completion import DIRS, INSTALLED, SHELLS, script, spec
from fern.core import init_environment
from fern.manifest import InstalledMod


def test_spec_reads_commands_options_and_tags():
    top, commands = spec(build_parser())
    by_name = {c.name: c for c in commands}
    assert by_name["add"].aliases == ["install", "i"]
    assert next(o for o in top if "-C" in o.flags).values == [DIRS]
    assert by_name["remove"].positionals[0].values == [INSTALLED] and by_name["remove"].positionals[0].repeat
    assert by_name["switch"].positionals[0].values == [INSTALLED] and not by_name["switch"].positionals[1].values
    assert by_name["completion"].positionals[0].values == list(SHELLS)
    loader = next(o for o in by_name["init"].options if "--loader" in o.flags)
    assert loader.takes_value and "fabric" in loader.values


@pytest.mark.parametrize("shell", SHELLS)
def test_every_shell_gets_a_script(shell):
    text = script(shell, build_parser())
    assert "fern" in text and "self-update" in text and "fern.toml" in text


def test_fish_script_has_no_question_mark_globs():
    # fish doesn't treat "?" as a wildcard (qmark-noglob), not even in `string match`
    assert "?*'" not in script("fish", build_parser())


def test_zsh_script_has_no_comments():
    # interactive zsh only takes "#" as a comment with interactive_comments set
    import re

    assert not re.search(r"(^|\s)#", script("zsh", build_parser()), re.M)


@pytest.fixture
def env(tmp_path):
    m = init_environment(tmp_path / "pack", "t", "1.21.1", "fabric")
    for slug in ("sodium", "lithium"):
        m.mods.append(InstalledMod(slug, slug.title(), "modrinth", slug.upper(), "v", "1.0", f"{slug}.jar"))
    m.save()
    (tmp_path / "pack" / "sub" / "deeper").mkdir(parents=True)
    return tmp_path / "pack"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(("cwd", "words", "expected"), [
    ("/", ["fern", "up"], {"update", "up"}),
    ("/", ["fern", "-"], {"-C", "--dir", "-V", "--version", "-h", "--help"}),
    ("/", ["fern", "init", "--loader", "fa"], {"fabric"}),
    ("/", ["fern", "init", "--loader", "=", "qu"], {"quilt"}),  # bash splits --loader=qu at "="
    ("/", ["fern", "server", ""], {"status", "install", "update", "versions", "switch", "start", "remove"}),
    ("/", ["fern", "server", "install", ""], set()),
    ("/", ["fern", "completion", "p"], {"powershell"}),
    ("/", ["fern", "bogus", ""], set()),
    ("/", ["fern", "add", ""], set()),
    ("pack", ["fern", "rm", ""], {"sodium", "lithium"}),
    ("pack", ["fern", "remove", "sodium", "l"], {"lithium"}),
    ("pack", ["fern", "up", "-c", ""], {"sodium", "lithium"}),
    ("pack", ["fern", "switch", "so"], {"sodium"}),
    ("pack", ["fern", "switch", "sodium", ""], set()),  # the version isn't completed
    ("pack/sub/deeper", ["fern", "versions", ""], {"sodium", "lithium"}),  # fern.toml found upwards
    ("/", ["fern", "-C", "{pack}", "toggle", ""], {"sodium", "lithium"}),
    ("/", ["fern", "--dir", "{pack}", "pin", "l"], {"lithium"}),
    ("/", ["fern", "rm", ""], set()),  # no fern.toml here
])
def test_bash_completes(tmp_path, env, cwd, words, expected):
    words = [w.replace("{pack}", str(env)) for w in words]
    path = tmp_path / "fern.bash"
    path.write_text(script("bash", build_parser()), "utf-8")
    driver = (
        'source "$1"; shift\n'
        'COMP_WORDS=("$@"); COMP_CWORD=$(( ${#COMP_WORDS[@]} - 1 )); COMPREPLY=()\n'
        '_fern; printf "%s\\n" "${COMPREPLY[@]}"\n'
    )
    cwd = "/" if cwd == "/" else str(tmp_path / cwd)
    out = subprocess.run(["bash", "-c", driver, "bash", str(path), *words], cwd=cwd, capture_output=True, text=True, check=True)
    assert set(out.stdout.split()) == expected


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_bash_completes_every_command_and_alias(tmp_path):
    path = tmp_path / "fern.bash"
    path.write_text(script("bash", build_parser()), "utf-8")
    driver = 'source "$1"; COMP_WORDS=(fern ""); COMP_CWORD=1; _fern; printf "%s\\n" "${COMPREPLY[@]}"'
    out = subprocess.run(["bash", "-c", driver, "bash", str(path)], capture_output=True, text=True, check=True)
    _, commands = spec(build_parser())
    assert set(out.stdout.split()) == {n for c in commands for n in [c.name, *c.aliases]}


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_bash_completes_folders(tmp_path):
    (tmp_path / "modpacks").mkdir()
    (tmp_path / "notes.txt").write_text("x")
    path = tmp_path / "fern.bash"
    path.write_text(script("bash", build_parser()), "utf-8")
    driver = 'source "$1"; COMP_WORDS=(fern -C mo); COMP_CWORD=2; _fern; printf "%s\\n" "${COMPREPLY[@]}"'
    out = subprocess.run(["bash", "-c", driver, "bash", str(path)], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["modpacks"]


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("words", [["fern", "import", "pa"], ["fern", "export", "-o", "pa"], ["fern", "export", "-i", "pa"]])
def test_bash_completes_files(tmp_path, words):
    (tmp_path / "pack.mrpack").write_text("x")
    (tmp_path / "packs").mkdir()
    path = tmp_path / "fern.bash"
    path.write_text(script("bash", build_parser()), "utf-8")
    driver = (
        f'source "$1"; COMP_WORDS=({" ".join(words)}); COMP_CWORD={len(words) - 1}; _fern; '
        'printf "%s\\n" "${COMPREPLY[@]}"'
    )
    out = subprocess.run(["bash", "-c", driver, "bash", str(path)], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert sorted(out.stdout.split()) == ["pack.mrpack", "packs"]
