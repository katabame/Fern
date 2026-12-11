"""Command line entry point. With no subcommand, launches the TUI."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from rich.console import Console
from rich.prompt import Confirm, IntPrompt
from rich.table import Table

from fern import __version__
from fern.config import Config, config_path
from fern.core import UNAVAILABLE_ACTIONS, Fern, FernError, MigrationPlan, Plan, init_environment
from fern.manifest import MANIFEST_NAME, Manifest, ManifestError, find_manifest
from fern.models import (
    CURSEFORGE, HANGAR, LOADERS, MOD_LOADERS, MODRINTH, PLUGIN_LOADERS, SIDE_LABEL, SIDES, SOURCE_SHORT, content_label,
    human_count, human_size,
)
from fern.sources import SourceError

console = Console()
err = Console(stderr=True)


def _load(root: Path) -> Manifest:
    path = find_manifest(root)
    if not path:
        raise ManifestError(f"{MANIFEST_NAME} が見つかりません。`fern init` で環境を作成してください。")
    return Manifest.load(path)


def _print_plan(plan: Plan, label: str = "Mod") -> None:
    if plan.changes:
        t = Table(box=None, pad_edge=False, header_style="bold dim")
        t.add_column("")
        t.add_column(label)
        t.add_column("バージョン")
        t.add_column("src")
        t.add_column("サイズ", justify="right")
        t.add_column("")
        for c in plan.changes:
            mark = "[green]+[/]" if c.kind == "install" else "[cyan]↓[/]" if c.downgrade else "[yellow]↑[/]"
            ver = c.file.version if not c.old else f"[dim]{c.old.version}[/] → {c.file.version}"
            note = c.reason
            if not c.file.url:
                note = "[red]手動ダウンロードが必要[/]"
            elif c.file.release_type != "release":
                note = f"[magenta]{c.file.release_type}[/] {note}"
            if c.pin:
                note = f"{note} 固定します".strip()
            t.add_row(mark, c.project.name, ver, SOURCE_SHORT[c.file.source], human_size(c.file.size), f"[dim]{note}[/]")
        console.print(t)
    for p in plan.problems:
        console.print(f"[yellow]![/] {p}")


async def _apply(fern: Fern, plan: Plan, yes: bool) -> int:
    _print_plan(plan, fern.label)
    if not plan:
        console.print("[dim]変更はありません[/]")
        return 0
    total = sum(c.file.size for c in plan.downloadable)
    if not yes and not Confirm.ask(f"{len(plan.downloadable)} 件 ({human_size(total)}) を適用しますか?", default=True):
        return 1
    errors = await fern.execute(plan, lambda m: console.print(f"  [dim]{m}[/]"))
    for c in plan.manual:
        console.print(f"[yellow]![/] {c.project.name}: 作者が外部ダウンロードを許可していません → {c.project.url}")
    for e in errors:
        err.print(f"[red]✗[/] {e}")
    return 1 if errors else 0


UNAVAILABLE_LABEL = {"disable": "無効化", "remove": "削除", "keep": "そのまま残す"}


def _print_migration(mp: MigrationPlan, current: Manifest, unavailable: str) -> None:
    console.print(
        f"[bold]{current.minecraft}[/] / {current.loader}  →  [bold cyan]{mp.minecraft}[/] / [magenta]{mp.loader}[/]\n"
    )
    label = content_label(current.loader)
    _print_plan(mp.plan, label)
    if mp.unchanged:
        console.print(f"[dim]= そのまま使える{label}: {', '.join(m.name for m in mp.unchanged)}[/]")
    if current.server and mp.server:
        console.print(f"[yellow]↑[/] サーバー本体: [dim]{current.server.software} {current.server.version}[/] → "
                      f"{mp.server.software} {mp.server.version}")
    if mp.unavailable:
        console.print(f"[red]✗[/] {mp.minecraft} / {mp.loader} 用のファイルがない{label} ([bold]{UNAVAILABLE_LABEL[unavailable]}[/]):")
        for m in mp.unavailable:
            console.print(f"    [red]-[/] {m.name} [dim]{m.version}[/]")


VersionRow = tuple[str, str, str, bool]  # label, release type, published date, is current


def _print_versions(rows: list[VersionRow]) -> None:
    """Numbered list of versions, newest first."""
    t = Table(box=None, header_style="bold dim")
    for col, kw in (("#", {"justify": "right"}), ("バージョン", {}), ("種別", {}), ("公開日", {}), ("", {})):
        t.add_column(col, **kw)
    for i, (label, kind, date, current) in enumerate(rows, 1):
        kind = "" if kind == "release" else f"[magenta]{kind}[/]"
        t.add_row(f"[dim]{i}[/]", f"[bold]{label}[/]" if current else label, kind, f"[dim]{date[:10]}[/]",
                  "[green]← 現在[/]" if current else "")
    console.print(t)


def _pick(rows: list[VersionRow], what: str) -> int | None:
    """Show the versions and ask for one. Returns its index, or None to stop."""
    _print_versions(rows)
    if not sys.stdin.isatty():
        err.print(f"{what}を引数で指定してください")
        return None
    n = IntPrompt.ask(f"{what}の番号 (0 で中止)", default=0)
    return n - 1 if 1 <= n <= len(rows) else None


async def _versions(fern: Fern, args: argparse.Namespace) -> int:
    mod, files = await fern.mod_versions(args.mod)
    if not files:
        console.print(f"{mod.name}: {fern.mc} / {fern.loader} 用のファイルがありません")
        return 1
    rows = [(f.version, f.release_type, f.published, f.version_id == mod.version_id) for f in files]
    if args.command == "versions":
        _print_versions(rows)
        return 0
    if args.version:
        target: str | object = args.version
    else:
        console.print(f"[bold]{mod.name}[/] [dim]({fern.mc} / {fern.loader})[/]")
        i = _pick(rows, "バージョン")
        if i is None:
            return 1
        target = files[i]
    plan = await fern.plan_switch(args.mod, target, pin=not args.no_pin)  # type: ignore[arg-type]
    code = await _apply(fern, plan, args.yes)
    if code == 0 and not args.no_pin:
        console.print(f"[dim]📌 {mod.name} を固定しました (`fern unpin {mod.slug}` で解除すると update の対象に戻ります)[/]")
    return code


def _server_line(s) -> str:
    pre = f" [magenta]{s.release_type}[/]" if s.release_type != "release" else ""
    return f"[bold]{s.software}[/] {s.version}{pre}"


async def _server(fern: Fern, args: argparse.Namespace) -> int:
    say = lambda m: console.print(f"  [dim]{m}[/]")  # noqa: E731
    current = fern.manifest.server
    action = args.action or "status"

    if action == "status":
        if not current:
            if why := fern.server_reason():
                console.print(f"[dim]{why}[/]")
            else:
                console.print("サーバー本体は管理されていません [dim](`fern server install` で導入)[/]")
            return 0
        console.print(f"{_server_line(current)}  [dim]{', '.join(current.files)}[/]")
        if current.launch:
            console.print(f"起動: [cyan]{current.launch}[/]")
        if newer := await fern.server_update():
            console.print(f"[yellow]↑[/] 更新があります: {_server_line(newer)}  [dim](`fern server update`)[/]")
        else:
            console.print("[green]✓[/] 最新です")
        return 0

    if action in ("versions", "switch"):
        builds = await fern.server_builds()
        if not builds:
            err.print(f"{fern.loader} に {fern.mc} 用のビルドがありません")
            return 1
        cur = current.build if current else None
        rows = [(b.version, b.release_type, "", b.build == cur) for b in builds]
        if action == "versions":
            _print_versions(rows)
            return 0
        if args.build:
            release = await fern.server_build(args.build)
        else:
            i = _pick(rows, "ビルド")
            if i is None:
                return 1
            release = await fern.server_build(builds[i])
        if current and release.build == current.build:
            console.print(f"[green]✓[/] 既に {_server_line(current)} です")
            return 0
        before = f"{_server_line(current)} → " if current else ""
        console.print(f"{before}{_server_line(release)}")
        if not args.yes and not Confirm.ask("このビルドに切り替えますか?", default=True):
            return 1
        installed = await fern.install_server(release, say)
        console.print(f"[green]✓[/] {_server_line(installed)} に切り替えました")
        return 0

    if action == "remove":
        if not current:
            err.print("サーバー本体は管理されていません")
            return 1
        if not args.yes and not Confirm.ask(f"{current.software} {current.version} を管理対象から外しますか? (ファイルはバックアップへ移動)", default=False):
            return 1
        backup = fern.remove_server()
        console.print(f"[green]✓[/] 管理対象から外しました [dim](元のファイル: {backup})[/]")
        return 0

    if action == "install" and current:
        err.print(f"既に {current.software} {current.version} が入っています (`fern server update` で更新)")
        return 1
    if action == "update" and not current:
        err.print("サーバー本体は管理されていません (`fern server install` で導入)")
        return 1
    release = await fern.latest_server() if action == "install" else await fern.server_update()
    if release is None:
        if action == "update":
            console.print(f"[green]✓[/] {_server_line(current)} は最新です")
            return 0
        err.print(f"{fern.loader} に {fern.mc} 用のサーバー本体がありません")
        return 1
    before = f"{_server_line(current)} → " if current else ""
    console.print(f"{before}{_server_line(release)}")
    if release.installer:
        console.print("[dim]インストーラーを Java で実行します (ライブラリのダウンロードに数分かかることがあります)[/]")
    if not args.yes and not Confirm.ask("導入しますか?" if action == "install" else "更新しますか?", default=True):
        return 1
    installed = await fern.install_server(release, say)
    console.print(f"[green]✓[/] {_server_line(installed)} を導入しました")
    if installed.launch:
        console.print(f"起動: [cyan]{installed.launch}[/]")
    if action == "install" and installed.software not in ("velocity", "waterfall", "bungeecord"):
        console.print("[dim]初回起動後、Minecraft の EULA に同意する場合は eula.txt を eula=true にしてください[/]")
    return 0


async def _self_update(args: argparse.Namespace) -> int:
    from fern import selfupdate
    from fern.sources import make_client

    async with make_client() as client:
        release = await selfupdate.check(client, force=True)
        if release is None:
            console.print(f"[green]✓[/] Fern {__version__} は最新です")
            return 0
        console.print(f"[yellow]↑[/] Fern {__version__} → [bold]{release.version}[/]  [dim]{release.page}[/]")
        if args.check:
            return 0
        if not selfupdate.is_binary():
            console.print(f"[dim]{selfupdate.SOURCE_HINT}[/]")
            return 0
        if not args.yes and not Confirm.ask(f"{selfupdate.executable()} を更新しますか?", default=True):
            return 1
        path = await selfupdate.install(client, release)
    console.print(f"[green]✓[/] Fern {release.version} に更新しました [dim]({path})[/]")
    return 0


async def run(args: argparse.Namespace) -> int:
    root = Path(args.dir).resolve()
    cmd = args.command

    if cmd == "init":
        mc, loader = args.minecraft, args.loader
        if not mc:
            from fern.sources import make_client
            from fern.sources.modrinth import Modrinth

            async with make_client() as client:
                mc = (await Modrinth(client).game_versions())[0]
            console.print(f"[dim]Minecraft バージョン未指定のため最新の {mc} を使用します[/]")
        m = init_environment(root, args.name or root.name, mc, loader, args.mods_dir, args.side)
        side = f" / {SIDE_LABEL[m.side]}用" if m.side else ""
        console.print(f"[green]✓[/] {m.path} を作成しました ({m.minecraft} / {m.loader}{side})")
        console.print(f"[dim]既存の{content_label(m.loader)}がある場合は `fern scan` で取り込めます ({m.mods_dir}/)[/]")
        return 0

    if cmd == "self-update":
        return await _self_update(args)

    if cmd == "config":
        cfg = Config.load()
        if args.key == "curseforge-key":
            cfg.curseforge_api_key = args.value or None
        elif args.key == "prerelease":
            cfg.allow_prerelease = (args.value or "").lower() in ("1", "true", "yes", "on")
        elif args.key == "auto-update":
            cfg.auto_update = (args.value or "").lower() in ("1", "true", "yes", "on")
        elif args.key:
            err.print(f"不明な設定: {args.key}")
            return 2
        if args.key:
            console.print(f"[green]✓[/] {cfg.save()} に保存しました")
        key = cfg.curseforge_api_key
        console.print(f"curseforge-key = {'設定済み (' + key[:4] + '…)' if key else '[dim]未設定[/]'}")
        console.print(f"prerelease     = {cfg.allow_prerelease}")
        console.print(f"auto-update    = {cfg.auto_update}  [dim](単体バイナリのみ: TUI 起動時に Fern を自動更新)[/]")
        console.print(f"[dim]{config_path()}[/]")
        return 0

    manifest = _load(root)
    async with Fern(manifest) as fern:
        if cmd == "list":
            side = f" / {SIDE_LABEL[fern.side]}用" if fern.side else ""
            t = Table(box=None, header_style="bold dim",
                      title=f"{manifest.name} — {manifest.minecraft} / {manifest.loader}{side}")
            for col in (fern.label, "バージョン", "src", ""):
                t.add_column(col)
            for m in manifest.mods:
                flags = " ".join(
                    s for s, on in (("[cyan]pin[/]", m.pinned), ("[dim]dep[/]", m.dependency), ("[red]off[/]", m.disabled)) if on
                )
                t.add_row(m.name, m.version, SOURCE_SHORT.get(m.source, "?"), flags)
            console.print(t)
            console.print(f"[dim]{len(manifest.mods)} 件[/]")
            return 0

        if cmd == "search":
            source = {"mr": MODRINTH, "cf": CURSEFORGE, "hg": HANGAR}.get(args.source or "")
            hits, warnings = await fern.search(" ".join(args.query), source, args.limit)
            # Fixed widths for the short columns: when the row is wider than the terminal,
            # Rich otherwise shrinks them to nothing to make room for the summary.
            t = Table(box=None, header_style="bold dim", expand=True)
            t.add_column("src", width=3, no_wrap=True)
            t.add_column(fern.label, ratio=2, no_wrap=True, overflow="ellipsis")
            t.add_column("slug", ratio=1, no_wrap=True, overflow="ellipsis")
            t.add_column("DL", width=6, no_wrap=True, justify="right")
            t.add_column("概要", ratio=4, no_wrap=True, overflow="ellipsis")
            for p in hits:
                summary = " ".join(p.summary.split())  # some summaries contain line breaks
                t.add_row(SOURCE_SHORT[p.source], f"[bold]{p.name}[/]", f"[dim]{p.slug}[/]", human_count(p.downloads), summary)
            console.print(t)
            for w in warnings:
                console.print(f"[yellow]![/] {w}")
            return 0

        if cmd == "add":
            return await _apply(fern, await fern.plan_install(args.mods), args.yes)

        if cmd == "update":
            plan = await fern.plan_updates(args.mods or None)
            if args.check:
                _print_plan(plan, fern.label)
                if not plan:
                    console.print("[green]✓[/] すべて最新です")
                return 0
            return await _apply(fern, plan, args.yes)

        if cmd in ("versions", "switch"):
            return await _versions(fern, args)

        if cmd == "migrate":
            mp = await fern.plan_migration(args.minecraft, args.loader)
            _print_migration(mp, manifest, args.unavailable)
            if mp.server_missing:
                return 1
            n = len(mp.plan.changes)
            if not args.yes and not Confirm.ask(f"{n} 件を入れ替えて環境を切り替えますか?", default=True):
                return 1
            res = await fern.migrate(mp, args.unavailable, lambda m: console.print(f"  [dim]{m}[/]"))
            for e in res.errors:
                err.print(f"[red]✗[/] {e}")
            if res.rolled_back:
                err.print("[yellow]![/] 失敗したため元の状態に戻しました。環境は切り替わっていません")
                return 1
            for m in res.disabled:
                console.print(f"[dim]○ {m.name} を無効化しました[/]")
            for m in res.removed:
                console.print(f"[red]-[/] {m.name}")
            console.print(f"[green]✓[/] {mp.minecraft} / {mp.loader} に切り替えました")
            console.print(f"[dim]元の jar と fern.toml: {res.backup}[/]")
            return 0

        if cmd == "remove":
            for k in args.mods:
                if (mod := manifest.find(k)) and (deps := fern.dependents(mod)):
                    console.print(f"[yellow]![/] {mod.name} は {', '.join(d.name for d in deps)} に必要とされています")
            res = fern.remove(args.mods)
            for m in res.removed:
                console.print(f"[red]-[/] {m.name}")
            for k in res.not_found:
                console.print(f"[yellow]![/] '{k}' はインストールされていません")
            if res.orphans:
                names = ", ".join(o.name for o in res.orphans)
                if args.yes or Confirm.ask(f"不要になった依存 Mod ({names}) も削除しますか?", default=True):
                    for m in fern.remove([o.project_id for o in res.orphans]).removed:
                        console.print(f"[red]-[/] {m.name}")
            return 0

        if cmd in ("pin", "unpin"):
            for k in args.mods:
                m = fern.set_pinned(k, cmd == "pin")
                console.print(f"{'📌' if m.pinned else '  '} {m.name} {m.version}")
            return 0

        if cmd == "toggle":
            for k in args.mods:
                m = fern.toggle(k)
                console.print(f"{'[red]無効[/]' if m.disabled else '[green]有効[/]'} {m.name}")
            return 0

        if cmd == "side":
            if args.side is None:
                console.print(SIDE_LABEL[fern.side] + "用" if fern.side else "指定なし (クライアント / サーバー両用)")
                conflicts = await fern.side_conflicts()
            else:
                conflicts = await fern.set_side(None if args.side == "none" else args.side)
                console.print(f"[green]✓[/] {'指定なし' if not fern.side else SIDE_LABEL[fern.side] + '用'} にしました")
            for m, why in conflicts:
                console.print(f"[yellow]![/] {m.name} は{why}です [dim](`fern remove {m.slug}` で削除)[/]")
            return 0

        if cmd == "scan":
            res = await fern.scan(lambda msg: console.print(f"[dim]{msg}[/]"))
            for m in res.added:
                console.print(f"[green]+[/] {m.name} {m.version} [dim]({SOURCE_SHORT[m.source]})[/]")
            for u in res.unknown:
                console.print(f"[yellow]?[/] {u} [dim](不明なファイル)[/]")
            for m in res.missing:
                console.print(f"[red]![/] {m.filename} が見つかりません [dim](`fern sync` で再取得)[/]")
            for m, why in res.wrong_side:
                console.print(f"[yellow]![/] {m.name} は{why}です [dim]({SIDE_LABEL[fern.side]}環境では不要)[/]")
            if not (res.added or res.unknown or res.missing):
                console.print("[green]✓[/] フォルダとマニフェストは一致しています")
            return 0

        if cmd == "server":
            return await _server(fern, args)

        if cmd == "sync":
            n, errors = await fern.sync(lambda msg: console.print(f"  [dim]{msg}[/]"))
            console.print(f"[green]✓[/] {n} 件ダウンロードしました" if n else "[green]✓[/] 不足ファイルはありません")
            for e in errors:
                err.print(f"[red]✗[/] {e}")
            return 1 if errors else 0
    return 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="fern",
        description="Minecraft Mod / サーバープラグイン環境マネージャ (Modrinth / CurseForge / Hangar)",
        epilog=f"Mod ローダー: {', '.join(MOD_LOADERS)}\nサーバー (プラグイン): {', '.join(PLUGIN_LOADERS)}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-C", "--dir", default=".", help="環境ディレクトリ (既定: カレント)")
    p.add_argument("-V", "--version", action="version", version=f"fern {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<command>")

    s = sub.add_parser("init", help="この場所に環境 (fern.toml) を作成")
    s.add_argument("-m", "--minecraft", help="Minecraft バージョン (既定: 最新リリース)")
    s.add_argument("-l", "--loader", choices=LOADERS, default="fabric",
                   help="Mod ローダー、またはプラグイン用のサーバー (paper / velocity など)")
    s.add_argument("-n", "--name")
    s.add_argument("--mods-dir", help="jar を置くフォルダ (既定: mods、サーバーなら plugins)")
    s.add_argument("--side", choices=SIDES, help="Mod 環境の用途。server ならクライアント専用 Mod を除外")

    sub.add_parser("tui", help="TUI を起動 (既定)")
    sub.add_parser("list", aliases=["ls"], help="インストール済み Mod の一覧")

    s = sub.add_parser("search", aliases=["s"], help="Mod を検索 (Modrinth → CurseForge)")
    s.add_argument("query", nargs="+")
    s.add_argument("-s", "--source", choices=["mr", "cf", "hg"])
    s.add_argument("-n", "--limit", type=int, default=15)

    s = sub.add_parser("add", aliases=["install", "i"], help="Mod を追加 (slug / 名前 / URL / mr:slug / cf:slug)")
    s.add_argument("mods", nargs="+")
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("remove", aliases=["rm"], help="Mod を削除")
    s.add_argument("mods", nargs="+")
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("update", aliases=["up"], help="Mod を更新")
    s.add_argument("mods", nargs="*")
    s.add_argument("-c", "--check", action="store_true", help="確認のみ")
    s.add_argument("-y", "--yes", action="store_true")

    for name, desc in (("pin", "バージョンを固定"), ("unpin", "固定を解除"), ("toggle", "有効/無効を切り替え")):
        sub.add_parser(name, help=desc).add_argument("mods", nargs="+")

    s = sub.add_parser("versions", help="Mod の公開バージョン一覧 (この環境で使えるもの)")
    s.add_argument("mod")

    s = sub.add_parser("switch", help="Mod を指定バージョンに切り替え (ダウングレード)。省略時は一覧から選択")
    s.add_argument("mod")
    s.add_argument("version", nargs="?", help="バージョン名またはバージョン ID")
    s.add_argument("--no-pin", action="store_true", help="切り替え後に固定しない")
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("migrate", help="Minecraft バージョン / ローダーを切り替え (Mod も入れ替え)")
    s.add_argument("minecraft", help="切り替え先の Minecraft バージョン")
    s.add_argument("-l", "--loader", choices=LOADERS, help="ローダーも切り替える")
    s.add_argument(
        "-u", "--unavailable", choices=UNAVAILABLE_ACTIONS, default="disable",
        help="切り替え先に対応ファイルがない Mod の扱い (既定: disable)",
    )
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("side", help="Mod 環境の用途 (client / server / none) を表示・変更")
    s.add_argument("side", nargs="?", choices=[*SIDES, "none"])

    s = sub.add_parser("server", help="サーバー本体 (Paper / Fabric / Forge など) の状態・導入・更新")
    s.add_argument("action", nargs="?", choices=["status", "install", "update", "versions", "switch", "remove"])
    s.add_argument("build", nargs="?", help="switch: 切り替え先のビルド (省略時は一覧から選択)")
    s.add_argument("-y", "--yes", action="store_true")

    sub.add_parser("scan", help="mods / plugins フォルダ内の未登録 jar を識別して取り込む")
    sub.add_parser("sync", help="fern.toml にあって手元にないファイルをダウンロード")

    s = sub.add_parser("self-update", help="Fern 本体を最新版に更新")
    s.add_argument("--check", action="store_true", help="確認だけして更新しない")
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("config", help="設定の表示・変更")
    s.add_argument("key", nargs="?", choices=["curseforge-key", "prerelease", "auto-update"])
    s.add_argument("value", nargs="?")
    return p


ALIASES = {"ls": "list", "s": "search", "install": "add", "i": "add", "rm": "remove", "up": "update"}


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.command = ALIASES.get(args.command, args.command)
    if getattr(sys, "frozen", False):
        from fern.selfupdate import cleanup

        cleanup()
    if args.command in (None, "tui"):
        from fern.tui.app import run_tui

        run_tui(Path(args.dir).resolve())
        return
    try:
        code = asyncio.run(run(args))
    except (FernError, ManifestError, SourceError) as e:
        err.print(f"[red]error:[/] {e}")
        code = 1
    except KeyboardInterrupt:
        code = 130
    sys.exit(code)
