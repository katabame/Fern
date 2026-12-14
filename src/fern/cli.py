"""Command line entry point. With no subcommand, launches the TUI."""

import argparse
import sys
from pathlib import Path

from rich.console import Console

from fern import __version__
from fern.completion import DIRS, FILES, INSTALLED, SHELLS
from fern.config import Config

# Loaded on first use, so `fern --help` or `fern config` doesn't pay for httpx,
# asyncio or the TUI.
lazy import asyncio
lazy from rich.prompt import Confirm, IntPrompt
lazy from rich.table import Table
lazy from fern import selfupdate, settings, views
lazy from fern import server as server_sw
lazy from fern import mrpack
lazy from fern.core import UNAVAILABLE_ACTIONS, Fern, FernError, MigrationPlan, Plan, init_environment, split_filters
lazy from fern.sources import SourceError, make_client
lazy from fern.sources.modrinth import Modrinth
lazy from fern.tui.app import run_tui
from fern.manifest import MANIFEST_NAME, Manifest, ManifestError, find_manifest
from fern.models import (
    CATEGORIES, CURSEFORGE, HANGAR, KIND_SHORT, KINDS, LOADERS, kind_label, MOD_LOADERS, MODRINTH, PLUGIN_LOADERS, SIDE_FOR, SIDE_LABEL, SIDES, SORTS,
    SOURCE_SHORT, content_label, human_count, human_size,
)
from fern.i18n import tr

console = Console()
err = Console(stderr=True)


def _load(root: Path) -> Manifest:
    path = find_manifest(root)
    if not path:
        raise ManifestError(tr('{MANIFEST_NAME} が見つかりません。`fern init` で環境を作成してください。', MANIFEST_NAME=MANIFEST_NAME))
    return Manifest.load(path)


def _print_plan(plan: Plan, label: str = "Mod") -> None:
    if plan.changes:
        t = Table(box=None, pad_edge=False, header_style="bold dim")
        t.add_column("")
        t.add_column(label)
        t.add_column(tr('バージョン'))
        t.add_column("src")
        t.add_column(tr('サイズ'), justify="right")
        t.add_column("")
        for c in plan.changes:
            mark = "[green]+[/]" if c.kind == "install" else "[cyan]↓[/]" if c.downgrade else "[yellow]↑[/]"
            ver = c.file.version if not c.old else f"[dim]{c.old.version}[/] → {c.file.version}"
            note = c.reason
            if not c.file.url:
                note = tr('[red]手動ダウンロードが必要[/]')
            elif c.file.release_type != "release":
                note = f"[magenta]{c.file.release_type}[/] {note}"
            if c.pin:
                note = tr('{note} 固定します', note=note).strip()
            t.add_row(mark, c.project.name, ver, SOURCE_SHORT[c.file.source], human_size(c.file.size), f"[dim]{note}[/]")
        console.print(t)
    for p in plan.problems:
        console.print(f"[yellow]![/] {p}")


async def _apply(fern: Fern, plan: Plan, yes: bool) -> int:
    _print_plan(plan, fern.label)
    if not plan:
        console.print(tr('[dim]変更はありません[/]'))
        return 0
    total = sum(c.file.size for c in plan.downloadable)
    if not yes and not Confirm.ask(tr('{n} 件 ({human_size}) を適用しますか?', n=len(plan.downloadable), human_size=human_size(total)), default=True):
        return 1
    errors = await fern.execute(plan, lambda m: console.print(f"  [dim]{m}[/]"))
    for c in plan.manual:
        console.print(tr('[yellow]![/] {name}: 作者が外部ダウンロードを許可していません → {url}', name=c.project.name, url=c.project.url))
    for e in errors:
        err.print(f"[red]✗[/] {e}")
    return 1 if errors else 0


UNAVAILABLE_LABEL = {"disable": tr('無効化'), "remove": tr('削除'), "keep": tr('そのまま残す')}


