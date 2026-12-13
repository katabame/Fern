"""Output shared by the CLI and the TUI: lines of Rich markup and Rich renderables."""

from rich.console import RenderableType
from rich.markup import escape
from rich.text import Text

from fern.history import Snapshot, UndoResult
from fern.i18n import tr
from fern.manifest import InstalledMod
from fern.models import ModFile

import time

lazy from rich.markdown import Markdown


def why_lines(mod: InstalledMod, chains: list[list[InstalledMod]], needs: list[InstalledMod]) -> list[str]:
    """``fern why``: who needs the mod, up to the mods added by hand."""
    state = tr('依存として追加') if mod.dependency else tr('直接追加')
    lines = [f"[bold]{escape(mod.name)}[/] {escape(mod.version)}  [dim]({state})[/]"]
    for chain in chains:
        names = " ← ".join(escape(m.name) for m in chain)
        top = chain[-1]
        mark = "" if top.dependency else tr('  [dim](直接追加)[/]')
        lines.append(f"  ← {names}{mark}")
    if not chains:
        if mod.dependency:
            lines.append(tr('  [yellow]どの Mod からも必要とされていません[/] [dim](`fern remove {slug}` で削除できます)[/]', slug=mod.slug))
        else:
            lines.append(tr('  [dim]ほかの Mod からは必要とされていません[/]'))
    if needs:
        lines.append(tr('  [dim]この Mod が必要とするもの: {items}[/]', items=escape(", ".join(m.name for m in needs))))
    return lines


def changelog_renderables(mod: InstalledMod, files: list[ModFile], max_lines: int = 20) -> list[RenderableType]:
    """``fern changelog``: the installed version, then each newer one with what changed."""
    if not files:
        return [Text.from_markup(tr('[green]✓[/] {name} {version} は最新です', name=escape(mod.name), version=escape(mod.version)))]
    out: list[RenderableType] = [
        Text.from_markup(f"[bold]{escape(mod.name)}[/]  [dim]{escape(mod.version)}[/] → [bold yellow]{escape(files[0].version)}[/]")
    ]
    for f in files:
        kind = "" if f.release_type == "release" else f"  [magenta]{f.release_type}[/]"
        out.append(Text.from_markup(f"\n[bold cyan]{escape(f.version)}[/]  [dim]{f.published[:10]}[/]{kind}"))
        lines = (f.changelog or "").strip().splitlines()
        if not lines:
            out.append(Text(tr('(変更内容は書かれていません)'), "dim"))
            continue
        out.append(Markdown("\n".join(lines[:max_lines])))
        if len(lines) > max_lines:
            out.append(Text(tr('… ほか {n} 行', n=len(lines) - max_lines), "dim"))
    return out


def datapack_hint(datapacks_dir: str | None, plan_kinds: list[str | None]) -> str | None:
    """Data packs outside a server world: say where they went and what to do with them."""
    if "datapack" not in plan_kinds or (datapacks_dir and datapacks_dir != "datapacks"):
        return None
    return tr('[dim]データパックは datapacks/ に置きます。ワールドの datapacks フォルダにコピーするか、fern.toml の datapacks_dir を変更してください[/]')


def _when(snap: Snapshot) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(snap.time))


def change_lines(changes: list[str]) -> list[str]:
    return [f"  {c}" for c in changes] or [tr('  [dim](fern.toml の書式だけの変更)[/]')]


def history_lines(entries: list[tuple[Snapshot, list[str]]]) -> list[str]:
    """``fern undo --list``: the changes that can be undone, newest first."""
    if not entries:
        return [tr('[dim]元に戻せる変更はありません[/]')]
    lines: list[str] = []
    for i, (snap, changes) in enumerate(entries, 1):
        lines.append(f"[bold]{i}[/]  [dim]{_when(snap)}[/]" + (tr('  [cyan]← fern undo で戻すもの[/]') if i == 1 else ""))
        lines += change_lines(changes)
    return lines


def undo_preview(snap: Snapshot, changes: list[str]) -> list[str]:
    return [tr('直前の変更 [dim]({when})[/]:', when=_when(snap)), *change_lines(changes)]


def undo_result_lines(res: UndoResult) -> list[str]:
    lines = [tr('[green]✓[/] 元に戻しました [dim]({when} の状態)[/]', when=_when(res.snapshot))]
    if res.moved:
        lines.append(tr('  [dim]追加されていたファイル {n} 件を {backup} に移動しました[/]', n=len(res.moved), backup=escape(str(res.backup))))
    for rel in res.missing:
        lines.append(tr('  [yellow]![/] {path} を戻せませんでした [dim](`fern sync` で再取得)[/]', path=escape(rel)))
    return lines
