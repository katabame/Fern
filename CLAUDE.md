# CLAUDE.md

Fern は Minecraft の Mod・プラグイン・サーバー本体を管理するツールです。TUI（Textual）と CLI があり、Python 3.15 以上で書かれ、uv で管理しています。公開リポジトリは `katabame/Fern` です。

## コマンド

```sh
uv sync                                    # 依存関係（dev グループ込み）
uv run pytest -q                           # テスト（CI は 3.15）
uv run fern                                # TUI（-C DIR で環境フォルダを指定）
uv run fern <command>                      # CLI（list / search / add / update / changelog / why / undo / versions / switch / migrate / side / server / import / export / self-update / config …）
uv run --group build pyinstaller --noconfirm --clean fern.spec   # 単体バイナリ → dist/fern
```

## 構成

- `src/fern/core.py`: `Fern` クラス。検索・解決・導入・更新・移行・同期・サーバー本体の管理といった処理の中心です。CLI と TUI の両方がここを呼びます。バージョンを選んだ切り替え（ダウングレード）は `mod_versions()` / `plan_switch()`（切り替え後に固定）と `server_builds()` / `server_build()` です。プロジェクトの URL（Modrinth・CurseForge・Hangar）は `_URL_PATTERNS` / `_match_url()` で判定します。`resolve()`（`add` など）も `search()` もこれを使い、`search()` は URL を受け取るとそのプロジェクトを直接引いて 1 件だけ返します。
  - 環境を変えるメソッド（`execute` / `migrate` / `install_server` / `remove` / `toggle` / `scan` / `import_mrpack` など）には `@recorded` を付けます。実行前の状態を `history.py` が記録し、`fern undo` で戻せるようにするためです。入れ子の呼び出し（`migrate` → `execute`）は外側の 1 回分にまとめ、`fern.toml` が変わらなかった記録は捨てます。新しく環境を変えるメソッドを足すときも付けてください。
  - リソースパック・シェーダー・データパックは `InstalledMod.kind` / `Project.kind` で区別します（`None` は Mod かプラグイン）。ファイルの場所は `mods_path` ではなく `Manifest.dir_for(kind)` / `path_of(mod)` で求め、ファイル一覧を問い合わせるローダーは `_files_loader(kind)` で決めます（`KIND_FILE_LOADER`、`compatible_loaders("shader")`）。データパックは Modrinth では `mod` のプロジェクトとして公開されているため、種類はプロジェクトからは決まりません。導入済みのものは `mod.kind` を、追加時は `-t datapack` か URL を使います。
  - 通信の並列化: `plan_install()` は指定された Mod を並列で特定し、計画は指定順に組み立てます。`_expand_dependencies()` は依存を階層ごとに並列で問い合わせますが、何を足すかの判定は順番に行います（どのリクエストが先に終わっても同じ計画にするため）。`project()` は同じプロジェクトへの同時の問い合わせを `_project_lookups` で 1 回にまとめます。ファイル一覧は `_list_files()` で数分間保持し、`changelog` / `mod_versions` は直前の更新確認の結果を使います（更新確認そのものは毎回問い合わせます）。同時数は API が 8（`_sem`）、ダウンロードが 4 です。ダウンロードを 8 にすると回線の帯域で頭打ちになり、かえって遅くなりました（v0.6.1 で計測）。
