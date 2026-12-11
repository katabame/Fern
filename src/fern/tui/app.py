"""The Fern TUI: btop-style panels with a Claude Code-style prompt at the bottom."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from rich.cells import cell_len
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Key
from textual.screen import Screen
from textual.theme import ThemeProvider
from textual.widgets import ContentSwitcher, DataTable, Input, OptionList, RichLog, Static
from textual.widgets.option_list import Option

from fern import __version__
from fern.config import Config
from fern.core import Change, Fern, FernError, MigrationPlan, Plan, init_environment
from fern import selfupdate
from fern import server as server_sw
from fern.manifest import InstalledMod, Manifest, ManifestError, ServerInstall, find_manifest
from fern.models import (
    CURSEFORGE, HANGAR, MODRINTH, SIDE_LABEL, SOURCE_SHORT, Project, human_count, human_size, is_plugin_loader,
)
from fern.sources import SourceError, make_client
from fern.sources.modrinth import Modrinth
from fern.tui.i18n import THEME_PLACEHOLDER, JaCommandPalette, localize_bindings
from fern.tui.screens import ChoiceScreen, ConfirmScreen, HelpScreen, InitScreen, VersionScreen, plan_renderable

localize_bindings()

SERVER_KEY = "\x00server"  # row key of the server software in the installed list (never a project id)
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SRC_STYLE = {MODRINTH: "bold green", CURSEFORGE: "bold #f16436", HANGAR: "bold #3b82f6"}

COMMANDS: list[tuple[str, str, bool]] = [
    # name, description, takes arguments
    ("search", "Mod を検索", True),
    ("add", "追加 (slug / 名前 / URL / mr:x / cf:x / hg:x)", True),
    ("remove", "Mod を削除", True),
    ("update", "Mod を更新 (引数なしで全て)", False),
    ("check", "更新を確認", False),
    ("pin", "バージョンを固定", True),
    ("unpin", "固定を解除", True),
    ("toggle", "有効 / 無効を切り替え", True),
    ("migrate", "Minecraft バージョン / ローダーを切り替え (<version> [loader])", True),
    ("scan", "mods / plugins フォルダの未登録 jar を取り込む", False),
    ("sync", "不足している jar をダウンロード", False),
    ("cf-key", "CurseForge API キーを設定", True),
    ("prerelease", "beta / alpha を許可 (on|off)", True),
    ("side", "Mod 環境の用途を切り替え (client|server|none)", True),
    ("server", "サーバー本体の状態 / 導入 / 更新 (install|update)", True),
    ("self-update", "Fern 本体を最新版に更新", False),
    ("versions", "バージョン一覧から選んで切り替え (server でサーバー本体)", True),
    ("clear", "アクティビティをクリア", False),
    ("help", "ヘルプ", False),
    ("quit", "終了", False),
]


class PromptInput(Input):
    """Input with command history and slash-command completion."""

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.history: list[str] = []
        self.history_pos = 0

    def _suggest(self) -> OptionList:
        return self.app.query_one("#suggest", OptionList)

    async def _on_key(self, event: Key) -> None:
        sug = self._suggest()
        if sug.display and event.key in ("up", "down", "tab"):
            event.prevent_default()
            event.stop()
            if event.key == "tab":
                self._complete()
            elif event.key == "up":
                sug.action_cursor_up()
            else:
                sug.action_cursor_down()
            return
        if event.key in ("up", "down") and self.history:
            event.prevent_default()
            event.stop()
            step = -1 if event.key == "up" else 1
            self.history_pos = max(0, min(len(self.history), self.history_pos + step))
            self.value = self.history[self.history_pos] if self.history_pos < len(self.history) else ""
            self.cursor_position = len(self.value)
            return
        await super()._on_key(event)

    def _complete(self) -> bool:
        """Complete the highlighted command. Returns True if the input changed."""
        sug = self._suggest()
        if sug.highlighted is None:
            return False
        name = sug.get_option_at_index(sug.highlighted).id or ""
        new = f"/{name} "
        if self.value.strip() == new.strip():
            return False
        self.value = new
        self.cursor_position = len(new)
        return True

    def remember(self, line: str) -> None:
        if line and (not self.history or self.history[-1] != line):
            self.history.append(line)
        self.history_pos = len(self.history)


class FernApp(App):
    CSS_PATH = "app.tcss"
    TITLE = "fern"
    BINDINGS = [
        Binding("q", "quit", "終了"),
        Binding("ctrl+c", "quit", "終了", show=False, priority=True),
        Binding("ctrl+p", "command_palette", "コマンドパレット", show=False, priority=True,
                tooltip="コマンドパレットを開く"),
        Binding("question_mark", "help", "ヘルプ"),
        Binding("slash,i", "focus_prompt", "入力", show=False),
        Binding("escape", "escape", "戻る", show=False),
        Binding("1", "show('installed')", "インストール済", show=False),
        Binding("2", "show('results')", "検索結果", show=False),
        Binding("a", "add_selected", "追加", show=False),
        Binding("d,delete", "remove_selected", "削除", show=False),
        Binding("u", "update_selected", "更新", show=False),
        Binding("U", "update_all", "全て更新", show=False),
        Binding("c", "check_updates", "更新確認", show=False),
        Binding("p", "pin_selected", "固定", show=False),
        Binding("space", "toggle_selected", "有効/無効", show=False),
        Binding("v", "versions_selected", "バージョン選択", show=False),
        Binding("o", "open_selected", "開く", show=False),
    ]

    def __init__(self, root: Path) -> None:
        super().__init__()
        self.root = root
        self.fern: Fern | None = None
        self.updates: dict[str, Change] = {}
        self.server_newer: ServerInstall | None = None  # a newer build of the managed server
        self.results: list[Project] = []
        self.last_query = ""
        self.busy: dict[int, str] = {}
        self._busy_seq = 0
        self._spin = 0
        self.op_lock = asyncio.Lock()
        self.theme = "tokyo-night"

    # --------------------------------------------------------- command palette

    def get_system_commands(self, screen: Screen):
        yield SystemCommand("テーマ", "配色テーマを変更", self.action_change_theme)
        yield SystemCommand("終了", "アプリケーションを終了", self.action_quit)
        if screen.query("HelpPanel"):
            yield SystemCommand("キー", "キーとウィジェットのヘルプパネルを閉じる", self.action_hide_help_panel)
        else:
            yield SystemCommand("キー", "フォーカス中のウィジェットのヘルプと使えるキーの一覧を表示",
                                self.action_show_help_panel)
        if screen.maximized is not None:
            yield SystemCommand("元に戻す", "最大化したウィジェットを元のサイズに戻す", screen.action_minimize)
        elif screen.focused is not None and screen.focused.allow_maximize:
            yield SystemCommand("最大化", "フォーカス中のウィジェットを最大化", screen.action_maximize)
        yield SystemCommand("スクリーンショット", "現在の画面を SVG で保存",
                            lambda: self.set_timer(0.1, self._save_screenshot))

    def action_command_palette(self) -> None:
        if self.use_command_palette and not JaCommandPalette.is_open(self):
            self.push_screen(JaCommandPalette(id="--command-palette"))

    def search_themes(self) -> None:
        self.push_screen(JaCommandPalette(providers=[ThemeProvider], placeholder=THEME_PLACEHOLDER))

    def _save_screenshot(self) -> None:
        downloads = Path.home() / "Downloads"
        try:
            name = self.save_screenshot(path=str(downloads if downloads.is_dir() else Path.cwd()))
        except OSError as e:
            self.notify(f"スクリーンショットを保存できませんでした: {e}", title="スクリーンショット",
                        severity="error")
        else:
            self.notify(f"保存しました: {name}", title="スクリーンショット")

    # ------------------------------------------------------------------ layout

    def compose(self) -> ComposeResult:
        yield Static(id="topbar")
        with Horizontal(id="body"):
            with ContentSwitcher(initial="installed", id="left"):
                yield DataTable(id="installed", classes="panel", cursor_type="row", zebra_stripes=True)
                yield DataTable(id="results", classes="panel", cursor_type="row", zebra_stripes=True)
            with VerticalScroll(id="details", classes="panel"):
                yield Static(id="details-body")
        yield RichLog(id="log", classes="panel", markup=True, wrap=True, max_lines=500)
        yield OptionList(id="suggest")
        with Horizontal(id="prompt-box", classes="panel"):
            yield Static("❯", id="prompt-mark")
            yield PromptInput(id="prompt", placeholder="Mod を検索…  / でコマンド  ? でヘルプ")
        yield Static(id="hints")

    def on_mount(self) -> None:
        installed = self.query_one("#installed", DataTable)
        installed.border_title = "¹ installed"
        for label, key, width in (("", "state", 1), ("Mod", "name", None), ("バージョン", "version", None),
                                  ("src", "src", 3), ("", "flags", 11)):
            installed.add_column(label, key=key, width=width)
        results = self.query_one("#results", DataTable)
        results.border_title = "² search"
        for label, key, width in (("src", "src", 3), ("Mod", "name", 28), ("DL", "dl", 7), ("", "state", 2),
                                  ("概要", "summary", None)):
            results.add_column(label, key=key, width=width)
        self.query_one("#details").border_title = "³ details"
        self.query_one("#log").border_title = "⁴ activity"
        self.query_one("#prompt-box").border_title = "prompt"
        self.query_one("#suggest", OptionList).display = False
        self.set_interval(0.1, self._tick)
        self._update_hints()
        self.startup()

    @work
    async def startup(self) -> None:
        path = find_manifest(self.root)
        if path is None:
            versions: list[str] = []
            try:
                async with make_client() as client:
                    versions = await Modrinth(client).game_versions()
            except SourceError as e:
                self.log_line(f"[red]✗[/] {e}")
            answer = await self.push_screen_wait(InitScreen(self.root, versions))
            if not answer:
                self.exit()
                return
            manifest = init_environment(self.root, **answer)
            self.log_line(f"[green]✓[/] {manifest.path} を作成しました")
        else:
            try:
                manifest = Manifest.load(path)
            except ManifestError as e:
                self.exit(message=str(e))
                return
        self.fern = Fern(manifest, Config.load())
        if self.fern.label != "Mod":
            for table in ("#installed", "#results"):
                self.query_one(table, DataTable).columns["name"].label = Text(self.fern.label)
                self.query_one(table, DataTable).refresh()
            extra = " → Hangar" if self.fern.use_hangar else " のみ"
            self.log_line(f"[dim]{manifest.loader} サーバーのプラグイン環境です (Modrinth{extra})[/]")
        elif not self.fern.cf.available:
            self.log_line("[dim]CurseForge API キー未設定のため Modrinth のみ使用します (/cf-key で設定)[/]")
        self.refresh_installed()
        self.query_one("#prompt", Input).focus()
        self.check_self_update()
        if manifest.mods or manifest.server:
            self.check_updates(quiet=True)
        elif manifest.mods_path.exists() and any(manifest.mods_path.glob("*.jar")):
            self.log_line(f"{manifest.mods_dir} フォルダに未登録の jar があります。[b]/scan[/] で取り込めます")

    async def on_unmount(self) -> None:
        if self.fern:
            await self.fern.close()

    # ------------------------------------------------------------- rendering

    def _tick(self) -> None:
        self._spin = (self._spin + 1) % len(SPINNER)
        self._render_topbar()

    @property
    def _unit(self) -> str:
        """What the installed list counts: "plugins" in plugin environments, "mods" otherwise."""
        return "plugins" if self.fern and is_plugin_loader(self.fern.loader) else "mods"

    def _render_topbar(self) -> None:
        t = Text()
        t.append(" 🌿 fern ", "bold #9ece6a")
        t.append(f"v{__version__}", "dim")
        if self.fern:
            m = self.fern.manifest
            t.append("  │  ", "dim").append(m.name, "bold")
            t.append("  │  ", "dim").append("Minecraft ", "dim").append(m.minecraft, "bold cyan")
            t.append(" · ", "dim").append(m.loader, "bold magenta")
            if self.fern.side:
                t.append(" · ", "dim").append(self.fern.side, "bold #7aa2f7")
            if m.server:
                t.append("  │  ", "dim").append("⚙ ", "dim").append(f"{m.server.software} {m.server.version}", "bold")
            t.append("  │  ", "dim").append(f"{len(m.mods)} {self._unit}", "bold")
            if self.updates:
                t.append(f" · {len(self.updates)} updates", "bold yellow")
            t.append("  │  ", "dim").append("MR ", "dim").append("●", "green")
            if self.fern.use_hangar:
                t.append(" HG ", "dim").append("●", "#3b82f6")
            elif self.fern.label == "Mod":
                cf_on = self.fern.use_curseforge
                t.append(" CF ", "dim").append("●" if cf_on else "○", "#f16436" if cf_on else "dim")
        if self.busy:
            label = next(reversed(self.busy.values()))
            t.append("  │  ", "dim").append(f"{SPINNER[self._spin]} {label}", "yellow")
        self.query_one("#topbar", Static).update(t)

    def log_line(self, msg: str) -> None:
        self.query_one("#log", RichLog).write(f"[dim]{time.strftime('%H:%M:%S')}[/] {msg}")

    def refresh_installed(self, keep: str | None = None) -> None:
        if not self.fern:
            return
        table = self.query_one("#installed", DataTable)
        current = keep or self._selected_installed_key()
        table.clear()
        if server := self.fern.manifest.server:
            newer = self.server_newer
            ver = Text(server.version)
            if newer:
                ver.append(" → ", "dim").append(newer.version, "yellow")
            flags = Text("server ", "bold #7aa2f7")
            if server.release_type != "release":
                flags.append(server.release_type, "magenta")
            table.add_row(
                Text("↑", "bold yellow") if newer else Text("◆", "#7aa2f7"),
                Text(f"{server.software.capitalize()} (サーバー本体)", "bold #7aa2f7"),
                ver, Text("—", "dim"), flags, key=SERVER_KEY,
            )
        for m in sorted(self.fern.manifest.mods, key=lambda m: m.name.lower()):
            upd = self.updates.get(m.project_id)
            if m.disabled:
                state = Text("○", "dim")
            elif upd:
                state = Text("↑", "bold yellow")
            else:
                state = Text("●", "green")
            name = Text(m.name, "dim strike" if m.disabled else "bold")
            ver = Text(m.version, "dim" if m.disabled else "")
            if upd:
                ver.append(" → ", "dim").append(upd.file.version, "yellow")
            flags = Text()
            if m.pinned:
                flags.append("pin ", "cyan")
            if m.dependency:
                flags.append("dep ", "dim")
            if m.disabled:
                flags.append("off", "red")
            table.add_row(state, name, ver, Text(SOURCE_SHORT.get(m.source, "?"), SRC_STYLE.get(m.source, "")),
                          flags, key=m.project_id)
        n = len(self.fern.manifest.mods)
        n_updates = len(self.updates) + (1 if self.server_newer else 0)
        table.border_subtitle = f"{n} {self._unit}" + (f" · {n_updates} ↑" if n_updates else "")
        if current:
            try:
                table.move_cursor(row=table.get_row_index(current))
            except Exception:
                pass
        self._render_topbar()
        self.show_details()

    def refresh_results(self) -> None:
        table = self.query_one("#results", DataTable)
        table.clear()
        for p in self.results:
            installed = self.fern._installed_match(p) if self.fern else None
            table.add_row(
                Text(SOURCE_SHORT[p.source], SRC_STYLE[p.source]),
                Text(p.name, "bold"),
                Text(human_count(p.downloads), "dim"),
                Text("✓", "green") if installed else Text(""),
                Text((one_line := " ".join(p.summary.split()))[:90] + ("…" if len(one_line) > 90 else ""), "dim"),
                key=f"{p.source}:{p.id}",
            )
        table.border_title = f"² search: {self.last_query}"
        table.border_subtitle = f"{len(self.results)} 件 · Enter で追加"

    def _update_hints(self) -> None:
        def k(key: str, label: str) -> Text:
            return Text.assemble((key, "bold #7aa2f7"), (f" {label}  ", "dim"))

        focused = self.focused
        view = self.query_one("#left", ContentSwitcher).current
        if isinstance(focused, Input):
            parts = [k("Enter", "検索/実行"), k("/", "コマンド"), k("Tab", "補完"), k("↑↓", "履歴"), k("Esc", "一覧へ")]
        elif view == "results":
            parts = [k("Enter", "追加"), k("o", "開く"), k("1", "インストール済"), k("i", "入力"), k("?", "ヘルプ"), k("q", "終了")]
        else:
            parts = [k("u", "更新"), k("U", "全更新"), k("c", "確認"), k("v", "版を選ぶ"), k("d", "削除"), k("p", "固定"),
                     k("Space", "有効/無効"), k("o", "開く"), k("i", "入力"), k("?", "ヘルプ"), k("q", "終了")]
        self.query_one("#hints", Static).update(Text.assemble(*parts))

    def on_descendant_focus(self) -> None:
        self._update_hints()

    # ------------------------------------------------------------- selection

    def _selected_installed_key(self) -> str | None:
        table = self.query_one("#installed", DataTable)
        if table.row_count == 0:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        except Exception:
            return None

    def _server_selected(self) -> bool:
        return bool(self.fern and self.fern.manifest.server and self._selected_installed_key() == SERVER_KEY)

    def _render_server(self) -> None:
        s = self.fern.manifest.server if self.fern else None
        if not s:
            return
        t = Text()
        t.append(f"{s.software.capitalize()}\n", "bold #c0caf5")
        t.append(" サーバー本体 ", "reverse bold #7aa2f7").append("\n\n")

        def row(label: str, value: str | Text, style: str = "") -> None:
            t.append(label + " " * max(1, 11 - cell_len(label)), "dim")
            t.append(value if isinstance(value, Text) else Text(value, style)).append("\n")

        row("バージョン", s.version, "cyan")
        if self.server_newer:
            row("最新", Text(self.server_newer.version, "yellow").append("  (u で更新)", "dim"))
        if s.release_type != "release":
            row("種別", s.release_type, "magenta")
        row("起動", s.launch or "-", "bold")
        row("ファイル", ", ".join(s.files) or s.filename)
        row("方式", "インストーラー (Java で実行)" if s.installer else "jar をダウンロード")
        if home := server_sw.HOMEPAGES.get(s.software):
            row("URL", Text(home, "underline #7aa2f7"))
        t.append("\nu 更新 · v ビルドを選ぶ · d 管理対象から外す · o サイトを開く", "dim")
        self.query_one("#details-body", Static).update(t)

    def selected_mod(self) -> InstalledMod | None:
        key = self._selected_installed_key()
        return self.fern.manifest.by_project(key) if (self.fern and key) else None

    def selected_result(self) -> Project | None:
        table = self.query_one("#results", DataTable)
        if table.row_count == 0 or not self.results:
            return None
        idx = table.cursor_row
        return self.results[idx] if 0 <= idx < len(self.results) else None

    @property
    def view(self) -> str:
        return self.query_one("#left", ContentSwitcher).current or "installed"

    @on(DataTable.RowHighlighted)
    def _row_highlighted(self) -> None:
        self.show_details()

    @on(DataTable.RowSelected, "#results")
    def _result_selected(self) -> None:
        self.action_add_selected()

    # --------------------------------------------------------------- details

    def show_details(self) -> None:
        if self.view == "results":
            p = self.selected_result()
            if p:
                self._render_project(p, None)
                self.load_project_details(p.source, p.id, None)
        else:
            m = self.selected_mod()
            if self._server_selected():
                self._render_server()
            elif m:
                self._render_project(None, m)
                self.load_project_details(m.source, m.project_id, m.project_id)
            else:
                self.query_one("#details-body", Static).update(
                    Text.assemble(("Mod はまだありません\n\n", "bold"),
                                  ("下のプロンプトに名前を入力して検索し、Enter で追加できます。", "dim"))
                )

    @work(exclusive=True, group="details")
    async def load_project_details(self, source: str, project_id: str, installed_key: str | None) -> None:
        if not self.fern:
            return
        try:
            project = await self.fern.project(source, project_id)
        except SourceError:
            return
        if not project:
            return
        # only repaint if the selection hasn't moved on
        if installed_key is not None and self.view == "installed" and self._selected_installed_key() == installed_key:
            self._render_project(project, self.fern.manifest.by_project(installed_key))
        elif installed_key is None and self.view == "results" and (sel := self.selected_result()) and sel.id == project_id:
            self._render_project(project, None)

    def _render_project(self, p: Project | None, m: InstalledMod | None) -> None:
        t = Text()
        name = p.name if p else (m.name if m else "")
        source = p.source if p else (m.source if m else MODRINTH)
        t.append(name + "\n", "bold #c0caf5")
        t.append(f" {SOURCE_SHORT[source]} ", f"reverse {SRC_STYLE[source]}")
        if p and p.author:
            t.append(f"  by {p.author}", "dim")
        if p and p.downloads:
            t.append(f"  ⬇ {human_count(p.downloads)}", "dim")
        t.append("\n\n")
        if p and p.summary:
            t.append(p.summary + "\n\n")

        def row(label: str, value: str | Text, style: str = "") -> None:
            t.append(label + " " * max(1, 11 - cell_len(label)), "dim")
            t.append(value if isinstance(value, Text) else Text(value, style))
            t.append("\n")

        if m:
            row("バージョン", m.version, "cyan")
            if upd := self.updates.get(m.project_id):
                row("更新", Text.assemble(("→ ", "dim"), (upd.file.version, "bold yellow"), ("  u で更新", "dim")))
            row("ファイル", m.filename)
            state = ", ".join(s for s, on in (("固定", m.pinned), ("依存として追加", m.dependency), ("無効", m.disabled)) if on)
            if state:
                row("状態", state, "yellow")
            if self.fern:
                deps = [d.name for pid in m.depends_on if (d := self.fern.manifest.by_project(pid))]
                users = [u.name for u in self.fern.dependents(m)]
                if deps:
                    row("依存", ", ".join(deps))
                if users:
                    row("必要とする", ", ".join(users))
        elif p and self.fern and (inst := self.fern._installed_match(p)):
            row("状態", f"インストール済み ({inst.version})", "green")
        if p:
            if p.client_side or p.server_side:
                row("環境", f"client: {p.client_side or '?'} / server: {p.server_side or '?'}")
            if p.categories:
                row("カテゴリ", ", ".join(p.categories[:6]))
            row("slug", p.slug, "dim")
            row("URL", p.url, "underline #7aa2f7")
        self.query_one("#details-body", Static).update(t)

    # ---------------------------------------------------------------- busy

    def _busy_start(self, label: str) -> int:
        self._busy_seq += 1
        self.busy[self._busy_seq] = label
        return self._busy_seq

    def _busy_end(self, token: int) -> None:
        self.busy.pop(token, None)
        self._render_topbar()

    # --------------------------------------------------------------- prompt

    @on(Input.Changed, "#prompt")
    def _prompt_changed(self, event: Input.Changed) -> None:
        sug = self.query_one("#suggest", OptionList)
        value = event.value
        if value.startswith("/") and " " not in value:
            word = value[1:].lower()
            matches = [c for c in COMMANDS if c[0].startswith(word)]
            sug.clear_options()
            for name, desc, _ in matches:
                sug.add_option(Option(Text.assemble((f"/{name:<12}", "bold #7aa2f7"), (desc, "dim")), id=name))
            sug.display = bool(matches)
            if matches:
                sug.highlighted = 0
        else:
            sug.display = False

    @on(Input.Submitted, "#prompt")
    def _prompt_submitted(self, event: Input.Submitted) -> None:
        prompt = self.query_one("#prompt", PromptInput)
        sug = self.query_one("#suggest", OptionList)
        if sug.display and prompt._complete():
            # completed a command name; run it right away if it takes no arguments
            name = prompt.value.strip()[1:]
            if any(c[0] == name and c[2] for c in COMMANDS):
                return
        line = prompt.value.strip()
        sug.display = False
        prompt.value = ""
        if not line:
            return
        prompt.remember(line)
        self.run_line(line)

    @on(OptionList.OptionSelected, "#suggest")
    def _suggest_clicked(self, event: OptionList.OptionSelected) -> None:
        prompt = self.query_one("#prompt", PromptInput)
        prompt.value = f"/{event.option.id} "
        prompt.cursor_position = len(prompt.value)
        prompt.focus()

    def run_line(self, line: str) -> None:
        if not self.fern:
            return
        if not line.startswith("/"):
            self.do_search(line)
            return
        cmd, _, rest = line[1:].partition(" ")
        args = rest.split()
        cmd = cmd.lower()
        match cmd:
            case "search" | "s":
                self.do_search(rest)
            case "add" | "install" | "i":
                if args:
                    self.do_install(list(args))
                else:
                    self.log_line("[yellow]使い方:[/] /add <slug|名前|URL> …")
            case "remove" | "rm":
                for a in args:
                    if m := self.fern.manifest.find(a):
                        self.confirm_remove(m)
                    else:
                        self.log_line(f"[yellow]![/] '{a}' はインストールされていません")
            case "update" | "up":
                self.do_update(args or None)
            case "check":
                self.check_updates()
            case "pin" | "unpin":
                for a in args:
                    self._safe(lambda a=a: self.fern.set_pinned(a, cmd == "pin"), f"{'📌 固定' if cmd == 'pin' else '固定解除'}: {a}")
                self.refresh_installed()
            case "toggle":
                for a in args:
                    self._safe(lambda a=a: self.fern.toggle(a), f"切り替え: {a}")
                self.refresh_installed()
            case "migrate" | "minecraft" | "mc":
                if not args or len(args) > 2:
                    self.log_line("[yellow]使い方:[/] /migrate <Minecraft バージョン> [ローダー]")
                else:
                    self.do_migrate(args[0], args[1].lower() if len(args) > 1 else None)
            case "scan":
                self.do_scan()
            case "sync":
                self.do_sync()
            case "cf-key":
                cfg = self.fern.config
                cfg.curseforge_api_key = rest.strip() or None
                path = cfg.save()
                self.fern.cf.api_key = cfg.curseforge_api_key
                self.log_line(f"[green]✓[/] CurseForge API キーを{'保存' if cfg.curseforge_api_key else '削除'}しました [dim]({path})[/]")
                self._render_topbar()
            case "prerelease":
                cfg = self.fern.config
                cfg.allow_prerelease = (args[0].lower() if args else "") in ("on", "true", "1", "yes")
                cfg.save()
                self.log_line(f"prerelease = {'on' if cfg.allow_prerelease else 'off'}")
            case "side":
                self.do_side(args[0].lower() if args else None)
            case "server":
                action = args[0].lower() if args else "status"
                if action in ("status", "install", "update"):
                    self.do_server(action)
                else:
                    self.log_line("[yellow]使い方:[/] /server \\[install|update]  [dim](削除は CLI: fern server remove)[/]")
            case "versions":
                name = rest.strip()
                if not name:
                    self.log_line("[yellow]使い方:[/] /versions <mod> または /versions server")
                elif name.lower() == "server" and not self.fern.manifest.find(name):
                    self.choose_version(SERVER_KEY)
                else:
                    self.choose_version(name)
            case "self-update":
                self.check_self_update(force=True)
            case "clear":
                self.query_one("#log", RichLog).clear()
            case "help" | "h":
                self.action_help()
            case "quit" | "q" | "exit":
                self.exit()
            case _:
                self.log_line(f"[yellow]不明なコマンド:[/] /{cmd}  [dim](/help で一覧)[/]")

    def _safe(self, fn, ok: str) -> None:
        try:
            fn()
            self.log_line(ok)
        except FernError as e:
            self.log_line(f"[yellow]![/] {e}")

    # ---------------------------------------------------------------- workers

    @work(exclusive=True, group="search")
    async def do_search(self, query: str) -> None:
        if not self.fern or not query.strip():
            return
        token = self._busy_start(f"検索中: {query}")
        try:
            self.results, warnings = await self.fern.search(query)
            self.last_query = query
            for w in warnings:
                self.log_line(f"[yellow]![/] {w}")
        finally:
            self._busy_end(token)
        self.refresh_results()
        self.action_show("results")
        self.log_line(f"検索 [b]{query}[/] → {len(self.results)} 件")
        if self.results:
            self.query_one("#results", DataTable).focus()

    @work(group="ops")
    async def do_install(self, refs: list) -> None:
        if not self.fern:
            return
        async with self.op_lock:
            names = ", ".join(r.name if isinstance(r, Project) else r for r in refs)
            token = self._busy_start(f"依存関係を解決中: {names}")
            try:
                plan = await self.fern.plan_install(refs)
            except (SourceError, FernError) as e:
                self.log_line(f"[red]✗[/] {e}")
                return
            finally:
                self._busy_end(token)
            await self._apply_plan(plan, "+ install")
        self.refresh_results()

    async def _apply_plan(self, plan: Plan, title: str, confirm: bool = True) -> None:
        assert self.fern
        if not plan:
            for p in plan.problems:
                self.log_line(f"[yellow]![/] {p}")
            if not plan.problems:
                self.log_line("[dim]変更はありません[/]")
            return
        size = human_size(sum(c.file.size for c in plan.downloadable))
        if confirm and not await self.push_screen_wait(
            ConfirmScreen(f"{title} · {len(plan.changes)} 件 · {size}", plan_renderable(plan))
        ):
            self.log_line("[dim]キャンセルしました[/]")
            return
        token = self._busy_start("ダウンロード中")
        try:
            errors = await self.fern.execute(plan, self._progress)
        finally:
            self._busy_end(token)
        for c in plan.downloadable:
            self.updates.pop(c.file.project_id, None)
        for c in plan.manual:
            self.log_line(f"[yellow]![/] {c.project.name}: 作者が外部ダウンロードを許可していません → {c.project.url}")
        for e in errors:
            self.log_line(f"[red]✗[/] {e}")
        for p in plan.problems:
            self.log_line(f"[yellow]![/] {p}")
        self.refresh_installed()

    def _progress(self, msg: str) -> None:
        color = "green" if msg.startswith("✓") else "cyan"
        self.log_line(f"[{color}]{msg[0]}[/]{msg[1:]}")

    @work(group="ops")
    async def check_updates(self, quiet: bool = False) -> None:
        if not self.fern:
            return
        token = self._busy_start("更新を確認中")
        try:
            plan = await self.fern.plan_updates()
        except (SourceError, FernError) as e:
            self.log_line(f"[red]✗[/] {e}")
            return
        finally:
            self._busy_end(token)
        self.updates = {c.old.project_id: c for c in plan.changes if c.kind == "update" and c.old}
        self.server_newer = None
        if self.fern.manifest.server:
            try:
                self.server_newer = await self.fern.server_update()
            except (SourceError, FernError) as e:
                self.log_line(f"[yellow]![/] サーバー本体: {e}")
        if self.updates:
            self.log_line(f"[yellow]↑[/] {len(self.updates)} 件の更新があります  [dim](U ですべて更新)[/]")
        if self.server_newer:
            s = self.server_newer
            self.log_line(f"[yellow]↑[/] サーバー本体の更新があります: [b]{s.software}[/] {s.version}  [dim](一覧で選んで u)[/]")
        if not self.updates and not self.server_newer and not quiet:
            self.log_line("[green]✓[/] すべて最新です")
        for p in plan.problems:
            self.log_line(f"[yellow]![/] {p}")
        self.refresh_installed()

    @work(group="ops")
    async def do_update(self, keys: list[str] | None) -> None:
        if not self.fern:
            return
        async with self.op_lock:
            token = self._busy_start("更新を確認中")
            try:
                plan = await self.fern.plan_updates(keys)
            except (SourceError, FernError) as e:
                self.log_line(f"[red]✗[/] {e}")
                return
            finally:
                self._busy_end(token)
            if not plan and not plan.problems:
                self.log_line("[green]✓[/] すべて最新です")
                self.updates.clear()
                self.refresh_installed()
                return
            await self._apply_plan(plan, "↑ update", confirm=keys is None or len(plan.changes) > 1)

    @work(group="ops")
    async def confirm_remove_server(self) -> None:
        if not self.fern or not (s := self.fern.manifest.server):
            return
        body = Text.assemble(("- ", "bold red"), (f"{s.software} {s.version}", "bold"), "\n",
                             (", ".join(s.files), "dim"), ("\n\nファイルは .fern/backups/ に移動します", "dim"))
        if not await self.push_screen_wait(ConfirmScreen("- server", body, "サーバー本体を管理対象から外しますか?")):
            return
        async with self.op_lock:
            try:
                backup = self.fern.remove_server()
            except FernError as e:
                self.log_line(f"[yellow]![/] {e}")
                return
        self.server_newer = None
        self.log_line(f"[red]-[/] サーバー本体 {s.software} {s.version} [dim](元のファイル: {backup})[/]")
        self.refresh_installed()

    @work(group="ops")
    async def confirm_remove(self, mod: InstalledMod) -> None:
        if not self.fern:
            return
        body = Text.assemble(("- ", "bold red"), (mod.name, "bold"), f"  {mod.version}\n", (mod.filename, "dim"))
        if users := self.fern.dependents(mod):
            body.append(f"\n\n! {', '.join(u.name for u in users)} がこの Mod を必要としています", "yellow")
        if not await self.push_screen_wait(ConfirmScreen("- remove", body, "削除しますか?")):
            return
        async with self.op_lock:
            res = self.fern.remove([mod.project_id])
            for m in res.removed:
                self.log_line(f"[red]-[/] {m.name}")
                self.updates.pop(m.project_id, None)
            if res.orphans:
                names = "\n".join(f"  - {o.name}" for o in res.orphans)
                if await self.push_screen_wait(
                    ConfirmScreen("- orphans", Text(f"不要になった依存 Mod があります:\n{names}"), "これらも削除しますか?")
                ):
                    for m in self.fern.remove([o.project_id for o in res.orphans]).removed:
                        self.log_line(f"[red]-[/] {m.name} [dim](依存)[/]")
        self.refresh_installed()
        self.refresh_results()

    @work(group="ops")
    async def do_migrate(self, minecraft: str, loader: str | None) -> None:
        if not self.fern:
            return
        from fern.models import LOADERS

        if loader and loader not in LOADERS:
            self.log_line(f"[yellow]![/] 不明なローダー: {loader}  [dim]({' / '.join(LOADERS)})[/]")
            return
        async with self.op_lock:
            target = f"{minecraft} / {loader or self.fern.loader}"
            token = self._busy_start(f"{target} への切り替えを計画中")
            try:
                mp = await self.fern.plan_migration(minecraft, loader)
            except (SourceError, FernError) as e:
                self.log_line(f"[red]✗[/] {e}")
                return
            finally:
                self._busy_end(token)
            if mp.server_missing:
                for p in mp.plan.problems:
                    self.log_line(f"[yellow]![/] {p}")
                return
            choices = [("y", "切り替える", "disable")]
            if mp.unavailable:
                choices = [("y", "切り替える (非対応は無効化)", "disable"),
                           ("r", "非対応は削除", "remove"),
                           ("k", "非対応はそのまま", "keep")]
            answer = await self.push_screen_wait(
                ChoiceScreen(f"⇄ migrate · {self.fern.mc} / {self.fern.loader} → {mp.minecraft} / {mp.loader}",
                             self._migration_renderable(mp), "環境を切り替えますか?", choices)
            )
            if answer is None:
                self.log_line("[dim]キャンセルしました[/]")
                return
            token = self._busy_start(f"{target} に切り替え中")
            try:
                res = await self.fern.migrate(mp, answer, self._progress)
            finally:
                self._busy_end(token)
        for e in res.errors:
            self.log_line(f"[red]✗[/] {e}")
        if res.rolled_back:
            self.log_line("[yellow]![/] 失敗したため元の状態に戻しました。環境は切り替わっていません")
        else:
            for m in res.disabled:
                self.log_line(f"[dim]○ {m.name} を無効化しました[/]")
            for m in res.removed:
                self.log_line(f"[red]-[/] {m.name}")
            self.log_line(f"[green]✓[/] [b]{mp.minecraft} / {mp.loader}[/] に切り替えました [dim](元のファイル: {res.backup})[/]")
        self.updates.clear()
        self.server_newer = None
        self.results = []
        self.refresh_results()
        self.refresh_installed()

    def _migration_renderable(self, mp: MigrationPlan):
        from rich.console import Group

        parts = [plan_renderable(mp.plan)] if (mp.plan.changes or mp.plan.problems) else []
        if mp.server and (current := self.fern.manifest.server if self.fern else None):
            parts.append(Text.assemble(("\n↑ サーバー本体: ", "bold yellow"), (f"{current.software} {current.version}", "dim"),
                                       " → ", (f"{mp.server.software} {mp.server.version}", "bold")))
        if mp.unchanged:
            parts.append(Text(f"\n= そのまま使える: {', '.join(m.name for m in mp.unchanged)}", "dim"))
        if mp.unavailable:
            parts.append(Text(f"\n✗ {mp.minecraft} / {mp.loader} 用のファイルがない Mod:", "bold red"))
            parts += [Text.assemble(("  - ", "red"), m.name, (f"  {m.version}", "dim")) for m in mp.unavailable]
        parts.append(Text("\n置き換えるファイルと fern.toml は .fern/backups/ に保存され、失敗時は自動で元に戻します", "dim"))
        return Group(*parts)

    @work(group="ops")
    async def do_scan(self) -> None:
        if not self.fern:
            return
        async with self.op_lock:
            token = self._busy_start("スキャン中")
            try:
                res = await self.fern.scan(lambda m: self.log_line(f"[dim]{m}[/]"))
            finally:
                self._busy_end(token)
        for m in res.added:
            self.log_line(f"[green]+[/] {m.name} {m.version} [dim]({SOURCE_SHORT[m.source]})[/]")
        for u in res.unknown:
            self.log_line(f"[yellow]?[/] {u} [dim]— どのソースでも識別できませんでした[/]")
        for m in res.missing:
            self.log_line(f"[red]![/] {m.filename} が見つかりません [dim](/sync で再取得)[/]")
        self._report_side_conflicts(res.wrong_side)
        if not (res.added or res.unknown or res.missing):
            self.log_line("[green]✓[/] フォルダとマニフェストは一致しています")
        self.refresh_installed()
        if res.added:
            self.check_updates(quiet=True)

    def _report_side_conflicts(self, conflicts) -> None:
        if conflicts and self.fern and self.fern.side:
            for m, why in conflicts:
                self.log_line(f"[yellow]![/] {m.name} は{why}です [dim]({SIDE_LABEL[self.fern.side]}環境では不要 · /remove {m.slug})[/]")

    @work(group="ops")
    async def do_side(self, side: str | None) -> None:
        if not self.fern:
            return
        if side is None:
            current = f"{SIDE_LABEL[self.fern.side]}用" if self.fern.side else "指定なし (両用)"
            self.log_line(f"用途: {current}  [dim](/side client|server|none)[/]")
            self._report_side_conflicts(await self.fern.side_conflicts())
            return
        async with self.op_lock:
            token = self._busy_start("用途を確認中")
            try:
                conflicts = await self.fern.set_side(None if side == "none" else side)
            except FernError as e:
                self.log_line(f"[yellow]![/] {e}")
                return
            finally:
                self._busy_end(token)
        self.log_line(f"[green]✓[/] 用途を{SIDE_LABEL[self.fern.side] + '用' if self.fern.side else '指定なし'}にしました")
        self._report_side_conflicts(conflicts)
        self._render_topbar()

    @work(exclusive=True, group="self-update")
    async def check_self_update(self, force: bool = False) -> None:
        """At startup: say when a newer Fern is out (or install it, with auto-update on).
        With ``force`` (/self-update): ask GitHub now and offer to install."""
        if not self.fern:
            return
        try:
            release = await selfupdate.check(self.fern.client, force=force)
        except SourceError as e:
            if force:
                self.log_line(f"[red]✗[/] {e}")
            return
        if release is None:
            if force:
                self.log_line(f"[green]✓[/] Fern {__version__} は最新です")
            return
        self.log_line(f"[yellow]↑[/] Fern [b]{release.version}[/] が出ています (現在 {__version__})  [dim]{release.page}[/]")
        if not selfupdate.is_binary():
            if force:
                self.log_line(f"[dim]{selfupdate.SOURCE_HINT}[/]")
            return
        if not force and not self.fern.config.auto_update:
            self.log_line("[dim]/self-update で更新できます (fern config auto-update on で自動更新)[/]")
            return
        if force and not await self.push_screen_wait(
            ConfirmScreen("↑ Fern", Text(f"Fern {__version__} → {release.version}\n{selfupdate.executable()}"), "更新しますか?")
        ):
            return
        token = self._busy_start(f"Fern {release.version} を取得中")
        try:
            path = await selfupdate.install(self.fern.client, release)
        except SourceError as e:
            self.log_line(f"[red]✗[/] Fern の更新に失敗しました: {e}")
            return
        finally:
            self._busy_end(token)
        self.log_line(f"[green]✓[/] Fern {release.version} に更新しました。次回起動から新しい版になります [dim]({path})[/]")

    @work(group="ops")
    async def do_server(self, action: str) -> None:
        if not self.fern:
            return
        fern, current, line = self.fern, self.fern.manifest.server, self._server_line

        if action == "install" and current:
            self.log_line(f"[yellow]![/] 既に {line(current)} が入っています [dim](/server update)[/]")
            return
        if action == "update" and not current:
            self.log_line("[yellow]![/] サーバー本体は管理されていません [dim](/server install)[/]")
            return
        if action == "status" and not current:
            why = fern.server_reason()
            self.log_line(f"[dim]{why}[/]" if why else "サーバー本体は管理されていません [dim](/server install で導入)[/]")
            return
        token = self._busy_start("サーバー本体を確認中")
        try:
            release = await (fern.latest_server() if action == "install" else fern.server_update())
        except (SourceError, FernError) as e:
            self.log_line(f"[red]✗[/] {e}")
            return
        finally:
            self._busy_end(token)
        if action == "status":
            self.server_newer = release
            self.refresh_installed()
            self.log_line(f"サーバー本体: {line(current)}  [dim]起動: {current.launch}[/]")
            self.log_line(f"[yellow]↑[/] 更新があります: {line(release)} [dim](/server update)[/]" if release
                          else "[green]✓[/] サーバー本体は最新です")
            return
        if release is None:
            self.log_line("[green]✓[/] サーバー本体は最新です" if current
                          else f"[yellow]![/] {fern.loader} に {fern.mc} 用のサーバー本体がありません")
            return
        await self._install_server(release, action)

    @staticmethod
    def _server_line(s: ServerInstall) -> str:
        pre = f" [magenta]{s.release_type}[/]" if s.release_type != "release" else ""
        return f"[b]{s.software}[/] {s.version}{pre}"

    async def _install_server(self, release: ServerInstall, action: str) -> None:
        """Confirm, then install / update / switch to ``release``. Runs inside a worker."""
        assert self.fern
        current, line = self.fern.manifest.server, self._server_line
        body = Text.from_markup((f"{line(current)} → " if current else "") + line(release))
        if release.installer:
            body.append("\n\nインストーラーを Java で実行します (数分かかることがあります)", "dim")
        question = {"install": "導入しますか?", "update": "更新しますか?"}.get(action, "このビルドに切り替えますか?")
        if not await self.push_screen_wait(ConfirmScreen(f"⚙ server {action}", body, question)):
            return
        async with self.op_lock:
            token = self._busy_start(f"{release.software} を導入中")
            try:
                installed = await self.fern.install_server(release, lambda m: self.log_line(f"[dim]{m}[/]"))
            except FernError as e:
                self.log_line(f"[red]✗[/] {e}")
                return
            finally:
                self._busy_end(token)
        self.log_line(f"[green]✓[/] {line(installed)} を導入しました  [dim]起動: {installed.launch}[/]")
        if action == "install" and installed.software not in ("velocity", "waterfall", "bungeecord"):
            self.log_line("[dim]初回起動後、EULA に同意する場合は eula.txt を eula=true にしてください[/]")
        self.server_newer = None
        if action == "switch":
            try:
                self.server_newer = await self.fern.server_update()
            except (SourceError, FernError):
                pass
        self.refresh_installed(keep=SERVER_KEY)

    @work(group="ops")
    async def choose_version(self, key: str) -> None:
        """List the versions of a mod (or builds of the server) and switch to the one picked."""
        if not self.fern:
            return
        fern = self.fern
        server = key == SERVER_KEY
        token = self._busy_start("バージョン一覧を取得中")
        try:
            if server:
                builds = await fern.server_builds()
                cur = fern.manifest.server.build if fern.manifest.server else None
                rows = [(b.version, b.release_type, "", b.build == cur) for b in builds]
                title = f"⚙ {fern.manifest.server.software if fern.manifest.server else fern.loader} · {fern.mc}"
            else:
                mod, files = await fern.mod_versions(key)
                rows = [(f.version, f.release_type, f.published, f.version_id == mod.version_id) for f in files]
                title = f"⇄ {mod.name} · {fern.mc} / {fern.loader}"
        except (SourceError, FernError) as e:
            self.log_line(f"[red]✗[/] {e}")
            return
        finally:
            self._busy_end(token)
        if not rows:
            self.log_line(f"[yellow]![/] {fern.mc} / {fern.loader} 用のバージョンがありません")
            return
        i = await self.push_screen_wait(VersionScreen(title, rows))
        if i is None:
            return
        if rows[i][3]:
            self.log_line(f"[dim]{rows[i][0]} は現在のバージョンです[/]")
            return
        if server:
            try:
                release = await fern.server_build(builds[i])
            except (SourceError, FernError) as e:
                self.log_line(f"[red]✗[/] {e}")
                return
            await self._install_server(release, "switch")
            return
        async with self.op_lock:
            try:
                plan = await fern.plan_switch(mod.project_id, files[i])
            except (SourceError, FernError) as e:
                self.log_line(f"[red]✗[/] {e}")
                return
            await self._apply_plan(plan, "⇄ version")
        if (now := fern.manifest.by_project(mod.project_id)) and now.version_id == files[i].version_id:
            self.log_line(f"[dim]📌 {mod.name} を固定しました (p で解除すると更新の対象に戻ります)[/]")
        self.refresh_installed(keep=mod.project_id)

    @work(group="ops")
    async def do_sync(self) -> None:
        if not self.fern:
            return
        async with self.op_lock:
            token = self._busy_start("同期中")
            try:
                n, errors = await self.fern.sync(self._progress)
            finally:
                self._busy_end(token)
        self.log_line(f"[green]✓[/] {n} 件ダウンロードしました" if n else "[green]✓[/] 不足ファイルはありません")
        for e in errors:
            self.log_line(f"[red]✗[/] {e}")

    # ---------------------------------------------------------------- actions

    def _table_focused(self) -> bool:
        return isinstance(self.focused, DataTable)

    def action_focus_prompt(self) -> None:
        self.query_one("#prompt", Input).focus()

    def action_escape(self) -> None:
        sug = self.query_one("#suggest", OptionList)
        if sug.display:
            sug.display = False
            return
        if isinstance(self.focused, Input):
            self.query_one(f"#{self.view}", DataTable).focus()
        elif self.view == "results":
            self.action_show("installed")
        self._update_hints()

    def action_show(self, view: str) -> None:
        self.query_one("#left", ContentSwitcher).current = view
        self.query_one(f"#{view}", DataTable).focus()
        self.show_details()
        self._update_hints()

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_add_selected(self) -> None:
        if self._table_focused() and self.view == "results" and (p := self.selected_result()):
            self.do_install([p])

    def action_remove_selected(self) -> None:
        if self._table_focused() and self.view == "installed" and self._server_selected():
            self.confirm_remove_server()
        elif self._table_focused() and self.view == "installed" and (m := self.selected_mod()):
            self.confirm_remove(m)

    def action_update_selected(self) -> None:
        if self._table_focused() and self.view == "installed" and self._server_selected():
            if self.server_newer:
                self.do_server("update")
            else:
                self.log_line("[dim]サーバー本体は最新です (c で再確認)[/]")
        elif self._table_focused() and self.view == "installed" and (m := self.selected_mod()):
            if m.project_id in self.updates:
                self.do_update([m.project_id])
            else:
                self.log_line(f"[dim]{m.name} は最新です (c で再確認)[/]")

    def action_update_all(self) -> None:
        if self._table_focused():
            self.do_update(None)

    def action_check_updates(self) -> None:
        if self._table_focused():
            self.check_updates()

    def _server_row_only(self, what: str) -> bool:
        """True (after saying so) when the server row is selected for an action meant for mods."""
        if self._table_focused() and self.view == "installed" and self._server_selected():
            self.log_line(f"[dim]サーバー本体は{what}できません[/]")
            return True
        return False

    def action_pin_selected(self) -> None:
        if self._server_row_only("固定"):
            return
        if self._table_focused() and self.view == "installed" and (m := self.selected_mod()) and self.fern:
            self.fern.set_pinned(m.project_id, not m.pinned)
            self.log_line(f"{'📌 固定' if m.pinned else '固定解除'}: {m.name}")
            self.refresh_installed()

    def action_toggle_selected(self) -> None:
        if self._server_row_only("無効化"):
            return
        if self._table_focused() and self.view == "installed" and (m := self.selected_mod()) and self.fern:
            self.fern.toggle(m.project_id)
            self.log_line(f"{'[red]無効[/]' if m.disabled else '[green]有効[/]'}: {m.name}")
            self.refresh_installed()

    def action_versions_selected(self) -> None:
        if not self._table_focused() or self.view != "installed":
            return
        if self._server_selected():
            self.choose_version(SERVER_KEY)
        elif m := self.selected_mod():
            self.choose_version(m.project_id)

    def action_open_selected(self) -> None:
        if not self._table_focused() or not self.fern:
            return
        if self.view == "results" and (p := self.selected_result()):
            self.open_url(p.url)
        elif self.view == "installed" and self._server_selected():
            if home := server_sw.HOMEPAGES.get(self.fern.manifest.server.software):
                self.open_url(home)
        elif (m := self.selected_mod()) and (p := self.fern._projects.get((m.source, m.project_id))):
            self.open_url(p.url)


def run_tui(root: Path) -> None:
    FernApp(root).run()
