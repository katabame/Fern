"""Modal screens: confirmation, environment setup, help."""

from __future__ import annotations

from pathlib import Path

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, OptionList, Select, Static
from textual.widgets.option_list import Option

from fern.core import Plan
from fern.models import LOADERS, SOURCE_SHORT, default_dir, human_size, is_plugin_loader


def plan_renderable(plan: Plan) -> RenderableType:
    t = Table(box=None, pad_edge=False, expand=True, show_header=False)
    t.add_column(width=1)
    t.add_column(ratio=2, no_wrap=True, overflow="ellipsis")
    t.add_column(ratio=3, no_wrap=True, overflow="ellipsis")
    t.add_column(width=2)
    t.add_column(justify="right", width=9)
    for c in plan.changes:
        if c.kind == "install":
            mark = Text("+", "bold green")
        else:
            mark = Text("↓", "bold cyan") if c.downgrade else Text("↑", "bold yellow")
        name = Text(c.project.name, "bold")
        if c.dependency and c.kind == "install":
            name.append("  dep", "dim")
        ver = Text()
        if c.old:
            ver.append(c.old.version, "dim").append(" → ")
        ver.append(c.file.version, "cyan")
        if c.file.release_type != "release":
            ver.append(f" {c.file.release_type}", "magenta")
        if c.pin:
            ver.append("  固定", "dim")
        if not c.file.url:
            ver = Text("手動ダウンロードが必要", "red")
        t.add_row(mark, name, ver, SOURCE_SHORT[c.file.source], human_size(c.file.size))
    parts: list[RenderableType] = [t]
    for p in plan.problems:
        parts.append(Text.assemble(("! ", "yellow"), p))
    return Group(*parts)


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS = [
        Binding("y,enter", "answer(True)", "はい"),
        Binding("n,escape", "answer(False)", "いいえ"),
    ]

    def __init__(self, title: str, body: RenderableType, question: str = "適用しますか?") -> None:
        super().__init__()
        self._title, self._body, self._question = title, body, question

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog", classes="panel") as v:
            v.border_title = self._title
            with VerticalScroll(id="dialog-body"):
                yield Static(self._body)
            yield Label(Text.assemble(self._question + "  ", ("[Y]", "bold green"), "es / ", ("[N]", "bold red"), "o"))

    def action_answer(self, value: bool) -> None:
        self.dismiss(value)


class ChoiceScreen(ModalScreen[str | None]):
    """Like ConfirmScreen, but with several answers, each on its own key. Esc cancels."""

    BINDINGS = [Binding("escape", "pick(None)", "キャンセル")]

    def __init__(self, title: str, body: RenderableType, question: str, choices: list[tuple[str, str, str]]) -> None:
        # choices: (key, label, value)
        super().__init__()
        self._title, self._body, self._question, self._choices = title, body, question, choices
        for key, _label, value in choices:
            self._bindings.bind(key, f"pick({value!r})", show=False)

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog", classes="panel") as v:
            v.border_title = self._title
            with VerticalScroll(id="dialog-body"):
                yield Static(self._body)
            line = Text(self._question + "\n")
            for key, label, _ in self._choices:
                line.append(f"[{key}]", "bold #7aa2f7").append(f" {label}   ")
            line.append("[Esc]", "bold red").append(" キャンセル")
            yield Label(line)

    def action_pick(self, value: str | None) -> None:
        self.dismiss(value)


class VersionScreen(ModalScreen[int | None]):
    """Pick one version from a list (newest first). Returns its index, or None."""

    BINDINGS = [Binding("escape,q", "pick_none", "キャンセル")]

    def __init__(self, title: str, rows: list[tuple[str, str, str, bool]]) -> None:
        # rows: (version, release type, published date, is current)
        super().__init__()
        self._title, self._rows = title, rows

    def compose(self) -> ComposeResult:
        width = max((len(v) for v, *_ in self._rows), default=10)
        options = []
        for i, (version, kind, date, current) in enumerate(self._rows):
            line = Text(version.ljust(width + 2), "bold" if current else "")
            line.append(("" if kind == "release" else kind).ljust(8), "magenta")
            line.append(date[:10].ljust(12), "dim")
            if current:
                line.append("← 現在", "green")
            options.append(Option(line, id=str(i)))
        with Vertical(id="dialog", classes="panel versions") as v:
            v.border_title = self._title
            v.border_subtitle = f"{len(self._rows)} 件 · Enter で選択 · Esc で閉じる"
            yield OptionList(*options, id="version-list")

    def on_mount(self) -> None:
        ol = self.query_one(OptionList)
        ol.highlighted = next((i for i, r in enumerate(self._rows) if r[3]), 0)
        ol.focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(int(event.option.id or 0))

    def action_pick_none(self) -> None:
        self.dismiss(None)