def _print_migration(mp: MigrationPlan, current: Manifest, unavailable: str) -> None:
    console.print(
        f"[bold]{current.minecraft}[/] / {current.loader}  →  [bold cyan]{mp.minecraft}[/] / [magenta]{mp.loader}[/]\n"
    )
    label = content_label(current.loader)
    _print_plan(mp.plan, label)
    if mp.unchanged:
        console.print(tr('[dim]= そのまま使える{label}: {items}[/]', label=label, items=', '.join(m.name for m in mp.unchanged)))
    if current.server and mp.server:
        console.print(tr('[yellow]↑[/] サーバー本体: [dim]{software} {version}[/] → {software2} {version2}', software=current.server.software, version=current.server.version, software2=mp.server.software, version2=mp.server.version))
    if mp.unavailable:
        console.print(tr('[red]✗[/] {minecraft} / {loader} 用のファイルがない{label} ([bold]{UNAVAILABLE_LABEL}[/]):', minecraft=mp.minecraft, loader=mp.loader, label=label, UNAVAILABLE_LABEL=UNAVAILABLE_LABEL[unavailable]))
        for m in mp.unavailable:
            console.print(f"    [red]-[/] {m.name} [dim]{m.version}[/]")


VersionRow = tuple[str, str, str, bool]  # label, release type, published date, is current


def _print_versions(rows: list[VersionRow]) -> None:
    """Numbered list of versions, newest first."""
    t = Table(box=None, header_style="bold dim")
    for col, kw in (("#", {"justify": "right"}), (tr('バージョン'), {}), (tr('種別'), {}), (tr('公開日'), {}), ("", {})):
        t.add_column(col, **kw)
    for i, (label, kind, date, current) in enumerate(rows, 1):
        kind = "" if kind == "release" else f"[magenta]{kind}[/]"
        t.add_row(f"[dim]{i}[/]", f"[bold]{label}[/]" if current else label, kind, f"[dim]{date[:10]}[/]",
                  tr('[green]← 現在[/]') if current else "")
    console.print(t)


def _pick(rows: list[VersionRow], what: str) -> int | None:
    """Show the versions and ask for one. Returns its index, or None to stop."""
    _print_versions(rows)
    if not sys.stdin.isatty():
        err.print(tr('{what}を引数で指定してください', what=what))
        return None
    n = IntPrompt.ask(tr('{what}の番号 (0 で中止)', what=what), default=0)
    return n - 1 if 1 <= n <= len(rows) else None


