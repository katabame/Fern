"""Shell completion scripts for the CLI, generated from its argparse parser.

``fern completion <shell>`` prints a script for bash, zsh, fish or PowerShell. Each
script carries the commands, options and choices as data and walks the command line
itself, so pressing Tab never starts Fern. Installed mods are read straight from
fern.toml (the ``slug = "..."`` lines), found the way Fern finds it: from ``-C DIR``
or the current folder, then upwards.

Arguments are tagged for completion with ``complete=`` on their argparse action:
``DIRS`` for folders, ``FILES`` for files and folders, ``INSTALLED`` for installed mods.
"""

import argparse
from dataclasses import dataclass, field

SHELLS = ("bash", "zsh", "fish", "powershell")
DIRS = "@dir"
FILES = "@file"
INSTALLED = "@installed"


@dataclass
class Option:
    flags: list[str]
    takes_value: bool
    values: list[str]  # choices, or [DIRS]
    help: str


@dataclass
class Positional:
    values: list[str]  # choices, or [INSTALLED]
    repeat: bool  # nargs "+" / "*": also fills every later position


@dataclass
class Command:
    name: str
    aliases: list[str]
    help: str
    options: list[Option] = field(default_factory=list)
    positionals: list[Positional] = field(default_factory=list)


def _values(action: argparse.Action) -> list[str]:
    if tag := getattr(action, "complete", None):
        return [tag] if isinstance(tag, str) else list(tag)  # a tag, or words to offer without restricting
    return [str(c) for c in action.choices or ()]


def _options(parser: argparse.ArgumentParser) -> list[Option]:
    return [
        Option(list(a.option_strings), a.nargs != 0, _values(a), (a.help or "").replace("%%", "%"))
        for a in parser._actions
        if a.option_strings and a.help != argparse.SUPPRESS
    ]


def _positionals(parser: argparse.ArgumentParser) -> list[Positional]:
    return [
        Positional(_values(a), a.nargs in ("+", "*"))
        for a in parser._actions
        if not a.option_strings and not isinstance(a, argparse._SubParsersAction)
    ]


def spec(parser: argparse.ArgumentParser) -> tuple[list[Option], list[Command]]:
    """Top-level options and the subcommands, as completion data."""
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    helps = {c.dest: c.help or "" for c in sub._choices_actions}
    commands: dict[int, Command] = {}
    for name, p in sub.choices.items():
        if (cmd := commands.get(id(p))) is None:
            commands[id(p)] = Command(name, [], helps.get(name, ""), _options(p), _positionals(p))
        else:
            cmd.aliases.append(name)
    return _options(parser), list(commands.values())


def _value_options(options: list[Option]) -> list[Option]:
    return [o for o in options if o.takes_value]


# --------------------------------------------------------------------------- bash / zsh