- `src/fern/manifest.py`: `fern.toml` の読み書きを担います（`Manifest`、`InstalledMod`、`ServerInstall`）。`[server]` は `[[mods]]` より前に書き出します。
- `src/fern/models.py`: ローダーの一覧（`MOD_LOADERS` / `PLUGIN_LOADERS`）、`side`、ソースの略号（MR / CF / HG）を定義しています。
- `src/fern/sources/`: Modrinth・CurseForge・Hangar のクライアントです。`compatible_loaders` はローダー間の互換関係（quilt→fabric、purpur→paper など）を表します。
- `src/fern/server.py`: サーバー本体のリゾルバと、起動（`start_args()` / `run_foreground()` / EULA の確認）です。`run_foreground()` はサーバーの起動後に SIGINT を無視します。Ctrl+C はサーバーにも届き、サーバーが自分でワールドを保存して止まるためです（起動前から無視すると、JVM が SIGINT を無視したまま起動してしまいます）。リゾルバは Paper / Folia / Velocity / Waterfall（Fill v3）、Purpur、Fabric、Quilt、Forge、NeoForge、Sponge、BungeeCord に対応しています。最新版は `latest()`、ダウングレード用のビルド一覧は `builds()` が返し、選んだビルドのハッシュは `complete()` で補います。インストーラー型（Forge / NeoForge）は Java でインストーラーを実行します。Spigot と Bukkit は jar が配布されていないので管理対象外です。
- `src/fern/selfupdate.py`: GitHub Releases から Fern 自体を更新します。置き換えるのは PyInstaller の単体バイナリ（`sys.frozen`）だけで、検証には SHA-256 を使います。新しい版の確認（`check()`）はキャッシュせず、TUI の起動のたびに GitHub に問い合わせます。認証なしの GitHub API は IP アドレスごとに 1 時間 60 回までですが、起動 1 回につき 1 回なら収まります。起動時の確認が失敗しても何も表示しません。
- `src/fern/history.py`: `fern undo` のための記録です（`.fern/history/<時刻>/`。`fern.toml` と、管理しているファイルを保存し、最新 20 件を残します）。ダウンロードしたファイル（Mod・パック・サーバーの jar）は書き換えずに置き換えるため、ハードリンクで保存します。インストーラーが書き換えうるサーバーの他のファイル（`run.sh` など）だけはコピーします。`undo` は確認で見せた記録だけを戻し（`expected`）、置き換えるファイルは消さずに `.fern/backups/` へ退避します。
- `src/fern/mrpack.py`: Modrinth のモッドパック（.mrpack）の取り込み（ダウンロード・`overrides/` のコピーをしてから `scan` で登録）と書き出しです。パス中の `..` などは `_safe()` で拒否し、`fern.toml` と `.fern/` への書き込みは `_target()` で拒否します。上書きするファイルは `.fern/backups/<時刻>-import` へ退避します。
- `src/fern/views.py`: CLI と TUI で同じ内容を出す表示（`why` / `changelog` / `undo` など）。Rich markup の行か renderable を返します。
- `src/fern/cli.py`: argparse による CLI と、Rich による表示です。
- `src/fern/tui/`: `app.py`（本体）、`screens.py`（ダイアログ・バージョン選択・ヘルプ）、`i18n.py`（Textual 自体の英語表示の日本語化）、`app.tcss` です。
- `src/fern/i18n.py`: 表示言語の決定と `tr()`。英訳は `src/fern/locale/en.py` にあり、キーは日本語の原文です。
- `src/fern/config.py`: ユーザー設定 `~/.config/fern/config.toml`（`XDG_CONFIG_HOME`）と、キャッシュ `~/.cache/fern`（`XDG_CACHE_HOME`）を扱います。
- `src/fern/settings.py`: 設定を名前で読み書きする処理（`curseforge-key` / `prerelease` / `auto-update` / `language` / `server-memory`）。CLI の `fern config` と TUI の `/config` が共有します。設定項目を増やすときは `Config` とここの両方に追加します。

## 規約

- **UI の文言とエラーメッセージは日本語と英語の 2 言語**です。文言は日本語で書いて `tr()`（`fern.i18n`）で包み、英訳を `src/fern/locale/en.py` に追加します。値は `tr("{name} は最新です", name=m.name)` のように名前付きの置換で渡し、日本語の語順で断片をつなげないでください（英訳できなくなります）。`tests/test_i18n.py` が訳の抜け・余り・置換名の不一致を検出します。コードとコメントとコミットメッセージは英語で書きます。
- 言語は `fern.i18n` の import 時に決まります（`FERN_LANG` → config の `language` → OS ロケール）。テストは `tests/conftest.py` で日本語に固定しています。Textual 自体の英語表示を日本語にする処理（`tui/i18n.py`）は日本語のときだけ働きます。
- Rich markup では、`[` の後に英小文字が続くとタグとして解釈されます。文字としての角括弧は `\\[` とエスケープします（例: `/server \\[install|update]`）。
- Rich の Table で列が潰れないよう、幅を固定した列と `ratio` を組み合わせます。表のセルには改行を入れません。
- 3.15 の記法を使っています（`lazy import`、括弧なしの `except A, B:`（`as e` を付けるときは括弧が必要）、内包表記での展開 `[*g for g in groups]`、`from __future__ import annotations` なしの型注釈）。CLI の起動を軽くするため、`cli.py` では一部のコマンドでしか使わないモジュールを関数内ではなく先頭の `lazy import` で読みます。PyInstaller は `lazy import` のモジュールも検出してバイナリに含めます（v0.6.0 で確認）。
- 外部 API の失敗は `SourceError` として送出し、CLI と TUI の側で表示します。
- ダウンロードしたものは必ずハッシュで検証します（`_download(url, dest, sha1=…, sha256=…, md5=…)`）。ファイルを置き換える処理は、事前に `.fern/backups/` へ退避し、失敗したら元に戻します。
- TUI で時間のかかる処理は `@work` の worker で実行し、確認ダイアログには `push_screen_wait(ConfirmScreen(...))` を使います。
- TUI のプロンプト（`PromptInput`）は `select_on_focus=False` にしています。Textual の Input は既定でフォーカス時に全選択するため、一覧で `/` を押してプロンプトに `/` を入れた直後の入力で、`/` が上書きされてしまいます。
- プラグイン環境では、表示上の単位を「mods」ではなく「plugins」にします（`content_label` と `_unit`）。
- CLI・TUI・README の 3 か所は揃えます。コマンドを追加したら、TUI の `/` コマンド（`app.py` の `COMMANDS`）、`screens.py` のヘルプ、README も更新します。CLI と TUI で同じ処理が要るときは、`settings.py` のように共有のモジュールにまとめます。
- **README は日本語版（`README.md`）と英語版（`README.en.md`）の 2 つあります。どちらかを変えるときは、必ず同じ変更をもう一方にも加えます。** 見出し・節の順序・コード例は両者で揃え、節へのリンク（`#...`）はそれぞれの言語の見出しに合わせます。画面上の表記を引用するときは、それぞれの言語の UI の表記（英語版なら `locale/en.py` の訳）を使います。