async def _versions(fern: Fern, args: argparse.Namespace) -> int:
    mod, files = await fern.mod_versions(args.mod)
    if not files:
        console.print(tr('{name}: {mc} / {loader} 用のファイルがありません', name=mod.name, mc=fern.mc, loader=fern.loader))
        return 1
    rows = [(f.version, f.release_type, f.published, f.version_id == mod.version_id) for f in files]
    if args.command == "versions":
        _print_versions(rows)
        return 0
    if args.version:
        target: str | object = args.version
    else:
        console.print(f"[bold]{mod.name}[/] [dim]({fern.mc} / {fern.loader})[/]")
        i = _pick(rows, tr('バージョン'))
        if i is None:
            return 1
        target = files[i]
    plan = await fern.plan_switch(args.mod, target, pin=not args.no_pin)  # type: ignore[arg-type]
    code = await _apply(fern, plan, args.yes)
    if code == 0 and not args.no_pin:
        console.print(tr('[dim]📌 {name} を固定しました (`fern unpin {slug}` で解除すると update の対象に戻ります)[/]', name=mod.name, slug=mod.slug))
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
                console.print(tr('サーバー本体は管理されていません [dim](`fern server install` で導入)[/]'))
            return 0
        console.print(f"{_server_line(current)}  [dim]{', '.join(current.files)}[/]")
        if current.launch:
            console.print(tr('起動: [cyan]{launch}[/]', launch=current.launch))
        if newer := await fern.server_update():
            console.print(tr('[yellow]↑[/] 更新があります: {server_line}  [dim](`fern server update`)[/]', server_line=_server_line(newer)))
        else:
            console.print(tr('[green]✓[/] 最新です'))
        return 0

    if action in ("versions", "switch"):
        builds = await fern.server_builds()
        if not builds:
            err.print(tr('{loader} に {mc} 用のビルドがありません', loader=fern.loader, mc=fern.mc))
            return 1
        cur = current.build if current else None
        rows = [(b.version, b.release_type, "", b.build == cur) for b in builds]
        if action == "versions":
            _print_versions(rows)
            return 0
        if args.build:
            release = await fern.server_build(args.build)
        else:
            i = _pick(rows, tr('ビルド'))
            if i is None:
                return 1
            release = await fern.server_build(builds[i])
        if current and release.build == current.build:
            console.print(tr('[green]✓[/] 既に {server_line} です', server_line=_server_line(current)))
            return 0
        before = f"{_server_line(current)} → " if current else ""
        console.print(f"{before}{_server_line(release)}")
        if not args.yes and not Confirm.ask(tr('このビルドに切り替えますか?'), default=True):
            return 1
        installed = await fern.install_server(release, say)
        console.print(tr('[green]✓[/] {server_line} に切り替えました', server_line=_server_line(installed)))
        return 0

    if action == "start":
        argv, applied = fern.server_start(args.memory)
        if fern.needs_eula():
            console.print(tr('Minecraft サーバーの起動には EULA への同意が必要です: [cyan]{url}[/]', url=server_sw.EULA_URL))
            if not (args.accept_eula or Confirm.ask(tr('EULA に同意しますか? (eula.txt を eula=true にします)'), default=False)):
                return 1
            fern.accept_eula()
        if (args.memory or fern.config.server_memory) and not applied:
            console.print(tr('[yellow]![/] {software} のメモリは user_jvm_args.txt で設定します (-Xmx4G など)', software=current.software))
        console.print(tr('起動: [cyan]{command}[/]  [dim](停止は stop または Ctrl+C)[/]', command=" ".join(argv)))
        code = fern.run_server(argv)
        console.print(tr('[dim]サーバーが終了しました (終了コード {code})[/]', code=code))
        return code

    if action == "remove":
        if not current:
            err.print(tr('サーバー本体は管理されていません'))
            return 1
        if not args.yes and not Confirm.ask(tr('{software} {version} を管理対象から外しますか? (ファイルはバックアップへ移動)', software=current.software, version=current.version), default=False):
            return 1
        backup = fern.remove_server()
        console.print(tr('[green]✓[/] 管理対象から外しました [dim](元のファイル: {backup})[/]', backup=backup))
        return 0

    if action == "install" and current:
        err.print(tr('既に {software} {version} が入っています (`fern server update` で更新)', software=current.software, version=current.version))
        return 1
    if action == "update" and not current:
        err.print(tr('サーバー本体は管理されていません (`fern server install` で導入)'))
        return 1
    release = await fern.latest_server() if action == "install" else await fern.server_update()
    if release is None:
        if action == "update":
            console.print(tr('[green]✓[/] {server_line} は最新です', server_line=_server_line(current)))
            return 0
        err.print(tr('{loader} に {mc} 用のサーバー本体がありません', loader=fern.loader, mc=fern.mc))
        return 1
    before = f"{_server_line(current)} → " if current else ""
    console.print(f"{before}{_server_line(release)}")
    if release.installer:
        console.print(tr('[dim]インストーラーを Java で実行します (ライブラリのダウンロードに数分かかることがあります)[/]'))
    if not args.yes and not Confirm.ask(tr('導入しますか?') if action == "install" else tr('更新しますか?'), default=True):
        return 1
    installed = await fern.install_server(release, say)
    console.print(tr('[green]✓[/] {server_line} を導入しました', server_line=_server_line(installed)))
    if installed.launch:
        console.print(tr('起動: [cyan]{launch}[/]', launch=installed.launch))
    if action == "install":
        console.print(tr('[dim]`fern server start` で起動できます (初回は Minecraft の EULA への同意を確認します)[/]'))
    return 0


async def _self_update(args: argparse.Namespace) -> int:
    async with make_client() as client:
        release = await selfupdate.check(client)
        if release is None:
            console.print(tr('[green]✓[/] Fern {version__} は最新です', version__=__version__))
            return 0
        console.print(f"[yellow]↑[/] Fern {__version__} → [bold]{release.version}[/]  [dim]{release.page}[/]")
        if args.check:
            return 0
        if not selfupdate.is_binary():
            console.print(f"[dim]{selfupdate.SOURCE_HINT}[/]")
            return 0
        if not args.yes and not Confirm.ask(tr('{executable} を更新しますか?', executable=selfupdate.executable()), default=True):
            return 1
        path = await selfupdate.install(client, release)
    console.print(tr('[green]✓[/] Fern {version} に更新しました [dim]({path})[/]', version=release.version, path=path))
    return 0