def _sh(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def _sh_helpers(top: list[Option], commands: list[Command]) -> str:
    """Lookup functions shared by the bash and zsh scripts (plain POSIX-style shell).

    No shell comments in here: interactive zsh doesn't take ``#`` as a comment unless
    ``interactive_comments`` is set, which breaks a script loaded with ``eval``.

    - ``_fern_installed DIR``: slugs of the installed mods, from the fern.toml Fern would use
    - ``_fern_walk WORDS...``: sets cmd, dir, expect (an option waiting for its value) and
      npos from the words before the cursor; bash splits ``--opt=value`` at ``=``
    - ``_fern_candidates CUR``: candidate words for the cursor, or @dir / @installed
    """
    lines = ["_fern_command() {", '  case "$1" in']
    for c in commands:
        lines.append(f"    {'|'.join([c.name, *c.aliases])}) echo {c.name} ;;")
    lines += ["    *) return 1 ;;", "  esac", "}", ""]

    every = [("", top)] + [(c.name, c.options) for c in commands]
    lines += ["_fern_takes_value() {", '  case "$1 $2" in']
    pats = [f'"{cmd} {flag}"' for cmd, opts in every for o in _value_options(opts) for flag in o.flags]
    if pats:
        lines.append(f"    {'|'.join(pats)}) return 0 ;;")
    lines += ["  esac", "  return 1", "}", ""]

    lines += ["_fern_value() {", '  case "$1 $2" in']
    for cmd, opts in every:
        for o in _value_options(opts):
            if o.values:
                lines.append(f"    {'|'.join(f'\"{cmd} {flag}\"' for flag in o.flags)}) echo {_sh(' '.join(o.values))} ;;")
    lines += ["  esac", "}", ""]

    lines += ["_fern_options() {", '  case "$1" in']
    for cmd, opts in every:
        flags = " ".join(f for o in opts for f in o.flags)
        lines.append(f"    {_sh(cmd) if cmd else '\"\"'}) echo {_sh(flags)} ;;")
    lines += ["  esac", "}", ""]

    lines += ["_fern_positional() {", '  case "$1" in']
    for c in commands:
        if not c.positionals:
            continue
        lines.append(f"    {c.name})")
        lines.append('      case "$2" in')
        for i, p in enumerate(c.positionals):
            if p.values:
                lines.append(f"        {i}) echo {_sh(' '.join(p.values))} ;;")
        last = c.positionals[-1]
        if last.repeat and last.values:
            lines.append(f'        *) [ "$2" -ge {len(c.positionals) - 1} ] && echo {_sh(" ".join(last.values))} ;;')
        lines += ["      esac ;;"]
    lines += ["  esac", "}", ""]

    lines += [
        "_fern_installed() {",
        '  local d="${1:-.}"',
        '  case "$d" in "~"|"~/"*) d="$HOME${d#\\~}" ;; esac',
        '  d=$(cd -- "$d" 2>/dev/null && pwd) || return 0',
        "  while :; do",
        '    if [ -f "$d/fern.toml" ]; then',
        '      sed -n \'s/^slug = "\\(.*\\)"$/\\1/p\' "$d/fern.toml"',
        "      return 0",
        "    fi",
        '    [ "$d" = / ] && return 0',
        '    d=$(dirname -- "$d")',
        "  done",
        "}",
        "",
        "_fern_walk() {",
        '  cmd="" dir="" expect="" npos=0',
        "  local w",
        '  for w in "$@"; do',
        '    if [ -n "$expect" ]; then',
        '      [ "$w" = "=" ] && continue',
        '      [ -z "$cmd" ] && case "$expect" in -C|--dir) dir="$w" ;; esac',
        '      expect=""',
        "      continue",
        "    fi",
        '    case "$w" in',
        '      --*=*) [ -z "$cmd" ] && [ "${w%%=*}" = --dir ] && dir="${w#*=}"; continue ;;',
        '      -?*) _fern_takes_value "$cmd" "$w" && expect="$w"; continue ;;',
        "    esac",
        '    if [ -z "$cmd" ]; then',
        '      cmd=$(_fern_command "$w") || return 1',
        "      continue",
        "    fi",
        "    npos=$((npos + 1))",
        "  done",
        "}",
        "",
        "_fern_candidates() {",
        '  local cur="$1"',
        '  if [ -n "$expect" ]; then _fern_value "$cmd" "$expect"',
        '  else case "$cur" in',
        '    -*) _fern_options "$cmd" ;;',
        '    *) if [ -z "$cmd" ]; then _fern_commands; else _fern_positional "$cmd" "$npos"; fi ;;',
        "  esac; fi",
        "}",
        "",
        "_fern_commands() {",
        f"  echo {_sh(' '.join(n for c in commands for n in [c.name, *c.aliases]))}",
        "}",
    ]
    return "\n".join(lines) + "\n"


def bash(top: list[Option], commands: list[Command]) -> str:
    return (
        "# fern completion for bash. Add to ~/.bashrc:\n"
        '#   eval "$(fern completion bash)"\n\n'
        + _sh_helpers(top, commands)
        + """
_fern() {
  local cur="${COMP_WORDS[COMP_CWORD]}" cmd dir expect npos cands
  [ "$cur" = "=" ] && cur=""
  _fern_walk "${COMP_WORDS[@]:1:COMP_CWORD-1}" || return 0
  cands=$(_fern_candidates "$cur")
  case "$cands" in
    @dir) compopt -o filenames 2>/dev/null
          COMPREPLY=($(compgen -d -- "$cur")) ;;
    @file) compopt -o filenames 2>/dev/null
           COMPREPLY=($(compgen -f -- "$cur")) ;;
    @installed) COMPREPLY=($(compgen -W "$(_fern_installed "$dir")" -- "$cur")) ;;
    *) COMPREPLY=($(compgen -W "$cands" -- "$cur")) ;;
  esac
}
complete -F _fern fern
"""
    )


def _zsh_describe(name: str, pairs: list[tuple[str, str]]) -> str:
    items = " ".join(_sh(f"{k.replace(':', chr(92) + ':')}:{v}") for k, v in pairs)
    return f"{name}() {{\n  local -a items=({items})\n  _describe -t values 'fern' items\n}}\n"


def zsh(top: list[Option], commands: list[Command]) -> str:
    cmd_pairs = [(n, c.help) for c in commands for n in [c.name, *c.aliases]]
    opt_funcs = "".join(
        _zsh_describe(f"_fern_describe_options_{i}", [(f, o.help) for o in opts for f in o.flags])
        for i, opts in enumerate([top] + [c.options for c in commands])
    )
    opt_case = "\n".join(
        f"    {_sh(name) if name else '\"\"'}) _fern_describe_options_{i} ;;"
        for i, name in enumerate([""] + [c.name for c in commands])
    )
    return (
        _sh_helpers(top, commands)
        + "\n"
        + _zsh_describe("_fern_describe_commands", cmd_pairs)
        + opt_funcs
        + f"""
_fern() {{
  local cur="${{words[CURRENT]}}" cmd dir expect npos cands
  _fern_walk "${{(@)words[2,CURRENT-1]}}" || return 0
  if [ -z "$expect" ]; then
    case "$cur" in
      -*) case "$cmd" in
{opt_case}
          esac
          return ;;
      *) [ -z "$cmd" ] && {{ _fern_describe_commands; return; }} ;;
    esac
  fi
  cands=$(_fern_candidates "$cur")
  case "$cands" in
    @dir) _files -/ ;;
    @file) _files ;;
    @installed) compadd -- ${{(f)"$(_fern_installed "$dir")"}} ;;
    ?*) compadd -- ${{=cands}} ;;
  esac
}}
compdef _fern fern
"""
    )


# --------------------------------------------------------------------------- fish

def _fish(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def fish(top: list[Option], commands: list[Command]) -> str:
    every = [("", top)] + [(c.name, c.options) for c in commands]
    out = [
        "# fern completion for fish. Add to ~/.config/fish/config.fish:",
        "#   fern completion fish | source",
        "",
        "function __fern_command",
        "    switch $argv[1]",
    ]
    for c in commands:
        out.append(f"        case {' '.join([c.name, *c.aliases])}")
        out.append(f"            echo {c.name}")
    out += ["        case '*'", "            return 1", "    end", "end", "", "function __fern_takes_value", '    switch "$argv[1] $argv[2]"']
    pats = [_fish(f"{cmd} {flag}") for cmd, opts in every for o in _value_options(opts) for flag in o.flags]
    if pats:
        out += [f"        case {' '.join(pats)}", "            return 0"]
    out += ["    end", "    return 1", "end", "", "function __fern_value", '    switch "$argv[1] $argv[2]"']
    for cmd, opts in every:
        for o in _value_options(opts):
            if o.values:
                out.append(f"        case {' '.join(_fish(f'{cmd} {flag}') for flag in o.flags)}")
                out.append(f"            printf '%s\\n' {' '.join(_fish(v) for v in o.values)}")
    out += ["    end", "end", "", "function __fern_options", "    switch $argv[1]"]
    for cmd, opts in every:
        out.append(f"        case {_fish(cmd)}")
        for o in opts:
            for flag in o.flags:
                out.append(f"            printf '%s\\t%s\\n' {_fish(flag)} {_fish(o.help)}")
    out += ["    end", "end", "", "function __fern_positional", "    switch $argv[1]"]
    for c in commands:
        if not any(p.values for p in c.positionals):
            continue
        out.append(f"        case {c.name}")
        for i, p in enumerate(c.positionals):
            if p.values:
                cond = f"test $argv[2] -ge {i}" if p is c.positionals[-1] and p.repeat else f"test $argv[2] -eq {i}"
                out += [f"            if {cond}", f"                printf '%s\\n' {' '.join(_fish(v) for v in p.values)}", "            end"]
    out += ["    end", "end", "", "function __fern_commands"]
    for c in commands:
        for n in [c.name, *c.aliases]:
            out.append(f"    printf '%s\\t%s\\n' {n} {_fish(c.help)}")
    out += ["end", ""]
    out += [
        "# slugs of the installed mods, from the fern.toml Fern would use",
        "function __fern_installed",
        "    set -l d $argv[1]",
        "    test -n \"$d\"; or set d .",
        "    set d (path resolve -- $d)",
        "    while true",
        "        if test -f $d/fern.toml",
        "            string match -rg '^slug = \"(.*)\"$' < $d/fern.toml",
        "            return",
        "        end",
        "        test $d = /; and return",
        "        set d (path dirname -- $d)",
        "    end",
        "end",
        "",
        "function __fern_complete",
        "    set -l tokens (commandline -opc)[2..]",
        "    set -l cur (commandline -ct)",
        "    set -l cmd ''",
        "    set -l dir ''",
        "    set -l expect ''",
        "    set -l npos 0",
        "    for w in $tokens",
        "        if test -n \"$expect\"",
        "            if test -z \"$cmd\"; and contains -- $expect -C --dir",
        "                set dir $w",
        "            end",
        "            set expect ''",
        "            continue",
        "        end",
        "        if string match -q -- '--*=*' $w",
        "            if test -z \"$cmd\"; and string match -q -- '--dir=*' $w",
        "                set dir (string replace -- '--dir=' '' $w)",
        "            end",
        "            continue",
        "        end",
        "        if string match -qr -- '^-.' $w  # not a glob: fish doesn't treat ? as a wildcard",
        "            __fern_takes_value \"$cmd\" $w; and set expect $w",
        "            continue",
        "        end",
        "        if test -z \"$cmd\"",
        "            set cmd (__fern_command $w); or return",
        "            continue",
        "        end",
        "        set npos (math $npos + 1)",
        "    end",
        "    if test -n \"$expect\"",
        "        set -l values (__fern_value \"$cmd\" $expect)",
        "        if test \"$values\" = @dir",
        "            __fish_complete_directories $cur",
        "        else if test \"$values\" = @file",
        "            __fish_complete_path $cur",
        "        else",
        "            printf '%s\\n' $values",
        "        end",
        "    else if string match -q -- '-*' $cur",
        "        __fern_options \"$cmd\"",
        "    else if test -z \"$cmd\"",
        "        __fern_commands",
        "    else",
        "        set -l values (__fern_positional $cmd $npos)",
        "        if test \"$values\" = @installed",
        "            __fern_installed $dir",
        "        else if test \"$values\" = @file",
        "            __fish_complete_path $cur",
        "        else",
        "            printf '%s\\n' $values",
        "        end",
        "    end",
        "end",
        "",
        "complete -c fern -e",
        "complete -c fern -f -a '(__fern_complete)'",
    ]
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- PowerShell

def _ps(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _ps_list(values: list[str]) -> str:
    return "@(" + ", ".join(_ps(v) for v in values) + ")"


def _ps_options(opts: list[Option]) -> str:
    rows = [
        f"@{{ Flags = {_ps_list(o.flags)}; Value = ${'true' if o.takes_value else 'false'}; "
        f"Values = {_ps_list(o.values)}; Help = {_ps(o.help or o.flags[-1])} }}"
        for o in opts
    ]
    return "@(" + ", ".join(rows) + ")"


def powershell(top: list[Option], commands: list[Command]) -> str:
    cmd_rows = []
    for c in commands:
        pos = ", ".join(f"@{{ Values = {_ps_list(p.values)}; Repeat = ${'true' if p.repeat else 'false'} }}" for p in c.positionals)
        cmd_rows.append(
            f"  {_ps(c.name)} = @{{ Names = {_ps_list([c.name, *c.aliases])}; Help = {_ps(c.help)}; "
            f"Options = {_ps_options(c.options)}; Positionals = @({pos}) }}"
        )
    return (
        "# fern completion for PowerShell. Add to $PROFILE:\n"
        "#   fern completion powershell | Out-String | Invoke-Expression\n\n"
        f"$script:FernTop = {_ps_options(top)}\n"
        "$script:FernCommands = [ordered]@{\n" + "\n".join(cmd_rows) + "\n}\n"
        + r"""
function Get-FernInstalled([string]$Dir) {
    if (-not $Dir) { $Dir = '.' }
    try { $d = (Resolve-Path -LiteralPath $Dir -ErrorAction Stop).ProviderPath } catch { return }
    while ($d) {
        $toml = Join-Path $d 'fern.toml'
        if (Test-Path -LiteralPath $toml -PathType Leaf) {
            foreach ($line in Get-Content -LiteralPath $toml -Encoding UTF8) {
                if ($line -match '^slug = "(.*)"$') { $Matches[1] }
            }
            return
        }
        $d = Split-Path -Parent $d
    }
}

function Find-FernCommand([string]$Word) {
    foreach ($c in $script:FernCommands.Values) { if ($c.Names -contains $Word) { return $c } }
    return $null
}

Register-ArgumentCompleter -Native -CommandName 'fern', 'fern.exe' -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    $words = @($commandAst.CommandElements | Where-Object { $_.Extent.EndOffset -le $cursorPosition } | ForEach-Object { $_.Extent.Text })
    if ($wordToComplete -and $words.Count -gt 0 -and $words[-1] -eq $wordToComplete) { $words = $words[0..($words.Count - 2)] }
    $words = @($words | Select-Object -Skip 1)
    $cmd = $null; $dir = ''; $expect = $null; $npos = 0
    foreach ($w in $words) {
        if ($expect) {
            if (-not $cmd -and ($expect.Flags -contains '--dir')) { $dir = $w }
            $expect = $null; continue
        }
        $opts = if ($cmd) { $cmd.Options } else { $script:FernTop }
        if ($w -like '--*=*') {
            if (-not $cmd -and $w -like '--dir=*') { $dir = $w.Substring(6) }
            continue
        }
        if ($w -like '-?*') {
            $o = $opts | Where-Object { $_.Flags -contains $w } | Select-Object -First 1
            if ($o -and $o.Value) { $expect = $o }
            continue
        }
        if (-not $cmd) { $cmd = Find-FernCommand $w; if (-not $cmd) { return }; continue }
        $npos++
    }
    $out = @()
    if ($expect) {
        if ($expect.Values -contains '@dir') {
            Get-ChildItem -Directory -Path "$wordToComplete*" -ErrorAction SilentlyContinue | ForEach-Object {
                [System.Management.Automation.CompletionResult]::new($_.Name, $_.Name, 'ProviderContainer', $_.Name)
            }
            return
        }
        if ($expect.Values -contains '@file') { return }  # PowerShell's own path completion
        $out = $expect.Values | ForEach-Object { @{ Text = $_; Help = $_ } }
    } elseif ($wordToComplete -like '-*') {
        $opts = if ($cmd) { $cmd.Options } else { $script:FernTop }
        $out = foreach ($o in $opts) { foreach ($f in $o.Flags) { @{ Text = $f; Help = $o.Help } } }
    } elseif (-not $cmd) {
        $out = foreach ($c in $script:FernCommands.Values) { foreach ($n in $c.Names) { @{ Text = $n; Help = $c.Help } } }
    } else {
        $p = $null
        if ($npos -lt $cmd.Positionals.Count) { $p = $cmd.Positionals[$npos] }
        elseif ($cmd.Positionals.Count -and $cmd.Positionals[-1].Repeat) { $p = $cmd.Positionals[-1] }
        if ($p) {
            if ($p.Values -contains '@file') { return }  # PowerShell's own path completion
            $values = if ($p.Values -contains '@installed') { @(Get-FernInstalled $dir) } else { $p.Values }
            $out = $values | ForEach-Object { @{ Text = $_; Help = $_ } }
        }
    }
    $out | Where-Object { $_.Text -like "$wordToComplete*" } | ForEach-Object {
        $type = if ($_.Text -like '-*') { 'ParameterName' } else { 'ParameterValue' }
        [System.Management.Automation.CompletionResult]::new($_.Text, $_.Text, $type, $(if ($_.Help) { $_.Help } else { $_.Text }))
    }
}
"""
    )


def script(shell: str, parser: argparse.ArgumentParser) -> str:
    top, commands = spec(parser)
    return {"bash": bash, "zsh": zsh, "fish": fish, "powershell": powershell}[shell](top, commands)