class InitScreen(ModalScreen[dict | None]):
    """First-run setup when the directory has no fern.toml."""

    BINDINGS = [Binding("escape", "cancel", "キャンセル")]

    def __init__(self, root: Path, versions: list[str]) -> None:
        super().__init__()
        self.root, self.versions = root, versions

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog", classes="panel init") as v:
            v.border_title = "🌿 新しい環境"
            yield Static(Text.assemble(("場所  ", "dim"), str(self.root)), id="init-path")
            yield Label("名前")
            yield Input(self.root.name, id="init-name")
            yield Label("Minecraft バージョン")
            yield Select(
                [(v, v) for v in self.versions] or [("1.21.1", "1.21.1")],
                value=self.versions[0] if self.versions else "1.21.1",
                allow_blank=False,
                id="init-mc",
            )
            yield Label("Mod ローダー / サーバー (プラグイン)")
            yield Select(
                [(f"{l}  (プラグイン)" if is_plugin_loader(l) else l, l) for l in LOADERS],
                value="fabric",
                allow_blank=False,
                id="init-loader",
            )
            yield Label("用途", id="init-side-label")
            yield Select(
                [("指定なし (クライアント / サーバー両用)", "none"),
                 ("クライアント (サーバー専用 Mod を除外)", "client"),
                 ("サーバー (クライアント専用 Mod を除外)", "server")],
                value="none",
                allow_blank=False,
                id="init-side",
            )
            yield Label("jar を置くフォルダ")
            yield Input("mods", id="init-mods")
            with Horizontal(id="init-buttons"):
                yield Button("作成", variant="success", id="init-ok")
                yield Button("終了", id="init-cancel")

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id != "init-loader":
            return
        # follow the loader unless the user typed their own folder
        mods = self.query_one("#init-mods", Input)
        if mods.value.strip() in ("", "mods", "plugins"):
            mods.value = default_dir(str(event.value))
        # plugin environments are always servers
        plugin = is_plugin_loader(str(event.value))
        self.query_one("#init-side", Select).display = not plugin
        self.query_one("#init-side-label").display = not plugin

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "init-cancel":
            self.dismiss(None)
            return
        self.dismiss(
            {
                "name": self.query_one("#init-name", Input).value.strip() or self.root.name,
                "minecraft": str(self.query_one("#init-mc", Select).value),
                "loader": str(self.query_one("#init-loader", Select).value),
                "mods_dir": self.query_one("#init-mods", Input).value.strip() or None,
                "side": None if (side := str(self.query_one("#init-side", Select).value)) == "none" else side,
            }
        )

    def action_cancel(self) -> None:
        self.dismiss(None)


HELP_SECTIONS: list[tuple[str, list[tuple[str, str]]]] = [
    ("プロンプト", [
        ("テキスト + Enter", "検索 (Modrinth → CurseForge / Hangar)"),
        ("/", "コマンド一覧 (Tab で補完, ↑↓ で選択)"),
        ("↑ / ↓", "入力履歴"),
    ]),
    ("コマンド", [
        ("/add <mod>", "追加 (slug / 名前 / URL / mr:x / cf:x / hg:x, 依存も自動追加)"),
        ("/remove <mod>", "Mod を削除"),
        ("/update [mod]", "更新 (引数なしで全て)"),
        ("/check", "更新を確認"),
        ("/pin /unpin <mod>", "バージョン固定 / 解除"),
        ("/toggle <mod>", "有効 / 無効 (.disabled)"),
        ("/migrate <ver> [loader]", "Minecraft バージョン / ローダーを切り替え (Mod も入れ替え)"),
        ("/scan", "mods / plugins フォルダの未登録 jar を識別して取り込む"),
        ("/sync", "fern.toml にあって手元にない jar を取得"),
        ("/cf-key <KEY>", "CurseForge API キーを設定"),
        ("/prerelease on|off", "beta / alpha を許可"),
        ("/side client|server|none", "Mod 環境の用途 (合わない Mod を除外)"),
        ("/server [install|update]", "サーバー本体 (Paper / Fabric / Forge など) の状態・導入・更新"),
        ("/versions <mod|server>", "バージョン一覧から選んで切り替え (一覧では v)"),
        ("/self-update", "Fern 本体を最新版に更新 (単体バイナリ)"),
        ("/clear /help /quit", ""),
    ]),
    ("一覧でのキー", [
        ("Enter / a", "検索結果を追加"),
        ("d / Del", "削除"),
        ("u / U", "選択中を更新 / すべて更新"),
        ("c", "更新を確認"),
        ("p", "固定の切り替え"),
        ("v", "バージョンを選んで切り替え (ダウングレード)"),
        ("Space", "有効 / 無効"),
        ("o", "ブラウザで開く"),
        ("1 / 2", "インストール済み / 検索結果"),
        ("Tab", "パネル移動"),
        ("i または /", "プロンプトへ"),
        ("Esc", "一覧へ戻る"),
        ("q", "終了"),
    ]),
]


def help_renderable() -> RenderableType:
    t = Table.grid(padding=(0, 2))
    t.add_column(style="bold #7aa2f7", no_wrap=True)
    t.add_column()
    for i, (title, rows) in enumerate(HELP_SECTIONS):
        if i:
            t.add_row("", "")
        t.add_row(Text(title, "bold #ff9e64"), "")
        for key, desc in rows:
            t.add_row(key, desc)
    return t


class HelpScreen(ModalScreen[None]):
    BINDINGS = [Binding("escape,q,question_mark", "app.pop_screen", "閉じる")]

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="dialog", classes="panel help") as v:
            v.border_title = "? help"
            v.border_subtitle = "esc で閉じる"
            yield Static(help_renderable())
