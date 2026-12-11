"""Japanese localization of Textual's built-in UI: the command palette (Ctrl+P)
and the key descriptions shown in the help panel."""

from __future__ import annotations

from dataclasses import replace

from rich.align import Align
from rich.text import Text
from textual.binding import Binding
from textual.command import CommandList, CommandPalette
from textual.dom import DOMNode
from textual.widgets.option_list import Option

from fern import i18n

# In English, Textual's own wording is used as is; everything below applies to Japanese only.
JAPANESE = i18n.LANG == "ja"
PALETTE_PLACEHOLDER = "コマンドを検索…" if JAPANESE else "Search for commands…"
THEME_PLACEHOLDER = "テーマを検索…" if JAPANESE else "Search for themes…"
NO_MATCHES = "一致するものがありません" if JAPANESE else "No matches found"

# English binding description / tooltip in Textual -> Japanese.
BINDING_JA: dict[str, str] = {
    # App / Screen
    "Quit": "終了",
    "Quit the app and return to the command prompt.": "アプリを終了してコマンドプロンプトに戻る",
    "Focus Next": "次へフォーカス",
    "Focus Previous": "前へフォーカス",
    "Copy selected text": "選択したテキストをコピー",
    # Input
    "Move cursor left": "カーソルを左へ",
    "Move cursor left and select": "選択しながら左へ",
    "Move cursor left a word": "1 単語左へ",
    "Move cursor left a word and select": "選択しながら 1 単語左へ",
    "Move cursor right or accept the completion suggestion": "カーソルを右へ / 補完候補を確定",
    "Move cursor right and select": "選択しながら右へ",
    "Move cursor right a word": "1 単語右へ",
    "Move cursor right a word and select": "選択しながら 1 単語右へ",
    "Delete character left": "左の文字を削除",
    "Delete character right": "右の文字を削除",
    "Delete left to start of word": "単語の先頭まで削除",
    "Delete right to start of word": "次の単語の先頭まで削除",
    "Delete all to the left": "左側をすべて削除",
    "Delete all to the right": "右側をすべて削除",
    "Select all": "すべて選択",
    "Go to start": "先頭へ",
    "Go to end": "末尾へ",
    "Select line start": "行頭まで選択",
    "Select line end": "行末まで選択",
    "Submit": "確定",
    "Cut selected text": "選択したテキストを切り取り",
    "Paste text from the clipboard": "クリップボードから貼り付け",
    # Scrolling containers
    "Scroll Up": "上へスクロール",
    "Scroll Down": "下へスクロール",
    "Scroll Left": "左へスクロール",
    "Scroll Right": "右へスクロール",
    "Scroll Home": "先頭へスクロール",
    "Scroll End": "末尾へスクロール",
    "Page Up": "前のページ",
    "Page Down": "次のページ",
    "Page Left": "左のページ",
    "Page Right": "右のページ",
    # DataTable / OptionList / Tree
    "Select": "選択",
    "Cursor up": "カーソルを上へ",
    "Cursor down": "カーソルを下へ",
    "Cursor left": "カーソルを左へ",
    "Cursor right": "カーソルを右へ",
    "Cursor Up": "カーソルを上へ",
    "Cursor Down": "カーソルを下へ",
    "Page up": "前のページ",
    "Page down": "次のページ",
    "Top": "先頭へ",
    "Bottom": "末尾へ",
    "Home": "行の先頭へ",
    "End": "行の末尾へ",
    "Up": "上へ",
    "Down": "下へ",
    "First": "最初へ",
    "Last": "最後へ",
    "Toggle": "開閉",
    "Expand or collapse all": "すべて展開 / 折りたたみ",
    "Cursor to parent": "親へ",
    "Cursor to next sibling": "次の兄弟へ",
    "Cursor to previous sibling": "前の兄弟へ",
    "Cursor to next ancestor": "次の祖先へ",
    # Select / Button
    "Show menu": "メニューを開く",
    "Dismiss menu": "メニューを閉じる",
    "Press button": "ボタンを押す",
    # Command palette
    "Exit the command palette": "コマンドパレットを閉じる",
    "Next command": "次のコマンド",
    "Previous command": "前のコマンド",
    "Next page": "次のページ",
    "Previous page": "前のページ",
    "Go to top": "先頭へ",
    "Go to bottom": "末尾へ",
}

# Section headings (BINDING_GROUP_TITLE) in the help panel.
GROUP_TITLE_JA: dict[str, str] = {"Input": "入力欄", "Collapsible": "折りたたみ"}


def _translate(binding: Binding | tuple) -> Binding | tuple:
    if isinstance(binding, Binding):
        new = {}
        if binding.description in BINDING_JA:
            new["description"] = BINDING_JA[binding.description]
        if binding.tooltip in BINDING_JA:
            new["tooltip"] = BINDING_JA[binding.tooltip]
        return replace(binding, **new) if new else binding
    if len(binding) >= 3 and binding[2] in BINDING_JA:
        return (*binding[:2], BINDING_JA[binding[2]], *binding[3:])
    return binding


def localize_bindings() -> None:
    """Translate the descriptions of Textual's built-in key bindings in place.

    Rewrites each loaded widget class's ``BINDINGS`` (and group title) and rebuilds its merged
    bindings, so classes defined afterwards (Fern's own subclasses) inherit
    the Japanese text too. Import the widgets you use before calling this.
    """

    def walk(cls: type[DOMNode]):
        yield cls
        for sub in cls.__subclasses__():
            yield from walk(sub)

    if not JAPANESE:
        return
    classes = list(dict.fromkeys(walk(DOMNode)))
    for cls in classes:
        title = cls.__dict__.get("BINDING_GROUP_TITLE")
        if title in GROUP_TITLE_JA:
            cls.BINDING_GROUP_TITLE = GROUP_TITLE_JA[title]
        bindings = cls.__dict__.get("BINDINGS")
        if bindings:
            bindings[:] = [_translate(b) for b in bindings]
    for cls in classes:
        cls._merged_bindings = cls._merge_bindings()


class JaCommandPalette(CommandPalette):
    """CommandPalette with a Japanese placeholder and "no matches" message.

    Textual hard-codes the "No matches found" text inside
    ``_start_no_matches_countdown``, so this mirrors that (private) method
    with the message swapped. Revisit it when upgrading Textual.
    """

    def __init__(self, *args, placeholder: str = PALETTE_PLACEHOLDER, **kw) -> None:
        super().__init__(*args, placeholder=placeholder, **kw)

    def _start_no_matches_countdown(self, search_value: str) -> None:
        self._stop_no_matches_countdown()

        def _show_no_matches() -> None:
            if search_value:
                self.query_one(CommandList).add_option(
                    Option(
                        Align.center(Text(NO_MATCHES, style="not bold")),
                        disabled=True,
                        id=self._NO_MATCHES,
                    )
                )
                self._list_visible = True
            else:
                self._list_visible = False

        self._no_matches_timer = self.set_timer(self._NO_MATCHES_COUNTDOWN, _show_no_matches)