def _file_safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "-" for c in name).strip("-") or "pack"


async def _import(root: Path, args: argparse.Namespace) -> int:
    """`fern import`: into the environment here, or a new one made for the pack."""
    pack = Path(args.pack).resolve()
    info = mrpack.read_info(pack)
    console.print(f"[bold]{info.name}[/] {info.version}  [dim]{info.minecraft} / {info.loader} · {tr('{n} ファイル', n=len(info.files))}[/]")
    if info.summary:
        console.print(f"[dim]{info.summary}[/]")
    path = find_manifest(root)
    if path:
        manifest = Manifest.load(path)
        console.print(tr('[dim]{path} に取り込みます[/]', path=path))
    else:
        manifest = None
        console.print(tr('[dim]{root} に新しい環境を作成して取り込みます[/]', root=root))
    if not args.yes and not Confirm.ask(tr('取り込みますか?'), default=True):
        return 1
    if manifest is None:
        manifest = init_environment(root, info.name, info.minecraft, info.loader, None, args.side)
    async with Fern(manifest) as fern:
        res = await fern.import_mrpack(pack, lambda m: console.print(f"  [dim]{m}[/]"))
    for e in res.errors:
        err.print(f"[red]✗[/] {e}")
    if res.skipped:
        console.print(tr('[dim]{SIDE_LABEL}環境では使わないファイル {n} 件を除きました[/]', SIDE_LABEL=SIDE_LABEL[manifest.side], n=len(res.skipped)))
    if res.backup:
        console.print(tr('[dim]上書きしたファイルの元の内容: {backup}[/]', backup=res.backup))
    added = len(res.scan.added) if res.scan else 0
    console.print(tr('[green]✓[/] ダウンロード {downloaded} 件 · 同梱ファイル {overrides} 件 · Fern の管理対象に {added} 件', downloaded=res.downloaded, overrides=res.overrides, added=added))
    for u in res.scan.unknown if res.scan else []:
        console.print(tr('[yellow]?[/] {u} [dim](どのソースでも識別できないため管理対象外)[/]', u=u))
    return 1 if res.errors else 0


