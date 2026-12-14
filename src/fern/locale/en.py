"""English messages, keyed by the Japanese text in the source (see fern.i18n)."""

EN: dict[str, str] = {
    '{MANIFEST_NAME} が見つかりません。`fern init` で環境を作成してください。':
        '{MANIFEST_NAME} not found. Create a setup with `fern init`.',
    'バージョン':
        'Version',
    'サイズ':
        'Size',
    '[red]手動ダウンロードが必要[/]':
        '[red]manual download required[/]',
    '{note} 固定します':
        '{note} will be pinned',
    '[dim]変更はありません[/]':
        '[dim]Nothing to change[/]',
    '{n} 件 ({human_size}) を適用しますか?':
        'Apply {n} change(s) ({human_size})?',
    '[yellow]![/] {name}: 作者が外部ダウンロードを許可していません → {url}':
        "[yellow]![/] {name}: the author doesn't allow third-party downloads → {url}",
    '無効化':
        'Disable',
    '削除':
        'Remove',
    'そのまま残す':
        'Leave as is',
    '[dim]= そのまま使える{label}: {items}[/]':
        '[dim]= {label} usable as is: {items}[/]',
    '[yellow]↑[/] サーバー本体: [dim]{software} {version}[/] → {software2} {version2}':
        '[yellow]↑[/] Server software: [dim]{software} {version}[/] → {software2} {version2}',
    '[red]✗[/] {minecraft} / {loader} 用のファイルがない{label} ([bold]{UNAVAILABLE_LABEL}[/]):':
        '[red]✗[/] {label} with no file for {minecraft} / {loader} ([bold]{UNAVAILABLE_LABEL}[/]):',
    '種別':
        'Type',
    '公開日':
        'Published',
    '[green]← 現在[/]':
        '[green]← current[/]',
    '{what}を引数で指定してください':
        'Give the {what} as an argument',
    '{what}の番号 (0 で中止)':
        '{what} number (0 to cancel)',
    '{name}: {mc} / {loader} 用のファイルがありません':
        '{name}: no files for {mc} / {loader}',
    '[dim]📌 {name} を固定しました (`fern unpin {slug}` で解除すると update の対象に戻ります)[/]':
        '[dim]📌 Pinned {name} (`fern unpin {slug}` lets `update` manage it again)[/]',
    'サーバー本体は管理されていません [dim](`fern server install` で導入)[/]':
        "The server software isn't managed [dim](install it with `fern server install`)[/]",
    '[yellow]↑[/] 更新があります: {server_line}  [dim](`fern server update`)[/]':
        '[yellow]↑[/] Update available: {server_line}  [dim](`fern server update`)[/]',
    '[green]✓[/] 最新です':
        '[green]✓[/] Up to date',
    '{loader} に {mc} 用のビルドがありません':
        '{loader} has no builds for {mc}',
    'ビルド':
        'Build',
    '[green]✓[/] 既に {server_line} です':
        '[green]✓[/] Already on {server_line}',
    'このビルドに切り替えますか?':
        'Switch to this build?',
    '[green]✓[/] {server_line} に切り替えました':
        '[green]✓[/] Switched to {server_line}',
    'サーバー本体は管理されていません':
        "The server software isn't managed",
    '{software} {version} を管理対象から外しますか? (ファイルはバックアップへ移動)':
        'Stop managing {software} {version}? (its files go to a backup folder)',
    '[green]✓[/] 管理対象から外しました [dim](元のファイル: {backup})[/]':
        '[green]✓[/] No longer managed [dim](original files: {backup})[/]',
    '既に {software} {version} が入っています (`fern server update` で更新)':
        '{software} {version} is already installed (update it with `fern server update`)',
    'サーバー本体は管理されていません (`fern server install` で導入)':
        "The server software isn't managed (install it with `fern server install`)",
    '[green]✓[/] {server_line} は最新です':
        '[green]✓[/] {server_line} is up to date',
    '{loader} に {mc} 用のサーバー本体がありません':
        '{loader} has no server software for {mc}',
    '[dim]インストーラーを Java で実行します (ライブラリのダウンロードに数分かかることがあります)[/]':
        '[dim]The installer runs with Java (downloading libraries can take a few minutes)[/]',
    '導入しますか?':
        'Install?',
    '更新しますか?':
        'Update?',
    '[green]✓[/] {server_line} を導入しました':
        '[green]✓[/] Installed {server_line}',
    '起動: [cyan]{launch}[/]':
        'Start with: [cyan]{launch}[/]',
    '[green]✓[/] Fern {version__} は最新です':
        '[green]✓[/] Fern {version__} is up to date',
    '{executable} を更新しますか?':
        'Update {executable}?',
    '[green]✓[/] Fern {version} に更新しました [dim]({path})[/]':
        '[green]✓[/] Updated to Fern {version} [dim]({path})[/]',
    '[dim]Minecraft バージョン未指定のため最新の {mc} を使用します[/]':
        '[dim]No Minecraft version given, using the latest: {mc}[/]',
    '[green]✓[/] {path} を作成しました ({minecraft} / {loader}{side})':
        '[green]✓[/] Created {path} ({minecraft} / {loader}{side})',
    '[dim]既存の{content_label}がある場合は `fern scan` で取り込めます ({mods_dir}/)[/]':
        '[dim]Import existing {content_label} files with `fern scan` ({mods_dir}/)[/]',
    'language は ja / en / auto のいずれかです':
        'language must be one of ja / en / auto',
    '[green]✓[/] {save} に保存しました':
        '[green]✓[/] Saved to {save}',
    'curseforge-key = {x}':
        'curseforge-key = {x}',
    '[dim]未設定[/]':
        '[dim]not set[/]',
    'auto-update    = {auto_update}  [dim](単体バイナリのみ: TUI 起動時に Fern を自動更新)[/]':
        'auto-update    = {auto_update}  [dim](standalone binary only: update Fern when the TUI starts)[/]',
    'auto (OS に合わせる: {lang})':
        'auto (follows the OS: {lang})',
    '[dim]環境変数 FERN_LANG={value} が優先されます[/]':
        '[dim]The FERN_LANG={value} environment variable takes precedence[/]',
    '[dim]{n} 件[/]':
        '[dim]{n} item(s)[/]',
    '概要':
        'Summary',
    '[green]✓[/] すべて最新です':
        '[green]✓[/] Everything is up to date',
    '{n} 件を入れ替えて環境を切り替えますか?':
        'Replace {n} file(s) and switch the setup?',
    '[yellow]![/] 失敗したため元の状態に戻しました。環境は切り替わっていません':
        '[yellow]![/] Something failed, so everything was put back. The setup was not switched',
    '[dim]○ {name} を無効化しました[/]':
        '[dim]○ Disabled {name}[/]',
    '[green]✓[/] {minecraft} / {loader} に切り替えました':
        '[green]✓[/] Switched to {minecraft} / {loader}',
    '[dim]元の jar と fern.toml: {backup}[/]':
        '[dim]Original jars and fern.toml: {backup}[/]',
    '[yellow]![/] {name} は {items} に必要とされています':
        '[yellow]![/] {name} is required by {items}',
    "[yellow]![/] '{k}' はインストールされていません":
        "[yellow]![/] '{k}' is not installed",
    '不要になった依存 Mod ({names}) も削除しますか?':
        'Also remove the dependencies nothing needs any more ({names})?',
    '{x} {name}':
        '{x} {name}',
    '[red]無効[/]':
        '[red]disabled[/]',
    '[green]有効[/]':
        '[green]enabled[/]',
    '[green]✓[/] 用途を {side} にしました':
        '[green]✓[/] Side set to {side}',
    '[yellow]![/] {name} は{why}です [dim](`fern remove {slug}` で削除)[/]':
        '[yellow]![/] {name} is {why} [dim](remove it with `fern remove {slug}`)[/]',
    '[yellow]?[/] {u} [dim](不明なファイル)[/]':
        '[yellow]?[/] {u} [dim](unknown file)[/]',
    '[red]![/] {filename} が見つかりません [dim](`fern sync` で再取得)[/]':
        '[red]![/] {filename} is missing [dim](fetch it again with `fern sync`)[/]',
    '[yellow]![/] {name} は{why}です [dim]({SIDE_LABEL}環境では不要)[/]':
        '[yellow]![/] {name} is {why} [dim](not needed in a {SIDE_LABEL} setup)[/]',
    '[green]✓[/] フォルダとマニフェストは一致しています':
        '[green]✓[/] The folder and the manifest match',
    '[green]✓[/] {n} 件ダウンロードしました':
        '[green]✓[/] Downloaded {n} file(s)',
    '[green]✓[/] 不足ファイルはありません':
        '[green]✓[/] No files are missing',
    'Minecraft Mod / サーバープラグイン環境マネージャ (Modrinth / CurseForge / Hangar)':
        'Minecraft mod / server plugin manager (Modrinth / CurseForge / Hangar)',
    'Mod ローダー: {items}\nサーバー (プラグイン): {items2}':
        'Mod loaders: {items}\nServers (plugins): {items2}',
    '環境ディレクトリ (既定: カレント)':
        'Setup directory (default: current)',
    'この場所に環境 (fern.toml) を作成':
        'Create a setup (fern.toml) here',
    'Minecraft バージョン (既定: 最新リリース)':
        'Minecraft version (default: latest release)',
    'Mod ローダー、またはプラグイン用のサーバー (paper / velocity など)':
        'Mod loader, or a server for plugins (paper / velocity, …)',
    'jar を置くフォルダ (既定: mods、サーバーなら plugins)':
        'Folder for the jars (default: mods, or plugins for servers)',
    'Mod 環境の用途。server ならクライアント専用 Mod を除外':
        'Side of a mod setup; server leaves out client-only mods',
    'TUI を起動 (既定)':
        'Start the TUI (default)',
    'インストール済み Mod の一覧':
        'List installed mods',
    'Mod を検索 (Modrinth → CurseForge)':
        'Search for mods (Modrinth → CurseForge)',
    'Mod を追加 (slug / 名前 / URL / mr:slug / cf:slug)':
        'Add mods (slug / name / URL / mr:slug / cf:slug)',
    'Mod を削除':
        'Remove mods',
    'Mod を更新':
        'Update mods',
    '確認のみ':
        'Only check',
    'バージョンを固定':
        'Pin the version',
    '固定を解除':
        'Unpin',
    '有効/無効を切り替え':
        'Enable / disable',
    'Mod の公開バージョン一覧 (この環境で使えるもの)':
        "List a mod's published versions (those usable in this setup)",
    'Mod を指定バージョンに切り替え (ダウングレード)。省略時は一覧から選択':
        'Switch a mod to a given version (downgrade); without one, pick from the list',
    'バージョン名またはバージョン ID':
        'Version name or version ID',
    '切り替え後に固定しない':
        "Don't pin after switching",
    'Minecraft バージョン / ローダーを切り替え (Mod も入れ替え)':
        'Switch the Minecraft version / loader (mods are swapped too)',
    '切り替え先の Minecraft バージョン':
        'Target Minecraft version',
    'ローダーも切り替える':
        'Switch the loader too',
    '切り替え先に対応ファイルがない Mod の扱い (既定: disable)':
        'What to do with mods that have no file for the target (default: disable)',
    'Mod 環境の用途 (client / server / none) を表示・変更':
        'Show or change the side of a mod setup (client / server / none)',
    'サーバー本体 (Paper / Fabric / Forge など) の状態・導入・更新':
        'Server software (Paper / Fabric / Forge, …): status, install, update',
    'switch: 切り替え先のビルド (省略時は一覧から選択)':
        'switch: the build to switch to (pick from the list if omitted)',
    'mods / plugins フォルダ内の未登録 jar を識別して取り込む':
        'Identify and import unregistered jars in the mods / plugins folder',
    'fern.toml にあって手元にないファイルをダウンロード':
        'Download files listed in fern.toml but missing locally',
    'Fern 本体を最新版に更新':
        'Update Fern itself to the latest release',
    '確認だけして更新しない':
        "Only check, don't update",
    '設定の表示・変更':
        'Show or change settings',
    '{path} は既に存在します':
        '{path} already exists',
    'side は {items} のいずれかです':
        'side must be one of {items}',
    'プラグイン環境では CurseForge は使えません':
        "CurseForge isn't used in plugin setups",
    'Hangar は paper / purpur / velocity / waterfall の環境でのみ使えます':
        'Hangar is only available in paper / purpur / velocity / waterfall setups',
    'CurseForge API キーが未設定です':
        'No CurseForge API key is set',
    '{ref} が見つかりません':
        '{ref} not found',
    "'{ref}' に一致する{label}が見つかりません":
        "No {label} matches '{ref}'",
    '{name} は既にインストールされています':
        '{name} is already installed',
    '{name} は{why}のため、{SIDE_LABEL}環境には入れません':
        "{name} is {why}, so it can't go in a {SIDE_LABEL} setup",
    '{name}: {mc} / {loader} 対応のファイルがありません':
        '{name}: no file for {mc} / {loader}',
    '{name} の依存 {project_id} が見つかりません':
        '{name}: dependency {project_id} not found',
    '{name} の依存 {name2} は{why}のため入れません':
        "{name}: dependency {name2} is {why}, so it isn't installed",
    '{name} の依存 {name2} に {mc} / {ld} 対応ファイルがありません':
        '{name}: dependency {name2} has no file for {mc} / {ld}',
    '{name} の依存':
        'dependency of {name}',
    "'{k}' はインストールされていません":
        "'{k}' is not installed",
    '{name}: プロジェクトが見つかりません':
        '{name}: project not found',
    "{name} に {mc} / {loader} 用の '{version}' はありません":
        "{name} has no '{version}' for {mc} / {loader}",
    '{name} は既に {version} です':
        '{name} is already {version}',
    'ダウンロード失敗 (HTTP {status_code})':
        'Download failed (HTTP {status_code})',
    'ダウンロード失敗: {e}':
        'Download failed: {e}',
    'ハッシュが一致しません':
        'Hash mismatch',
    '既に {minecraft} / {loader} です':
        'Already {minecraft} / {loader}',
    '{loader} ({label}) から {loader2} ({content_label}) には切り替えられません。別の環境を作成してください':
        "Can't switch from {loader} ({label}) to {loader2} ({content_label}). Create a separate setup",
    'Minecraft {minecraft} は存在しないバージョンです':
        "Minecraft {minecraft} doesn't exist",
    '{name} は固定されていますが、{minecraft} 用に {version} へ変更します':
        '{name} is pinned, but changes to {version} for {minecraft}',
    'サーバー本体: {e}':
        'Server software: {e}',
    'サーバー本体 {loader} に {minecraft} 用のビルドがないため切り替えられません':
        "Can't switch: the server software {loader} has no build for {minecraft}",
    '{name} が必要とする {name2} は {minecraft} / {loader} にありません':
        "{name2}, needed by {name}, isn't available for {minecraft} / {loader}",
    'unavailable は {items} のいずれかです':
        'unavailable must be one of {items}',
    'サーバー本体 {loader} に {minecraft} 用のビルドがありません':
        'The server software {loader} has no build for {minecraft}',
    '{name}: 作者が外部ダウンロードを許可していません → {url}':
        "{name}: the author doesn't allow third-party downloads → {url}",
    '用途がクライアントの環境ではサーバー本体を管理できません (`fern side server` で変更)':
        "Server software can't be managed in a client setup (change it with `fern side server`)",
    "{loader} {mc} にビルド '{build}' はありません":
        "{loader} {mc} has no build '{build}'",
    '{software} のインストーラーの実行に Java が必要です (PATH か JAVA_HOME に設定してください)':
        'Running the {software} installer needs Java (put it on PATH or set JAVA_HOME)',
    'サーバー本体 ({software} {version}) の導入に失敗しました: {e}':
        'Installing the server software ({software} {version}) failed: {e}',
    '↓ {software} {version} のインストーラー':
        '↓ {software} {version} installer',
    '⚙ {software} {version} をインストール中 (数分かかることがあります)…':
        '⚙ Installing {software} {version} (this can take a few minutes)…',
    'プラグイン環境は常にサーバー用です':
        'Plugin setups are always for servers',
    "'{key}' はインストールされていません":
        "'{key}' is not installed",
    '{n} 個の未登録ファイルを照合中 (Modrinth)…':
        'Matching {n} unregistered file(s) (Modrinth)…',
    '{n} 個を CurseForge で照合中…':
        'Matching {n} file(s) on CurseForge…',
    '{n} 個を Hangar で照合中…':
        'Matching {n} file(s) on Hangar…',
    '{name}: 配布元が直接ダウンロードを許可していません。手動で {filename} を配置してください':
        "{name}: direct downloads aren't allowed by the publisher. Put {filename} in place by hand",
    '{path} が見つかりません。`fern init` で作成してください。':
        '{path} not found. Create one with `fern init`.',
    '{path} の読み込みに失敗しました: {e}':
        'Failed to read {path}: {e}',
    '{path}: [environment] に {args} がありません':
        '{path}: [environment] is missing {args}',
    'プラグイン':
        'Plugin',
    'クライアント':
        'client',
    'サーバー':
        'server',
    'クライアント用':
        'client',
    'サーバー用':
        'server',
    '指定なし (クライアント / サーバー両用)':
        'unspecified (client / server)',
    'クライアント専用':
        'client-only',
    'サーバー専用':
        'server-only',
    'ソースから入れている場合は、リポジトリで `git pull` してから `uv tool install --reinstall .` を実行してください':
        'If you installed from source, run `git pull` in the repository and then `uv tool install --reinstall .`',
    'GitHub への接続に失敗しました: {e}':
        "Couldn't connect to GitHub: {e}",
    'GitHub API エラー {status_code}':
        'GitHub API error {status_code}',
    'この環境 ({system} {machine}) 向けのバイナリが {version} にありません':
        'Release {version} has no binary for this system ({system} {machine})',
    'リリースにハッシュがないため検証できません。手動で更新してください: ':
        'The release has no hash to verify against. Update by hand: ',
    '{parent} に書き込めません。権限のある場所に置くか、手動で更新してください':
        "Can't write to {parent}. Put Fern somewhere you can write to, or update by hand",
    'ハッシュが一致しません。更新を中止しました':
        'Hash mismatch. The update was stopped',
    '{exe} を置き換えられませんでした: {e}':
        "Couldn't replace {exe}: {e}",
    'Spigot は jar が配布されていないため管理できません (BuildTools でビルドが必要)。互換の paper の利用を検討してください':
        "Spigot can't be managed because no jar is published (it has to be built with BuildTools). Consider the compatible paper",
    'Bukkit は jar が配布されていないため管理できません (BuildTools でビルドが必要)。互換の paper の利用を検討してください':
        "Bukkit can't be managed because no jar is published (it has to be built with BuildTools). Consider the compatible paper",
    '{software} のサーバー本体は管理できません':
        "The {software} server software can't be managed",
    '{host} への接続に失敗しました: {e}':
        "Couldn't connect to {host}: {e}",
    '{host} エラー {status_code}':
        '{host} error {status_code}',
    'NeoForge のバージョン一覧を取得できませんでした':
        "Couldn't get the NeoForge version list",
    'SpongeVanilla {version} の jar が見つかりません':
        'No jar found for SpongeVanilla {version}',
    'インストーラーが {x} 分以内に終わりませんでした':
        "The installer didn't finish within {x} minutes",
    'インストーラーが {host} に接続できませんでした。ネットワークや DNS フィルタ、プロキシで {host} がブロックされていないか確認してください':
        "The installer couldn't connect to {host}. Check that your network, DNS filter or proxy isn't blocking {host}",
    'インストーラーが失敗しました (終了コード {returncode})\n{tail}':
        'The installer failed (exit code {returncode})\n{tail}',
    'CurseForge API キーが未設定です (`fern config curseforge-key <KEY>`)':
        'No CurseForge API key is set (`fern config curseforge-key <KEY>`)',
    'CurseForge への接続に失敗しました: {e}':
        "Couldn't connect to CurseForge: {e}",
    'CurseForge API キーが無効です':
        'The CurseForge API key is invalid',
    'CurseForge API エラー {status_code}: {text}':
        'CurseForge API error {status_code}: {text}',
    'Hangar への接続に失敗しました: {e}':
        "Couldn't connect to Hangar: {e}",
    'Hangar API エラー {status_code}: {text}':
        'Hangar API error {status_code}: {text}',
    'Modrinth への接続に失敗しました: {e}':
        "Couldn't connect to Modrinth: {e}",
    'Modrinth API エラー {status_code}: {text}':
        'Modrinth API error {status_code}: {text}',
    'Mod を検索':
        'Search for mods',
    '追加 (slug / 名前 / URL / mr:x / cf:x / hg:x)':
        'Add (slug / name / URL / mr:x / cf:x / hg:x)',
    'Mod を更新 (引数なしで全て)':
        'Update mods (all without arguments)',
    '更新を確認':
        'Check for updates',
    '有効 / 無効を切り替え':
        'Enable / disable',
    'Minecraft バージョン / ローダーを切り替え (<version> [loader])':
        'Switch the Minecraft version / loader (<version> [loader])',
    'mods / plugins フォルダの未登録 jar を取り込む':
        'Import unregistered jars in the mods / plugins folder',
    '不足している jar をダウンロード':
        'Download missing jars',
    'CurseForge API キーを設定':
        'Set the CurseForge API key',
    'beta / alpha を許可 (on|off)':
        'Allow beta / alpha (on|off)',
    '表示言語を切り替え (ja|en|auto、再起動後に反映)':
        'Change the display language (ja|en|auto, after a restart)',
    'Mod 環境の用途を切り替え (client|server|none)':
        'Change the side of a mod setup (client|server|none)',
    'サーバー本体の状態 / 導入 / 更新 (install|update)':
        'Server software status / install / update (install|update)',
    'バージョン一覧から選んで切り替え (server でサーバー本体)':
        'Pick a version from the list and switch (server for the server software)',
    'アクティビティをクリア':
        'Clear the activity panel',
    'ヘルプ':
        'Help',
    '終了':
        'Quit',
    'コマンドパレット':
        'Command palette',
    'コマンドパレットを開く':
        'Open the command palette',
    '入力':
        'Input',
    '戻る':
        'Back',
    'インストール済':
        'Installed',
    '検索結果':
        'Search results',
    '追加':
        'Add',
    '更新':
        'Update',
    '全て更新':
        'Update all',
    '更新確認':
        'Check for updates',
    '固定':
        'Pin',
    '有効/無効':
        'Enable/disable',
    'バージョン選択':
        'Pick version',
    '開く':
        'Open',
    'テーマ':
        'Theme',
    '配色テーマを変更':
        'Change the color theme',
    'アプリケーションを終了':
        'Quit the application',
    'キー':
        'Keys',
    'キーとウィジェットのヘルプパネルを閉じる':
        'Close the help panel for keys and widgets',
    'フォーカス中のウィジェットのヘルプと使えるキーの一覧を表示':
        'Show help for the focused widget and the keys you can use',
    '元に戻す':
        'Restore',
    '最大化したウィジェットを元のサイズに戻す':
        'Restore a maximized widget to its normal size',
    '最大化':
        'Maximize',
    'フォーカス中のウィジェットを最大化':
        'Maximize the focused widget',
    'スクリーンショット':
        'Screenshot',
    '現在の画面を SVG で保存':
        'Save the current screen as SVG',
    'スクリーンショットを保存できませんでした: {e}':
        "Couldn't save the screenshot: {e}",
    '保存しました: {name}':
        'Saved: {name}',
    'Mod を検索…  / でコマンド  ? でヘルプ':
        'Search for mods…  / for commands  ? for help',
    '[green]✓[/] {path} を作成しました':
        '[green]✓[/] Created {path}',
    ' のみ':
        ' only',
    '[dim]{loader} サーバーのプラグイン環境です (Modrinth{extra})[/]':
        '[dim]Plugin setup for a {loader} server (Modrinth{extra})[/]',
    '[dim]CurseForge API キー未設定のため Modrinth のみ使用します (/cf-key で設定)[/]':
        '[dim]No CurseForge API key, so only Modrinth is used (set one with /cf-key)[/]',
    '{mods_dir} フォルダに未登録の jar があります。[b]/scan[/] で取り込めます':
        'The {mods_dir} folder has unregistered jars. Import them with [b]/scan[/]',
    '{capitalize} (サーバー本体)':
        '{capitalize} (server software)',
    '{n} 件 · Enter で追加':
        '{n} result(s) · Enter to add',
    '検索/実行':
        'Search/run',
    'コマンド':
        'Commands',
    '補完':
        'Complete',
    '履歴':
        'History',
    '一覧へ':
        'To list',
    '全更新':
        'Update all',
    '確認':
        'Check',
    '版を選ぶ':
        'Pick version',
    ' サーバー本体 ':
        ' server software ',
    '最新':
        'Latest',
    '  (u で更新)':
        '  (u to update)',
    '起動':
        'Start',
    'ファイル':
        'Files',
    '方式':
        'Method',
    'インストーラー (Java で実行)':
        'Installer (run with Java)',
    'jar をダウンロード':
        'Download the jar',
    '\nu 更新 · v ビルドを選ぶ · d 管理対象から外す · o サイトを開く':
        '\nu update · v pick a build · d stop managing · o open the website',
    'Mod はまだありません\n\n':
        'No mods yet\n\n',
    '下のプロンプトに名前を入力して検索し、Enter で追加できます。':
        'Type a name in the prompt below to search, then press Enter to add.',
    '  u で更新':
        '  u to update',
    '依存として追加':
        'Added as a dependency',
    '無効':
        'Disabled',
    '状態':
        'State',
    '依存':
        'Depends on',
    '必要とする':
        'Needed by',
    'インストール済み ({version})':
        'Installed ({version})',
    '環境':
        'Sides',
    'カテゴリ':
        'Categories',
    "[yellow]![/] '{a}' はインストールされていません":
        "[yellow]![/] '{a}' is not installed",
    '{x}: {a}':
        '{x}: {a}',
    '切り替え: {a}':
        'Toggled: {a}',
    '[yellow]使い方:[/] /migrate <Minecraft バージョン> [ローダー]':
        '[yellow]Usage:[/] /migrate <Minecraft version> [loader]',
    'CurseForge API キーを保存しました':
        'Saved the CurseForge API key',
    'CurseForge API キーを削除しました':
        'Removed the CurseForge API key',
    '[yellow]使い方:[/] /versions <mod> または /versions server':
        '[yellow]Usage:[/] /versions <mod> or /versions server',
    '[yellow]不明なコマンド:[/] /{cmd}  [dim](/help で一覧)[/]':
        '[yellow]Unknown command:[/] /{cmd}  [dim](/help lists them)[/]',
    '検索中: {query}':
        'Searching: {query}',
    '検索 [b]{query}[/] → {n} 件':
        'Search [b]{query}[/] → {n} result(s)',
    '依存関係を解決中: {names}':
        'Resolving dependencies: {names}',
    '{title} · {n} 件 · {size}':
        '{title} · {n} change(s) · {size}',
    '[dim]キャンセルしました[/]':
        '[dim]Cancelled[/]',
    'ダウンロード中':
        'Downloading',
    '更新を確認中':
        'Checking for updates',
    '[yellow]![/] サーバー本体: {e}':
        '[yellow]![/] Server software: {e}',
    '[yellow]↑[/] {n} 件の更新があります  [dim](U ですべて更新)[/]':
        '[yellow]↑[/] {n} update(s) available  [dim](U updates all)[/]',
    '[yellow]↑[/] サーバー本体の更新があります: [b]{software}[/] {version}  [dim](一覧で選んで u)[/]':
        '[yellow]↑[/] Server software update available: [b]{software}[/] {version}  [dim](select it in the list and press u)[/]',
    '\n\nファイルは .fern/backups/ に移動します':
        '\n\nIts files are moved to .fern/backups/',
    'サーバー本体を管理対象から外しますか?':
        'Stop managing the server software?',
    '[red]-[/] サーバー本体 {software} {version} [dim](元のファイル: {backup})[/]':
        '[red]-[/] Server software {software} {version} [dim](original files: {backup})[/]',
    '\n\n! {items} がこの Mod を必要としています':
        '\n\n! {items} needs this mod',
    '削除しますか?':
        'Remove?',
    'これらも削除しますか?':
        'Remove these too?',
    '不要になった依存 Mod があります:\n{names}':
        "Some dependencies aren't needed any more:\n{names}",
    '[red]-[/] {name} [dim](依存)[/]':
        '[red]-[/] {name} [dim](dependency)[/]',
    '[yellow]![/] 不明なローダー: {loader}  [dim]({items})[/]':
        '[yellow]![/] Unknown loader: {loader}  [dim]({items})[/]',
    '{target} への切り替えを計画中':
        'Planning the switch to {target}',
    '切り替える':
        'Switch',
    '切り替える (非対応は無効化)':
        'Switch (disable unsupported)',
    '非対応は削除':
        'Remove unsupported',
    '非対応はそのまま':
        'Keep unsupported',
    '環境を切り替えますか?':
        'Switch the setup?',
    '{target} に切り替え中':
        'Switching to {target}',
    '[green]✓[/] [b]{minecraft} / {loader}[/] に切り替えました [dim](元のファイル: {backup})[/]':
        '[green]✓[/] Switched to [b]{minecraft} / {loader}[/] [dim](original files: {backup})[/]',
    '\n↑ サーバー本体: ':
        '\n↑ Server software: ',
    '\n= そのまま使える: {items}':
        '\n= Usable as is: {items}',
    '\n✗ {minecraft} / {loader} 用のファイルがない Mod:':
        '\n✗ Mods with no file for {minecraft} / {loader}:',
    '\n置き換えるファイルと fern.toml は .fern/backups/ に保存され、失敗時は自動で元に戻します':
        '\nReplaced files and fern.toml are saved to .fern/backups/, and everything is put back if something fails',
    'スキャン中':
        'Scanning',
    '[yellow]?[/] {u} [dim]— どのソースでも識別できませんでした[/]':
        '[yellow]?[/] {u} [dim]— not identified by any source[/]',
    '[red]![/] {filename} が見つかりません [dim](/sync で再取得)[/]':
        '[red]![/] {filename} is missing [dim](fetch it again with /sync)[/]',
    '[yellow]![/] {name} は{why}です [dim]({SIDE_LABEL}環境では不要 · /remove {slug})[/]':
        '[yellow]![/] {name} is {why} [dim](not needed in a {SIDE_LABEL} setup · /remove {slug})[/]',
    '用途: {current}  [dim](/side client|server|none)[/]':
        'Side: {current}  [dim](/side client|server|none)[/]',
    '用途を確認中':
        'Checking the side',
    '[yellow]↑[/] Fern [b]{version}[/] が出ています (現在 {version__})  [dim]{page}[/]':
        '[yellow]↑[/] Fern [b]{version}[/] is out (you have {version__})  [dim]{page}[/]',
    '[dim]/self-update で更新できます (fern config auto-update on で自動更新)[/]':
        '[dim]Update with /self-update (or turn on automatic updates with fern config auto-update on)[/]',
    'Fern {version} を取得中':
        'Fetching Fern {version}',
    '[red]✗[/] Fern の更新に失敗しました: {e}':
        '[red]✗[/] Updating Fern failed: {e}',
    '[green]✓[/] Fern {version} に更新しました。次回起動から新しい版になります [dim]({path})[/]':
        '[green]✓[/] Updated to Fern {version}. The new version runs from the next start [dim]({path})[/]',
    '[yellow]![/] 既に {line} が入っています [dim](/server update)[/]':
        '[yellow]![/] {line} is already installed [dim](/server update)[/]',
    '[yellow]![/] サーバー本体は管理されていません [dim](/server install)[/]':
        "[yellow]![/] The server software isn't managed [dim](/server install)[/]",
    'サーバー本体は管理されていません [dim](/server install で導入)[/]':
        "The server software isn't managed [dim](install it with /server install)[/]",
    'サーバー本体を確認中':
        'Checking the server software',
    'サーバー本体: {line}  [dim]起動: {launch}[/]':
        'Server software: {line}  [dim]start with: {launch}[/]',
    '[yellow]↑[/] 更新があります: {line} [dim](/server update)[/]':
        '[yellow]↑[/] Update available: {line} [dim](/server update)[/]',
    '[green]✓[/] サーバー本体は最新です':
        '[green]✓[/] The server software is up to date',
    '[yellow]![/] {loader} に {mc} 用のサーバー本体がありません':
        '[yellow]![/] {loader} has no server software for {mc}',
    '\n\nインストーラーを Java で実行します (数分かかることがあります)':
        '\n\nThe installer runs with Java (this can take a few minutes)',
    '{software} を導入中':
        'Installing {software}',
    '[green]✓[/] {line} を導入しました  [dim]起動: {launch}[/]':
        '[green]✓[/] Installed {line}  [dim]start with: {launch}[/]',
    'バージョン一覧を取得中':
        'Fetching the version list',
    '[yellow]![/] {mc} / {loader} 用のバージョンがありません':
        '[yellow]![/] No versions for {mc} / {loader}',
    '[dim]{rows} は現在のバージョンです[/]':
        '[dim]{rows} is the current version[/]',
    '[dim]📌 {name} を固定しました (p で解除すると更新の対象に戻ります)[/]':
        '[dim]📌 Pinned {name} (unpin with p to let updates manage it again)[/]',
    '同期中':
        'Syncing',
    '[dim]サーバー本体は最新です (c で再確認)[/]':
        '[dim]The server software is up to date (c to check again)[/]',
    '[dim]{name} は最新です (c で再確認)[/]':
        '[dim]{name} is up to date (c to check again)[/]',
    'サーバー本体は固定できません':
        "The server software can't be pinned",
    '{x}: {name}':
        '{x}: {name}',
    '📌 固定':
        '📌 Pinned',
    '固定解除':
        'Unpinned',
    'サーバー本体は無効化できません':
        "The server software can't be disabled",
    '  固定':
        '  pin',
    '手動ダウンロードが必要':
        'Manual download required',
    'はい':
        'Yes',
    'いいえ':
        'No',
    '適用しますか?':
        'Apply?',
    'キャンセル':
        'Cancel',
    ' キャンセル':
        ' Cancel',
    '← 現在':
        '← current',
    '{n} 件 · Enter で選択 · Esc で閉じる':
        '{n} item(s) · Enter to choose · Esc to close',
    '🌿 新しい環境':
        '🌿 New setup',
    '場所  ':
        'Location  ',
    '名前':
        'Name',
    'Minecraft バージョン':
        'Minecraft version',
    'Mod ローダー / サーバー (プラグイン)':
        'Mod loader / server (plugins)',
    '{l}  (プラグイン)':
        '{l}  (plugins)',
    '用途':
        'Side',
    'クライアント (サーバー専用 Mod を除外)':
        'Client (leave out server-only mods)',
    'サーバー (クライアント専用 Mod を除外)':
        'Server (leave out client-only mods)',
    'jar を置くフォルダ':
        'Folder for the jars',
    '作成':
        'Create',
    'プロンプト':
        'Prompt',
    'シェルの補完スクリプトを出力 (bash / zsh / fish / powershell)':
        'Print a shell completion script (bash / zsh / fish / powershell)',
    'テキスト + Enter':
        'Text + Enter',
    'URL + Enter':
        'URL + Enter',
    'Modrinth / CurseForge / Hangar のページの URL からそのプロジェクトを表示':
        'Show the project behind a Modrinth / CurseForge / Hangar page URL',
    '検索 (Modrinth → CurseForge / Hangar)':
        'Search (Modrinth → CurseForge / Hangar)',
    'コマンド一覧 (Tab で補完, ↑↓ で選択)':
        'List commands (Tab completes, ↑↓ selects)',
    '入力履歴':
        'Input history',
    '追加 (slug / 名前 / URL / mr:x / cf:x / hg:x, 依存も自動追加)':
        'Add (slug / name / URL / mr:x / cf:x / hg:x; dependencies too)',
    '更新 (引数なしで全て)':
        'Update (all without arguments)',
    'バージョン固定 / 解除':
        'Pin / unpin the version',
    '有効 / 無効 (.disabled)':
        'Enable / disable (.disabled)',
    'mods / plugins フォルダの未登録 jar を識別して取り込む':
        'Identify and import unregistered jars in the mods / plugins folder',
    'fern.toml にあって手元にない jar を取得':
        'Download jars listed in fern.toml but missing locally',
    'beta / alpha を許可':
        'Allow beta / alpha',
    '表示言語 (再起動後に反映)':
        'Display language (after a restart)',
    'Mod 環境の用途 (合わない Mod を除外)':
        "Side of a mod setup (leaves out mods that don't fit)",
    'バージョン一覧から選んで切り替え (一覧では v)':
        'Pick a version from the list and switch (v in the list)',
    'Fern 本体を最新版に更新 (単体バイナリ)':
        'Update Fern itself to the latest release (standalone binary)',
    '一覧でのキー':
        'Keys in the lists',
    '検索結果を追加':
        'Add the search result',
    '選択中を更新 / すべて更新':
        'Update the selected one / all',
    '固定の切り替え':
        'Toggle pinning',
    'バージョンを選んで切り替え (ダウングレード)':
        'Pick a version and switch (downgrade)',
    '有効 / 無効':
        'Enable / disable',
    'ブラウザで開く':
        'Open in the browser',
    'インストール済み / 検索結果':
        'Installed / search results',
    'パネル移動':
        'Move between panels',
    'i または /':
        'i or /',
    'プロンプトへ':
        'To the prompt',
    '一覧へ戻る':
        'Back to the list',
    '閉じる':
        'Close',
    'esc で閉じる':
        'esc to close',
    '{key} は on / off のいずれかです':
        '{key} must be on or off',
    '設定済み ({head}…)':
        'set ({head}…)',
    '不明な設定: {key}  ({keys})':
        'Unknown setting: {key}  ({keys})',
    '設定の一覧 / 変更 (curseforge-key, prerelease, auto-update, language)':
        'List / change settings (curseforge-key, prerelease, auto-update, language)',
    '設定の表示・変更 (<key> <value>、引数なしで一覧)':
        'Show or change settings (<key> <value>; no arguments lists them)',
    '  [dim](次回の起動から反映されます)[/]':
        '  [dim](takes effect the next time Fern starts)[/]',
    '[yellow]使い方:[/] /config \\[{keys}] <value>':
        '[yellow]Usage:[/] /config \\[{keys}] <value>',
    '[yellow]使い方:[/] /config {key} {hint}':
        '[yellow]Usage:[/] /config {key} {hint}',
    'その Mod を必要としている Mod を表示':
        'Show which mods need a mod',
    '直接追加':
        'Added by hand',
    '  [dim](直接追加)[/]':
        '  [dim](added by hand)[/]',
    '  [dim]この Mod が必要とするもの: {items}[/]':
        '  [dim]It needs: {items}[/]',
    '  [yellow]どの Mod からも必要とされていません[/] [dim](`fern remove {slug}` で削除できます)[/]':
        '  [yellow]Nothing needs it any more[/] [dim](remove it with `fern remove {slug}`)[/]',
    '  [dim]ほかの Mod からは必要とされていません[/]':
        '  [dim]No other mod needs it[/]',
    '[yellow]使い方:[/] /why <mod>':
        '[yellow]Usage:[/] /why <mod>',
    '更新内容を表示 (引数なしで、更新がある Mod すべて)':
        'Show what changed (every mod with an update, without arguments)',
    '[green]✓[/] {name} {version} は最新です':
        '[green]✓[/] {name} {version} is up to date',
    '(変更内容は書かれていません)':
        '(no changelog)',
    '… ほか {n} 行':
        '… {n} more lines',
    '更新内容を取得中':
        'Fetching changelogs',
    '\n更新内容\n':
        '\nChangelog\n',
    '[dim]更新はありません (c で確認)[/]':
        '[dim]No updates (press c to check)[/]',
    '並び順は {choices} のいずれかです':
        'The order must be one of {choices}',
    'カテゴリでの絞り込みは Modrinth だけで使えます':
        'Filtering by category works with Modrinth only',
    '並び順 (既定: relevance)':
        'Order (default: relevance)',
    'Modrinth のカテゴリで絞り込む (例: optimization)':
        'Only this Modrinth category (e.g. optimization)',
    '検索の並び順 (downloads / updated / newest)':
        'Search order (downloads / updated / newest)',
    'Modrinth のカテゴリで絞り込む':
        'Only this Modrinth category',
    '環境: {old} → {new}':
        'Setup: {old} → {new}',
    'side: {old} → {new}':
        'side: {old} → {new}',
    'サーバー本体: {old} → {new}':
        'Server: {old} → {new}',
    '元に戻せる変更がありません':
        'Nothing to undo',
    '[cyan]~[/] {name}: 固定':
        '[cyan]~[/] {name}: pinned',
    '[cyan]~[/] {name}: 固定を解除':
        '[cyan]~[/] {name}: unpinned',
    '[cyan]~[/] {name}: 無効化':
        '[cyan]~[/] {name}: disabled',
    '[cyan]~[/] {name}: 有効化':
        '[cyan]~[/] {name}: enabled',
    '直前の変更 [dim]({when})[/]:':
        'Latest change [dim]({when})[/]:',
    '[green]✓[/] 元に戻しました [dim]({when} の状態)[/]':
        '[green]✓[/] Undone [dim](back to {when})[/]',
    '  [dim](fern.toml の書式だけの変更)[/]':
        '  [dim](only the layout of fern.toml changed)[/]',
    '[dim]元に戻せる変更はありません[/]':
        '[dim]Nothing to undo[/]',
    '  [dim]追加されていたファイル {n} 件を {backup} に移動しました[/]':
        '  [dim]Moved {n} added file(s) to {backup}[/]',
    '  [yellow]![/] {path} を戻せませんでした [dim](`fern sync` で再取得)[/]':
        "  [yellow]![/] Couldn't put back {path} [dim](fetch it again with `fern sync`)[/]",
    '  [cyan]← fern undo で戻すもの[/]':
        '  [cyan]← what fern undo reverts[/]',
    '直前の変更を元に戻す':
        'Undo the latest change',
    '元に戻せる変更の一覧':
        'List the changes that can be undone',
    'この変更を元に戻しますか?':
        'Undo this change?',
    '直前の変更を元に戻す (list で一覧)':
        'Undo the latest change (list: show them)',
    '↶ 元に戻す · {when}':
        '↶ Undo · {when}',
    'server-memory  = {memory}  [dim](fern server start のメモリ)[/]':
        'server-memory  = {memory}  [dim](memory for fern server start)[/]',
    'Java の既定':
        "Java's default",
    'メモリは 4G や 2048M のように指定してください: {memory}':
        'Give the memory as a size like 4G or 2048M: {memory}',
    'サーバーの起動に Java が必要です (PATH か JAVA_HOME に設定してください)':
        'Starting the server needs Java (put it on PATH or set JAVA_HOME)',
    'サーバー本体のファイルがありません (`fern sync` で再取得)':
        "The server's files are missing (fetch them again with `fern sync`)",
    '起動: [cyan]{command}[/]  [dim](停止は stop または Ctrl+C)[/]':
        'Starting: [cyan]{command}[/]  [dim](stop it with stop or Ctrl+C)[/]',
    '[dim]サーバーが終了しました (終了コード {code})[/]':
        '[dim]The server stopped (exit code {code})[/]',
    'start: 割り当てるメモリ (例: 4G。既定は設定の server-memory)':
        'start: memory to give it (e.g. 4G; default: the server-memory setting)',
    'start: Minecraft の EULA に同意して起動':
        'start: agree to the Minecraft EULA and start',
    'Minecraft サーバーの起動には EULA への同意が必要です: [cyan]{url}[/]':
        'Running a Minecraft server requires agreeing to the EULA: [cyan]{url}[/]',
    '[yellow]![/] {software} のメモリは user_jvm_args.txt で設定します (-Xmx4G など)':
        '[yellow]![/] {software} takes its memory from user_jvm_args.txt (e.g. -Xmx4G)',
    'EULA に同意しますか? (eula.txt を eula=true にします)':
        'Do you agree to the EULA? (sets eula=true in eula.txt)',
    '起動: {command}  (停止は stop または Ctrl+C)':
        'Starting: {command}  (stop it with stop or Ctrl+C)',
    '\nサーバーが終了しました (終了コード {code})。Enter で Fern に戻ります':
        '\nThe server stopped (exit code {code}). Press Enter to return to Fern',
    '[yellow]![/] この端末では TUI から起動できません。CLI で実行してください: [cyan]fern server start[/]':
        "[yellow]![/] This terminal can't run the server from the TUI. Use the CLI: [cyan]fern server start[/]",
    '[yellow]使い方:[/] /server \\[install|update|start]  [dim](削除は CLI: fern server remove)[/]':
        '[yellow]Usage:[/] /server \\[install|update|start]  [dim](to remove it, use the CLI: fern server remove)[/]',
    '! {software} のメモリは user_jvm_args.txt で設定します (-Xmx4G など)':
        '! {software} takes its memory from user_jvm_args.txt (e.g. -Xmx4G)',
    '[dim]`fern server start` で起動できます (初回は Minecraft の EULA への同意を確認します)[/]':
        '[dim]Start it with `fern server start` (the first time, it asks you to agree to the Minecraft EULA)[/]',
    '[dim]/server start で起動できます (初回は Minecraft の EULA への同意を確認します)[/]':
        '[dim]Start it with /server start (the first time, it asks you to agree to the Minecraft EULA)[/]',
    '種類は {choices} のいずれかです':
        'The type must be one of {choices}',
    '{kind}はクライアントで使うものです。サーバー環境には入れられません':
        "A {kind} is for the client; it can't go into a server setup",
    'リソースパック・シェーダー・データパックは Modrinth だけで扱えます':
        'Resource packs, shaders and data packs come from Modrinth only',
    '{name} は{kind}ではありません':
        '{name} is not a {kind}',
    'リソースパック':
        'resource pack',
    'シェーダー':
        'shader',
    'データパック':
        'data pack',
    'リソースパック・シェーダー・データパックを検索 (Modrinth)':
        'Search for resource packs, shaders or data packs (Modrinth)',
    'リソースパック・シェーダー・データパックを追加 (Modrinth)':
        'Add resource packs, shaders or data packs (Modrinth)',
    '[yellow]検索する語か、--sort / --category / --type を指定してください[/]':
        '[yellow]Give words to search for, or --sort / --category / --type[/]',
    'リソースパック (resourcepack)・シェーダー (shader)・データパック (datapack) を追加':
        'Add a resource pack (resourcepack), shader (shader) or data pack (datapack)',
    '[yellow]使い方:[/] /add \\[type:resourcepack|shader|datapack] <slug|名前|URL> …':
        '[yellow]Usage:[/] /add \\[type:resourcepack|shader|datapack] <slug|name|URL> …',
    '[dim]データパックは datapacks/ に置きます。ワールドの datapacks フォルダにコピーするか、fern.toml の datapacks_dir を変更してください[/]':
        "[dim]Data packs go to datapacks/. Copy them into a world's datapacks folder, or change datapacks_dir in fern.toml[/]",
    '[green]✓[/] ダウンロード {downloaded} 件 · 同梱ファイル {overrides} 件 · Fern の管理対象に {added} 件':
        '[green]✓[/] Downloaded {downloaded} · bundled files {overrides} · now managed by Fern {added}',
    '[dim]{path} に取り込みます[/]':
        '[dim]Importing into {path}[/]',
    '[dim]{root} に新しい環境を作成して取り込みます[/]':
        '[dim]Creating a new setup in {root} for it[/]',
    '[dim]{SIDE_LABEL}環境では使わないファイル {n} 件を除きました[/]':
        "[dim]Left out {n} file(s) a {SIDE_LABEL} setup doesn't use[/]",
    '[dim]上書きしたファイルの元の内容: {backup}[/]':
        '[dim]The files it overwrote are in {backup}[/]',
    '[yellow]?[/] {u} [dim](どのソースでも識別できないため管理対象外)[/]':
        "[yellow]?[/] {u} [dim](no source knows it, so Fern doesn't manage it)[/]",
    'Modrinth のモッドパック (.mrpack) を取り込む (環境がなければ作成)':
        'Import a Modrinth modpack (.mrpack), creating the setup if there is none',
    '新しく作る環境の種類 (client / server)':
        'Kind of setup to create (client / server)',
    'この環境を Modrinth のモッドパック (.mrpack) に書き出す':
        'Export this setup as a Modrinth modpack (.mrpack)',
    '出力先 (既定: <名前>-<版>.mrpack)':
        'Output file (default: <name>-<version>.mrpack)',
    'パックの版 (既定: 1.0.0)':
        'Pack version (default: 1.0.0)',
    '{n} ファイル':
        '{n} files',
    '取り込みますか?':
        'Import it?',
    '[green]✓[/] {path} を書き出しました [dim](ダウンロード {files} 件 · 同梱 {overrides} 件)[/]':
        '[green]✓[/] Wrote {path} [dim]({files} to download · {overrides} bundled)[/]',
    '一緒に同梱するファイル・フォルダ (例: config。複数指定可)':
        'Files or folders to bundle as well (e.g. config; repeatable)',
    '[yellow]![/] {name} は含めませんでした ({why})':
        '[yellow]![/] Left out {name} ({why})',
    'Minecraft のパックではありません':
        'Not a Minecraft pack',
    'パックの Minecraft / ローダーのバージョンがわかりません':
        "The pack doesn't say its Minecraft / loader versions",
    'このパックは {minecraft} / {loader} 用です (この環境は {mc} / {env_loader})':
        'This pack is for {minecraft} / {loader} (this setup is {mc} / {env_loader})',
    '{loader} の {mc} 用のバージョンが見つかりません':
        'No {loader} version for {mc}',
    '.mrpack にできるのは Fabric / Quilt / Forge / NeoForge の環境だけです':
        'Only Fabric / Quilt / Forge / NeoForge setups can become a .mrpack',
    '{path} が見つかりません':
        '{path} not found',
    '{path} に {index} がありません (.mrpack ではありません)':
        '{path} has no {index} (not a .mrpack)',
    '{path} を読み込めません: {e}':
        "Can't read {path}: {e}",
    'ファイルがありません (`fern sync` で再取得)':
        'file missing (fetch it again with `fern sync`)',
    'ダウンロード先がありません':
        'no download URL',
    'Modrinth のモッドパック (.mrpack) を取り込む':
        'Import a Modrinth modpack (.mrpack)',
    'この環境を .mrpack に書き出す (config などの同梱は CLI: fern export -i)':
        'Export this setup as a .mrpack (to bundle config etc., use the CLI: fern export -i)',
    'この環境を .mrpack に書き出す':
        'Export this setup as a .mrpack',
    '書き出し中: {path}':
        'Exporting: {path}',
    '取り込み中: {name}':
        'Importing: {name}',
    '[yellow]使い方:[/] /import <file.mrpack>':
        '[yellow]Usage:[/] /import <file.mrpack>',
    'server-memory は 4G や 2048M のように指定します (none で Java の既定)':
        "server-memory takes a size like 4G or 2048M (none: Java's default)",
    'サーバーを起動できませんでした: {e}':
        "Couldn't start the server: {e}",
    '{path} は Fern の記録ではないため使えません':
        "{path} wasn't recorded by Fern, so it can't be used",
    '{path}: 環境の外か Fern 自身のファイルを指すため無視しました':
        "{path}: ignored, as it points outside the setup or at Fern's own files",
    '[yellow]![/] 処理中です。終わってからもう一度操作してください':
        "[yellow]![/] Busy. Try again once it's done",
    '確認のあとに別の変更があったため、元に戻しませんでした。もう一度確認してください':
        'Another change came in after you confirmed, so nothing was undone. Check again',
}