## テスト

- テストは HTTP を `httpx.MockTransport` で差し替えます。実際の API には接続しません。
- 文言を追加・変更・削除したら `uv run pytest -q tests/test_i18n.py` を実行し、指摘された訳を `locale/en.py` に足すか消します。
- 手元で動作を確かめるときは、`XDG_CONFIG_HOME` と `XDG_CACHE_HOME` を一時フォルダに向けます。ユーザーの `config.toml` を書き換えないためです。
- 速さを測るときは、`make_client()` の `event_hooks["request"]` でリクエスト数を数えながら、実際の API に対して時間を計ります。テストのモックは待ち時間なしで返るので、並列化の効果や同時実行の問題が見えません。同時実行に関わる変更のテストは、対策を外すと失敗することを確かめます。
- TUI は `app.run_test()` を使い、画面を表示せずに確かめられます。`FernApp(root)` には、`[environment]`（`minecraft` と `loader`）を書いた `fern.toml` のあるフォルダを渡します。

## リリース

1. 変更をコミットします。未リリースの変更は `git log --oneline $(git describe --tags --abbrev=0)..HEAD` で確認できます。
2. `pyproject.toml` と `src/fern/__init__.py` の `__version__` を上げ、`uv lock` を実行して「Bump version to X.Y.Z」としてコミットします。機能追加はマイナー、修正だけならパッチを上げます。
3. `main` を push してから、`vX.Y.Z` の注釈付きタグを push します。
4. `.github/workflows/build.yml` が Linux・macOS・Windows のバイナリをビルドし、GitHub Release を作成します（ノートは `--generate-notes` の自動生成）。
5. リリースができたら `gh release edit vX.Y.Z --notes-file <file>` でノートを差し替えます。README と同じく**日英併記**にし、利用者の操作や表示が変わる点を冒頭に書きます（例: v0.5.0 では、既定の表示言語が OS のロケールに従うようになり、日本語以外のロケールでは英語表示になった。v0.6.0 では、ソースから使うのに Python 3.15 以上が必要になった）。変わる点がなければ冒頭の注意書きは省き、「操作や表示に変更はありません」と一文添えます（v0.6.1）。続けて新機能・修正・更新方法（`fern self-update`）と Full Changelog のリンクを載せます。
6. `gh release download vX.Y.Z -p fern-linux-x86_64` で取得したバイナリの `--version` を確かめます。前の版のバイナリから `fern self-update -y` で更新できることも確かめます（`XDG_CONFIG_HOME` / `XDG_CACHE_HOME` は一時フォルダに向けます）。

- macOS のジョブは、GitHub 側でランナーが割り当てられないまま 15 分ほどで取り消されることがあります（ログは空で、コードの問題ではありません）。その場合は `gh run rerun <run-id> --failed` で失敗したジョブだけを再実行すれば、続けてリリースが作られます。
- `fern/__init__.py` の `main()` は、Windows の cp1252 対策として stdout と stderr を UTF-8 にしています。この処理は消さないでください。
- コミットと push は、ユーザーに頼まれたときだけ行います。