async def run(args: argparse.Namespace) -> int:
    root = Path(args.dir).resolve()
    cmd = args.command

    if cmd == "init":
        mc, loader = args.minecraft, args.loader
        if not mc:
            async with make_client() as client:
                mc = (await Modrinth(client).game_versions())[0]
            console.print(tr('[dim]Minecraft バージョン未指定のため最新の {mc} を使用します[/]', mc=mc))
        m = init_environment(root, args.name or root.name, mc, loader, args.mods_dir, args.side)
        side = f" / {SIDE_FOR[m.side]}" if m.side else ""
        console.print(tr('[green]✓[/] {path} を作成しました ({minecraft} / {loader}{side})', path=m.path, minecraft=m.minecraft, loader=m.loader, side=side))
        console.print(tr('[dim]既存の{content_label}がある場合は `fern scan` で取り込めます ({mods_dir}/)[/]', content_label=content_label(m.loader), mods_dir=m.mods_dir))
        return 0

    if cmd == "self-update":
        return await _self_update(args)

    if cmd == "import":
        return await _import(root, args)

    if cmd == "config":
        cfg = Config.load()
        if args.key:
            try:
                settings.apply(cfg, args.key, args.value)
            except settings.SettingError as e:
                err.print(str(e))
                return 2
            console.print(tr('[green]✓[/] {save} に保存しました', save=cfg.save()))
        for line in settings.lines(cfg):
            console.print(line)
        return 0

    manifest = _load(root)
    async with Fern(manifest) as fern:
        if cmd == "list":
            side = f" / {SIDE_FOR[fern.side]}" if fern.side else ""
            t = Table(box=None, header_style="bold dim",
                      title=f"{manifest.name} — {manifest.minecraft} / {manifest.loader}{side}")
            for col in (fern.label, tr('バージョン'), "src", ""):
                t.add_column(col)
            for m in manifest.mods:
                flags = " ".join(
                    s for s, on in (
                        (f"[magenta]{KIND_SHORT.get(m.kind or '', '')}[/]", bool(m.kind)),
                        ("[cyan]pin[/]", m.pinned), ("[dim]dep[/]", m.dependency), ("[red]off[/]", m.disabled),
                    ) if on
                )
                t.add_row(m.name, m.version, SOURCE_SHORT.get(m.source, "?"), flags)
            console.print(t)
            console.print(tr('[dim]{n} 件[/]', n=len(manifest.mods)))
            return 0

        if cmd == "search":
            source = {"mr": MODRINTH, "cf": CURSEFORGE, "hg": HANGAR}.get(args.source or "")
            f = split_filters(" ".join(args.query))
            sort, category, kind = args.sort or f.sort, args.category or f.category, args.type or f.kind
            if not f.query and sort == "relevance" and not (category or kind):
                console.print(tr('[yellow]検索する語か、--sort / --category / --type を指定してください[/]'))
                return 2
            hits, warnings = await fern.search(f.query, source, args.limit, sort, category, kind)
            # Fixed widths for the short columns: when the row is wider than the terminal,
            # Rich otherwise shrinks them to nothing to make room for the summary.
            t = Table(box=None, header_style="bold dim", expand=True)
            t.add_column("src", width=3, no_wrap=True)
            t.add_column(kind_label(kind, fern.loader) if kind else fern.label, ratio=2, no_wrap=True, overflow="ellipsis")
            t.add_column("slug", ratio=1, no_wrap=True, overflow="ellipsis")
            t.add_column("DL", width=6, no_wrap=True, justify="right")
            t.add_column(tr('概要'), ratio=4, no_wrap=True, overflow="ellipsis")
            for p in hits:
                summary = " ".join(p.summary.split())  # some summaries contain line breaks
                t.add_row(SOURCE_SHORT[p.source], f"[bold]{p.name}[/]", f"[dim]{p.slug}[/]", human_count(p.downloads), summary)
            console.print(t)
            for w in warnings:
                console.print(f"[yellow]![/] {w}")
            return 0

        if cmd == "add":
            plan = await fern.plan_install(args.mods, args.type)
            if hint := views.datapack_hint(manifest.datapacks_dir, [c.project.kind for c in plan.changes]):
                console.print(hint)
            return await _apply(fern, plan, args.yes)

        if cmd == "update":
            plan = await fern.plan_updates(args.mods or None)
            if args.check:
                _print_plan(plan, fern.label)
                if not plan:
                    console.print(tr('[green]✓[/] すべて最新です'))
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
            if not args.yes and not Confirm.ask(tr('{n} 件を入れ替えて環境を切り替えますか?', n=n), default=True):
                return 1
            res = await fern.migrate(mp, args.unavailable, lambda m: console.print(f"  [dim]{m}[/]"))
            for e in res.errors:
                err.print(f"[red]✗[/] {e}")
            if res.rolled_back:
                err.print(tr('[yellow]![/] 失敗したため元の状態に戻しました。環境は切り替わっていません'))
                return 1
            for m in res.disabled:
                console.print(tr('[dim]○ {name} を無効化しました[/]', name=m.name))
            for m in res.removed:
                console.print(f"[red]-[/] {m.name}")
            console.print(tr('[green]✓[/] {minecraft} / {loader} に切り替えました', minecraft=mp.minecraft, loader=mp.loader))
            console.print(tr('[dim]元の jar と fern.toml: {backup}[/]', backup=res.backup))
            return 0

        if cmd == "remove":
            for k in args.mods:
                if (mod := manifest.find(k)) and (deps := fern.dependents(mod)):
                    console.print(tr('[yellow]![/] {name} は {items} に必要とされています', name=mod.name, items=', '.join(d.name for d in deps)))
            res = fern.remove(args.mods)
            for m in res.removed:
                console.print(f"[red]-[/] {m.name}")
            for k in res.not_found:
                console.print(tr("[yellow]![/] '{k}' はインストールされていません", k=k))
            if res.orphans:
                names = ", ".join(o.name for o in res.orphans)
                if args.yes or Confirm.ask(tr('不要になった依存 Mod ({names}) も削除しますか?', names=names), default=True):
                    for m in fern.remove([o.project_id for o in res.orphans]).removed:
                        console.print(f"[red]-[/] {m.name}")
            return 0

        if cmd == "changelog":
            if args.mods:
                targets = [(k, None) for k in args.mods]
            else:
                plan = await fern.plan_updates()
                targets = [(c.old.slug, c.file) for c in plan.changes if c.kind == "update" and c.old]
                if not targets:
                    console.print(tr('[green]✓[/] すべて最新です'))
                    return 0
            results = await asyncio.gather(*(fern.changelog(k, t) for k, t in targets), return_exceptions=True)
            failed = 0
            for i, result in enumerate(results):
                if i:
                    console.rule(style="dim")
                if isinstance(result, (FernError, SourceError)):
                    err.print(f"[yellow]![/] {result}")  # one mod failing shouldn't hide the others
                    failed += 1
                    continue
                if isinstance(result, BaseException):
                    raise result
                for r in views.changelog_renderables(*result):
                    console.print(r)
            return 1 if failed else 0

        if cmd == "why":
            mod, chains = fern.why(args.mod)
            needs = [d for pid in mod.depends_on if (d := manifest.by_project(pid))]
            for line in views.why_lines(mod, chains, needs):
                console.print(line)
            return 0

        if cmd in ("pin", "unpin"):
            for k in args.mods:
                m = fern.set_pinned(k, cmd == "pin")
                console.print(f"{'📌' if m.pinned else '  '} {m.name} {m.version}")
            return 0

        if cmd == "toggle":
            for k in args.mods:
                m = fern.toggle(k)
                console.print(tr('{x} {name}', x=tr('[red]無効[/]') if m.disabled else tr('[green]有効[/]'), name=m.name))
            return 0

        if cmd == "side":
            if args.side is None:
                console.print(SIDE_FOR[fern.side])
                conflicts = await fern.side_conflicts()
            else:
                conflicts = await fern.set_side(None if args.side == "none" else args.side)
                console.print(tr('[green]✓[/] 用途を {side} にしました', side=SIDE_FOR[fern.side]))
            for m, why in conflicts:
                console.print(tr('[yellow]![/] {name} は{why}です [dim](`fern remove {slug}` で削除)[/]', name=m.name, why=why, slug=m.slug))
            return 0

        if cmd == "export":
            dest = Path(args.output or f"{_file_safe(manifest.name)}-{args.pack_version}.mrpack").resolve()
            res = await fern.export_mrpack(dest, args.pack_version, args.include)
            for m, why in res.left_out:
                console.print(tr('[yellow]![/] {name} は含めませんでした ({why})', name=m.name, why=why))
            console.print(tr('[green]✓[/] {path} を書き出しました [dim](ダウンロード {files} 件 · 同梱 {overrides} 件)[/]', path=res.path, files=res.files, overrides=res.overrides))
            return 0

        if cmd == "undo":
            if args.list:
                for line in views.history_lines(fern.history.entries()):
                    console.print(line)
                return 0
            entries = fern.history.entries()
            if not entries:
                console.print(tr('[dim]元に戻せる変更はありません[/]'))
                return 1
            for line in views.undo_preview(*entries[0]):
                console.print(line)
            if not args.yes and not Confirm.ask(tr('この変更を元に戻しますか?'), default=True):
                return 1
            for line in views.undo_result_lines(fern.undo(expected=entries[0][0].path)):
                console.print(line)
            return 0

        if cmd == "scan":
            res = await fern.scan(lambda msg: console.print(f"[dim]{msg}[/]"))
            for m in res.added:
                console.print(f"[green]+[/] {m.name} {m.version} [dim]({SOURCE_SHORT[m.source]})[/]")
            for u in res.unknown:
                console.print(tr('[yellow]?[/] {u} [dim](不明なファイル)[/]', u=u))
            for m in res.missing:
                console.print(tr('[red]![/] {filename} が見つかりません [dim](`fern sync` で再取得)[/]', filename=m.filename))
            for m, why in res.wrong_side:
                console.print(tr('[yellow]![/] {name} は{why}です [dim]({SIDE_LABEL}環境では不要)[/]', name=m.name, why=why, SIDE_LABEL=SIDE_LABEL[fern.side]))
            if not (res.added or res.unknown or res.missing):
                console.print(tr('[green]✓[/] フォルダとマニフェストは一致しています'))
            return 0

        if cmd == "server":
            return await _server(fern, args)

        if cmd == "sync":
            n, errors = await fern.sync(lambda msg: console.print(f"  [dim]{msg}[/]"))
            console.print(tr('[green]✓[/] {n} 件ダウンロードしました', n=n) if n else tr('[green]✓[/] 不足ファイルはありません'))
            for e in errors:
                err.print(f"[red]✗[/] {e}")
            return 1 if errors else 0
    return 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="fern",
        description=tr('Minecraft Mod / サーバープラグイン環境マネージャ (Modrinth / CurseForge / Hangar)'),
        epilog=tr('Mod ローダー: {items}\nサーバー (プラグイン): {items2}', items=', '.join(MOD_LOADERS), items2=', '.join(PLUGIN_LOADERS)),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-C", "--dir", default=".", help=tr('環境ディレクトリ (既定: カレント)')).complete = DIRS
    p.add_argument("-V", "--version", action="version", version=f"fern {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<command>")

    s = sub.add_parser("init", help=tr('この場所に環境 (fern.toml) を作成'))
    s.add_argument("-m", "--minecraft", help=tr('Minecraft バージョン (既定: 最新リリース)'))
    s.add_argument("-l", "--loader", choices=LOADERS, default="fabric",
                   help=tr('Mod ローダー、またはプラグイン用のサーバー (paper / velocity など)'))
    s.add_argument("-n", "--name")
    s.add_argument("--mods-dir", help=tr('jar を置くフォルダ (既定: mods、サーバーなら plugins)')).complete = DIRS
    s.add_argument("--side", choices=SIDES, help=tr('Mod 環境の用途。server ならクライアント専用 Mod を除外'))

    sub.add_parser("tui", help=tr('TUI を起動 (既定)'))
    sub.add_parser("list", aliases=["ls"], help=tr('インストール済み Mod の一覧'))

    s = sub.add_parser("search", aliases=["s"], help=tr('Mod を検索 (Modrinth → CurseForge)'))
    s.add_argument("query", nargs="*")
    s.add_argument("-s", "--source", choices=["mr", "cf", "hg"])
    s.add_argument("-n", "--limit", type=int, default=15)
    s.add_argument("--sort", choices=SORTS, help=tr('並び順 (既定: relevance)'))
    s.add_argument("--category", metavar="CATEGORY", help=tr('Modrinth のカテゴリで絞り込む (例: optimization)')).complete = CATEGORIES
    s.add_argument("-t", "--type", choices=KINDS, help=tr('リソースパック・シェーダー・データパックを検索 (Modrinth)'))

    s = sub.add_parser("add", aliases=["install", "i"], help=tr('Mod を追加 (slug / 名前 / URL / mr:slug / cf:slug)'))
    s.add_argument("mods", nargs="+")
    s.add_argument("-y", "--yes", action="store_true")
    s.add_argument("-t", "--type", choices=KINDS, help=tr('リソースパック・シェーダー・データパックを追加 (Modrinth)'))

    s = sub.add_parser("remove", aliases=["rm"], help=tr('Mod を削除'))
    s.add_argument("mods", nargs="+").complete = INSTALLED
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("update", aliases=["up"], help=tr('Mod を更新'))
    s.add_argument("mods", nargs="*").complete = INSTALLED
    s.add_argument("-c", "--check", action="store_true", help=tr('確認のみ'))
    s.add_argument("-y", "--yes", action="store_true")

    for name, desc in (("pin", tr('バージョンを固定')), ("unpin", tr('固定を解除')), ("toggle", tr('有効/無効を切り替え'))):
        sub.add_parser(name, help=desc).add_argument("mods", nargs="+").complete = INSTALLED

    s = sub.add_parser("changelog", help=tr('更新内容を表示 (引数なしで、更新がある Mod すべて)'))
    s.add_argument("mods", nargs="*").complete = INSTALLED

    s = sub.add_parser("why", help=tr('その Mod を必要としている Mod を表示'))
    s.add_argument("mod").complete = INSTALLED

    s = sub.add_parser("versions", help=tr('Mod の公開バージョン一覧 (この環境で使えるもの)'))
    s.add_argument("mod").complete = INSTALLED

    s = sub.add_parser("switch", help=tr('Mod を指定バージョンに切り替え (ダウングレード)。省略時は一覧から選択'))
    s.add_argument("mod").complete = INSTALLED
    s.add_argument("version", nargs="?", help=tr('バージョン名またはバージョン ID'))
    s.add_argument("--no-pin", action="store_true", help=tr('切り替え後に固定しない'))
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("migrate", help=tr('Minecraft バージョン / ローダーを切り替え (Mod も入れ替え)'))
    s.add_argument("minecraft", help=tr('切り替え先の Minecraft バージョン'))
    s.add_argument("-l", "--loader", choices=LOADERS, help=tr('ローダーも切り替える'))
    s.add_argument(
        "-u", "--unavailable", choices=UNAVAILABLE_ACTIONS, default="disable",
        help=tr('切り替え先に対応ファイルがない Mod の扱い (既定: disable)'),
    )
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("side", help=tr('Mod 環境の用途 (client / server / none) を表示・変更'))
    s.add_argument("side", nargs="?", choices=[*SIDES, "none"])

    s = sub.add_parser("server", help=tr('サーバー本体 (Paper / Fabric / Forge など) の状態・導入・更新'))
    s.add_argument("action", nargs="?", choices=["status", "install", "update", "versions", "switch", "start", "remove"])
    s.add_argument("build", nargs="?", help=tr('switch: 切り替え先のビルド (省略時は一覧から選択)'))
    s.add_argument("-y", "--yes", action="store_true")
    s.add_argument("-m", "--memory", help=tr('start: 割り当てるメモリ (例: 4G。既定は設定の server-memory)'))
    s.add_argument("--accept-eula", action="store_true", help=tr('start: Minecraft の EULA に同意して起動'))

    s = sub.add_parser("import", help=tr('Modrinth のモッドパック (.mrpack) を取り込む (環境がなければ作成)'))
    s.add_argument("pack").complete = FILES
    s.add_argument("--side", choices=list(SIDES), help=tr('新しく作る環境の種類 (client / server)'))
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("export", help=tr('この環境を Modrinth のモッドパック (.mrpack) に書き出す'))
    s.add_argument("-o", "--output", help=tr('出力先 (既定: <名前>-<版>.mrpack)')).complete = FILES
    s.add_argument("--pack-version", default="1.0.0", help=tr('パックの版 (既定: 1.0.0)'))
    s.add_argument("-i", "--include", action="append", default=[], metavar="PATH",
                   help=tr('一緒に同梱するファイル・フォルダ (例: config。複数指定可)')).complete = FILES

    s = sub.add_parser("undo", help=tr('直前の変更を元に戻す'))
    s.add_argument("--list", action="store_true", help=tr('元に戻せる変更の一覧'))
    s.add_argument("-y", "--yes", action="store_true")

    sub.add_parser("scan", help=tr('mods / plugins フォルダ内の未登録 jar を識別して取り込む'))
    sub.add_parser("sync", help=tr('fern.toml にあって手元にないファイルをダウンロード'))

    s = sub.add_parser("self-update", help=tr('Fern 本体を最新版に更新'))
    s.add_argument("--check", action="store_true", help=tr('確認だけして更新しない'))
    s.add_argument("-y", "--yes", action="store_true")

    s = sub.add_parser("config", help=tr('設定の表示・変更'))
    s.add_argument("key", nargs="?", choices=settings.KEYS)
    s.add_argument("value", nargs="?", help="prerelease / auto-update: on|off, language: ja|en|auto, server-memory: 4G|none")

    s = sub.add_parser("completion", help=tr('シェルの補完スクリプトを出力 (bash / zsh / fish / powershell)'))
    s.add_argument("shell", choices=SHELLS)
    return p


ALIASES = {"ls": "list", "s": "search", "install": "add", "i": "add", "rm": "remove", "up": "update"}


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.command = ALIASES.get(args.command, args.command)
    if getattr(sys, "frozen", False):
        selfupdate.cleanup()
    if args.command == "completion":
        from fern.completion import script

        sys.stdout.write(script(args.shell, build_parser()))
        return
    if args.command in (None, "tui"):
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
