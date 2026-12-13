# 🌿 Fern

日本語 | [English](README.en.md)

ターミナルで Minecraft の Mod 環境やサーバーのプラグイン環境を管理するツールです。btop 風のパネル UI と、Claude Code 風のプロンプト（スラッシュコマンド補完つき）で操作します。画面の表示は日本語と英語に対応しています（[詳しく](#表示言語)）。

- **入手先**: Modrinth を優先し、見つからないときや対応ファイルがないときだけ CurseForge（Mod）や Hangar（プラグイン）を使います
- **依存関係**: 必須の依存 Mod を自動で追加し、不要になった依存は削除時に提案します。ある Mod がなぜ入っているかは `fern why` で確かめられます
- **更新**: 一括チェックと更新。更新内容（変更履歴）も確認でき、バージョンの固定 (pin) もできます。更新で勝手にダウングレードすることはありません
- **ダウングレード**: Mod・プラグイン・サーバー本体を、公開バージョンの一覧から選んで入れ替えられます（[詳しく](#特定のバージョンに戻すダウングレード)）
- **バージョン切り替え**: Minecraft のバージョンやローダーを後から変更できます。Mod は切り替え先に合うファイルに入れ替わり、失敗したら自動で元に戻ります
- **既存環境の取り込み**: `mods/` にある jar を、SHA-1 (Modrinth) と fingerprint (CurseForge) で識別します
- **共有**: `fern.toml` を配れば、`fern sync` で同じ環境を再現できます。Modrinth のモッドパック（.mrpack）の取り込みと書き出しもできます（[詳しく](#モッドパックmrpack)）
- **元に戻す**: 追加・更新・削除などの変更を、`fern undo` で 1 つずつ取り消せます（[詳しく](#変更を元に戻す)）
- **リソースパック・シェーダー・データパック**: Mod と同じように Modrinth から追加・更新できます（[詳しく](#リソースパックシェーダーデータパック)）
- 対応ローダー: Fabric / Forge / NeoForge / Quilt（Quilt 環境では Fabric 用 Mod も対象になります）
- **サーバープラグイン**: Paper / Purpur / Folia / Spigot / Bukkit / Sponge / Velocity / BungeeCord / Waterfall（[詳しく](#サーバープラグイン)）
- **サーバー用 Mod 環境**: クライアント専用の Mod を除外できます（[詳しく](#サーバー用の-mod-環境)）
- **サーバー本体**: Paper / Fabric / Forge などのサーバー本体も導入・更新・起動できます（[詳しく](#サーバー本体の管理)）

## インストール

```sh
uv tool install .        # または: uv run fern
```

ソースから使うには Python 3.15 以上が必要です。手元になければ uv が自動で用意します。

### 単体バイナリ

Python 不要の単体バイナリ（Linux / macOS / Windows）は [Releases](https://github.com/katabame/Fern/releases) から入手できます。ダウンロードしたファイルを `fern`（Windows では `fern.exe`）に名前を変えて、PATH の通ったフォルダに置いてください。

- **Linux / macOS**: 実行権限を付けてください。

  ```sh
  chmod +x fern
  ```

- **macOS**: バイナリは署名されていないため、初回起動時に Gatekeeper にブロックされます。「システム設定 → プライバシーとセキュリティ」で許可するか、次のコマンドで隔離属性を外してください。

  ```sh
  xattr -d com.apple.quarantine fern
  ```

- **Windows**: SmartScreen の警告が出た場合は「詳細情報」→「実行」で起動できます。

#### Fern 自体の更新

単体バイナリは自分で更新できます（v0.4.0 以降。それより前の版からは一度だけ手動で入れ替えてください）。

```sh
fern self-update            # 最新版に更新（TUI では /self-update）
fern self-update --check    # 確認だけ
fern config auto-update on  # TUI の起動時に自動で更新する
```

- TUI は起動時に新しい版があるか確認し、あればアクティビティに表示します（起動のたびに GitHub に問い合わせます）
- ダウンロードしたバイナリは、リリースに記録された SHA-256 で検証してから入れ替えます。反映されるのは次回の起動からです
- バイナリを書き込めない場所（`/usr/local/bin` など）に置いている場合は、権限のあるユーザーで実行するか手動で更新してください
- ソースから入れている場合（`uv tool install .`）は、リポジトリで `git pull` してから `uv tool install --reinstall .` を実行してください

## 使い方

```sh
cd ~/.minecraft          # インスタンスやサーバーのディレクトリ
fern                     # TUI を起動 (fern.toml がなければ初期設定画面が出ます)
```

### TUI

```
 🌿 fern v0.1.0 │ My Pack │ Minecraft 1.21.1 · fabric │ 42 mods · 3 updates │ MR ● CF ●
╭¹ installed ───────────────────────╮╭³ details ───────────────────────╮
│ ● Sodium        0.6.0       MR    ││ Sodium                          │
│ ↑ Iris Shaders  1.8.0 → 1.8.1 MR  ││  MR   by jellysquid3  ⬇ 262M   │
│ ○ Lithium       0.14        MR off││ ...                             │
╰───────────────────────────────────╯╰─────────────────────────────────╯
╭⁴ activity ───────────────────────────────────────────────────────────╮
╰──────────────────────────────────────────────────────────────────────╯
╭ prompt ──────────────────────────────────────────────────────────────╮
│ ❯ /add sodium                                                        │
╰──────────────────────────────────────────────────────────────────────╯
```

- プロンプトに文字を入力して Enter → 検索。検索結果で Enter → 追加（依存を含む確認画面が出ます）
- Modrinth・CurseForge・Hangar のページの URL を貼って Enter → そのプロジェクトだけを検索結果に表示します（`fern search <URL>` も同じ）
- 検索語に `sort:downloads`（並び順: `downloads` / `updated` / `newest`）、`cat:optimization`（Modrinth のカテゴリ）、`type:shader`（`resourcepack` / `shader` / `datapack`）を加えると絞り込めます
- `/` でコマンド一覧を表示し、Tab で補完します。↑↓ で入力履歴をたどれます
- 一覧でのキー: `u` 更新 / `U` 全更新 / `c` 更新確認 / `v` バージョンを選んで切り替え / `d` 削除 / `p` 固定 / `Space` 有効・無効 / `o` ブラウザで開く / `?` ヘルプ / `q` 終了
- `Ctrl+P` でコマンドパレットを開き、テーマも変更できます

### CLI

```sh
fern init -m 1.21.1 -l fabric      # 環境を作成
fern search sodium                 # 検索
fern search --category optimization --sort downloads   # カテゴリで絞り込み、ダウンロード数順に
fern add sodium iris cf:jei        # 追加 (slug / 名前 / URL / mr:x / cf:x)
fern list
fern update --check                # 更新の確認だけ
fern changelog                     # 更新がある Mod の更新内容 (fern changelog sodium で個別に)
fern update -y                     # すべて更新
fern why fabric-api                # その Mod を必要としている Mod
fern undo                          # 直前の変更を元に戻す
fern remove iris
fern pin sodium | fern unpin sodium
fern versions sodium               # この環境で使えるバージョンの一覧
fern switch sodium                 # 一覧から選んで切り替え (ダウングレード)
fern toggle lithium                # *.jar.disabled にして無効化
fern migrate 1.20.1                # Minecraft バージョンを切り替え (Mod も入れ替え)
fern migrate 1.21.1 -l neoforge -u remove   # ローダーも変更。非対応 Mod は削除
fern scan                          # mods/ の未登録 jar を取り込む
fern sync                          # fern.toml にあって手元にない jar を取得
fern -C path/to/instance list      # 別のディレクトリを対象にする
```

#### Tab 補完

`fern completion <shell>` で、シェルの補完スクリプトを出力します。シェルの設定ファイルに次の 1 行を足すと、コマンド・オプション・選択肢（ローダー名など）が Tab で補完されます。`remove` / `update` / `pin` / `unpin` / `toggle` / `versions` / `switch` / `changelog` / `why` では、導入済みの Mod 名も補完されます（`fern.toml` を直接読むので、Tab を押しても Fern は起動しません）。

```sh
eval "$(fern completion bash)"                       # bash: ~/.bashrc
eval "$(fern completion zsh)"                        # zsh: ~/.zshrc (compinit の後)
fern completion fish | source                        # fish: ~/.config/fish/config.fish
fern completion powershell | Out-String | Invoke-Expression   # PowerShell: $PROFILE
```

## バージョンの切り替え

`fern migrate <version> [-l loader]`（TUI では `/migrate <version> [loader]`）を実行すると、次のように切り替わります。

1. すべての Mod について、切り替え先のバージョン・ローダーに合う最新ファイルを探します（Modrinth に無ければ CurseForge）。古いバージョンへ戻す場合も入れ替えます
2. 入れ替える Mod、そのまま使える Mod、対応ファイルがない Mod を一覧で確認できます
3. 対応ファイルがない Mod は、無効化（既定）・削除・そのまま残す、から選べます（`-u disable|remove|keep`）
4. 置き換える前の jar と `fern.toml` を `.fern/backups/<日時>-<元のバージョン>/` に保存します。ダウンロードに失敗した場合は自動で元の状態に戻します

## 特定のバージョンに戻す（ダウングレード）

Mod・プラグインやサーバー本体を、API から取得した公開バージョンの一覧から選んで入れ替えられます。新しいバージョンを選ぶこともできます。

- **TUI**: 一覧で対象を選んで `v`。バージョン一覧が開くので、↑↓ で選んで Enter → 確認画面で `y`（`/versions <mod>` や `/versions server` でも開けます）
- **CLI**:

```sh
fern versions sodium              # 一覧 (現在のものに印)
fern switch sodium                # 番号を選んで切り替え
fern switch sodium 0.5.11         # バージョン名 (または ID) を直接指定
fern switch sodium 0.5.11 --no-pin
fern server versions              # サーバー本体のビルド一覧
fern server switch                # 番号を選んで切り替え
fern server switch 1.21.4-230     # ビルドを直接指定
```

- 一覧に出るのは、環境の Minecraft バージョンとローダーに合うものだけです（beta / alpha も含みます）
- Mod・プラグインは切り替えた後に自動で**固定**され、`update` で最新に戻されません。`fern unpin`（TUI では `p`）で解除できます
- 必要な依存が足りなくなる場合は、一緒に追加します
- サーバー本体は固定されないので、新しいビルドがあれば引き続き `↑` で知らせます。置き換えた古い本体は `.fern/backups/` に移ります
- 一覧は新しい順で、サーバー本体は最大 100 件、Hangar のプラグインは最新 25 件とリリース版 25 件です

## 更新内容と依存関係の確認

```sh
fern changelog              # 更新がある Mod すべての更新内容（TUI では /changelog）
fern changelog sodium       # 1 つだけ（入っている版より新しいものを最大 10 版）
fern why fabric-api         # その Mod を必要としている Mod（TUI では /why fabric-api）
```

- `changelog` は、入っている版から `update` で入る版までの更新内容を新しい順に表示します。CurseForge の更新内容は HTML をテキストにして表示します
- TUI では、更新がある Mod を一覧で選ぶと、詳細パネルに更新内容が出ます
- `why` は、依存をたどって手動で追加した Mod まで表示します。どの Mod からも必要とされていない依存は、削除できることを知らせます

## 変更を元に戻す

追加・更新・削除・無効化・固定・切り替え・`migrate`・`scan`・サーバー本体の導入など、環境を変える操作の前の状態を `.fern/history/` に記録します。`fern undo`（TUI では `/undo`）で、直前の変更から 1 つずつ元に戻せます。

```sh
fern undo --list            # 元に戻せる変更の一覧（TUI では /undo list）
fern undo                   # 直前の変更を確認して元に戻す
```

- 記録は最新の 20 件までです。jar はハードリンクで残すため、ほとんど容量を使いません
- 元に戻すときに不要になるファイル（変更で追加された jar など）は、削除せずに `.fern/backups/` へ移します
- 対象は Fern が管理するファイル（Mod・プラグイン・パック・サーバー本体の jar など）と `fern.toml` です。Forge のインストーラーが作るライブラリや、設定ファイルは戻りません

## リソースパック・シェーダー・データパック

Modrinth のリソースパック・シェーダー・データパックも、Mod と同じように追加・更新・削除できます（CurseForge と Hangar には対応していません）。

```sh
fern search -t shader complementary          # 種類を指定して検索（TUI では type:shader complementary）
fern add faithful-32x complementary-reimagined   # リソースパックとシェーダーは自動で判別
fern add -t datapack terralith               # データパックは種類の指定が必要（TUI では /add type:datapack terralith）
```

| 種類 | 置き場所 |
|---|---|
| リソースパック | `resourcepacks/` |
| シェーダー | `shaderpacks/`（Iris などのシェーダーローダーが必要です） |
| データパック | サーバーでは `world/datapacks/`（`server.properties` の `level-name` に従います）、クライアントでは `datapacks/` |

- データパックは Modrinth 上では Mod と同じプロジェクトとして公開されていることが多いため、`-t datapack` を付けて追加します。`https://modrinth.com/datapack/...` の URL なら指定は不要です
- クライアントにはワールドが複数あるため、データパックは `datapacks/` に置きます。ワールドの `datapacks` フォルダにコピーするか、`fern.toml` の `datapacks_dir` を書き換えてください
- リソースパックとシェーダーはクライアント用です。プラグイン環境とサーバー用の環境には追加できません
- `fern scan` は `resourcepacks/` と `shaderpacks/` にある Modrinth のパックも取り込みます
- 一覧では `rp`（リソースパック）・`shader`・`dp`（データパック）の印が付きます

## モッドパック（.mrpack）

Modrinth のモッドパック形式（`.mrpack`）を取り込んだり、環境を書き出したりできます。

```sh
fern import pack.mrpack              # 取り込む（TUI では /import pack.mrpack）
fern -C path/to/new import pack.mrpack --side server   # 新しいフォルダに、サーバー用の環境として作成
fern export                          # 書き出す（TUI では /export）
fern export -i config -o mypack.mrpack --pack-version 1.2.0   # config フォルダも同梱
```

- **取り込み**: `fern.toml` がなければ、パックの Minecraft のバージョンとローダーで環境を作ります。既存の環境に取り込む場合は、バージョンとローダーが一致している必要があります
  - ファイルはハッシュで検証してダウンロードし、`overrides/` の中身（設定ファイルなど）をコピーします。上書きされるファイルは `.fern/backups/` に退避します
  - その後 `fern scan` と同じ方法で識別し、Mod・リソースパック・シェーダー・データパックを Fern の管理対象にします
  - 用途（`side`）が決まっている環境では、その用途で使わないファイルを除きます
  - 取り込み全体を `fern undo` で 1 回で元に戻せます（コピーした設定ファイルは残ります）
- **書き出し**: Modrinth で配布されているファイルはダウンロード先として記録し、CurseForge のファイルや `-i` で指定したファイルはパックに同梱します。無効化した Mod は含めません
  - ローダーのバージョンは、サーバー本体を管理していればその版、なければ最新の安定版を記録します
  - 書き出せるのは Fabric / Quilt / Forge / NeoForge の環境です

## サーバープラグイン

ローダーにサーバーを指定すると、その環境はプラグイン用になります。jar の置き場所は既定で `plugins/` です。

```sh
fern init -m 1.21.1 -l paper      # TUI では作成画面で「paper  (プラグイン)」を選ぶ
fern add luckperms
```

| 環境 | 対象になるプラグイン |
|---|---|
| `paper` | Paper / Spigot / Bukkit 用 |
| `purpur` | Purpur / Paper / Spigot / Bukkit 用 |
| `spigot` | Spigot / Bukkit 用 |
| `folia` | Folia 対応を明記したものだけ |
| `waterfall` | Waterfall / BungeeCord 用 |
| `bukkit` / `sponge` / `velocity` / `bungeecord` | それぞれ専用のもの |

- プラグインは Modrinth を優先し、見つからないときは [Hangar](https://hangar.papermc.io/)（PaperMC 公式の配布サイト）を使います。CurseForge は使いません
  - Hangar が使えるのは `paper` / `purpur` / `velocity` / `waterfall` の環境です
  - Hangar を指定して追加するときは `hg:<slug>` か Hangar の URL を使います。検索は `fern search -s hg <語>` です
  - Velocity / Waterfall 用は Minecraft のバージョンではなくプロキシのバージョンで公開されているため、Minecraft のバージョンでは絞り込みません
- Mod 環境とプラグイン環境の間では `migrate` できません。別のフォルダに環境を作ってください（Minecraft バージョンの切り替えはできます）

## サーバー用の Mod 環境

Fabric / Forge などで Mod サーバーを動かすときは、用途を `server` にすると、Modrinth でクライアント専用とされている Mod（Sodium、Iris など）を検索結果から外し、追加もしません。必須の依存がクライアント専用の場合も入れずに知らせます。

```sh
fern init -m 1.21.1 -l fabric --side server   # TUI では作成画面の「用途」で選ぶ
fern side server                              # 既存の環境を切り替える（none で解除）
```

- サーバー本体も Fern で管理できます（[サーバー本体の管理](#サーバー本体の管理)）
- 既存の環境を `server` に切り替えたときや `fern scan` で取り込んだときは、入っているクライアント専用 Mod を警告します（自動では削除しません）
- 逆に `client` にすると、サーバー専用の Mod を除外します
- 判定には Modrinth の情報を使います。CurseForge の Mod は判定できないため、そのまま入ります

## サーバー本体の管理

サーバー環境では、Mod やプラグインに加えてサーバー本体も管理できます。本体は環境のフォルダ（`fern.toml` と同じ場所）に置かれ、`fern.toml` の `[server]` に記録されます。

```sh
fern server            # 状態と更新の有無（TUI では /server）
fern server install    # 最新の安定版を導入（/server install）
fern server update     # 新しいビルドに更新（/server update）
fern server switch     # ビルド一覧から選んで切り替え（一覧で v）
fern server start      # サーバーを起動（/server start）
fern server remove     # 管理対象から外す（ファイルはバックアップへ移動）
```

| 環境 | 入手元 | 方式 |
|---|---|---|
| `paper` / `folia` / `velocity` / `waterfall` | PaperMC | jar をダウンロード (SHA-256 で検証) |
| `purpur` | PurpurMC | jar をダウンロード (MD5 で検証) |
| `sponge` | SpongeVanilla の推奨ビルド | jar をダウンロード (SHA-1 で検証) |
| `bungeecord` | md-5 の Jenkins の最新成功ビルド | jar をダウンロード |
| `fabric` | Fabric のサーバーランチャー | jar をダウンロード (初回起動時に本体とライブラリを取得) |
| `forge` / `neoforge` / `quilt` | 各公式のインストーラー | インストーラーを Java で実行 (**Java が必要**) |
| `spigot` / `bukkit` | — | jar が配布されていないため管理しません (互換の `paper` を推奨) |

- 安定版を優先します。`fern config prerelease on` にすると beta / 開発版も対象になります
- 更新すると、古い本体は `.fern/backups/` に移ります。失敗した場合は元に戻します
- `fern migrate` では本体も切り替え先のバージョン・ローダーに入れ替えます。切り替え先に本体のビルドがない場合は切り替えません
- `fern sync` は、本体のファイルがなければ `fern.toml` の記録どおりに入れ直します
- Forge / NeoForge の `user_jvm_args.txt`（メモリ設定など）は書き換えません
- Mod 環境で本体を導入すると、用途が自動で `server` になります
- `fern server start` は、Java でサーバーを起動し、止まるまでその端末で動かします。停止はサーバーのコンソールで `stop` と入力するか Ctrl+C です（Fern は Ctrl+C でサーバーを強制終了せず、サーバー自身にワールドを保存させてから止めます）
  - 初回は Minecraft の EULA（https://aka.ms/MinecraftEULA ）への同意を確認し、同意すると `eula.txt` を `eula=true` にします。`--accept-eula` を付けると確認しません
  - メモリは `-m 4G` か `fern config server-memory 4G` で指定します（`-Xms` と `-Xmx` に渡します）。Forge / NeoForge の 1.17 以降は `run.sh` / `run.bat` で起動するため、メモリは `user_jvm_args.txt` で設定してください
  - TUI の `/server start` は、サーバーが止まるまで TUI を中断して端末をサーバーに渡します
- 起動コマンドは `fern server` でも確認できます

## CurseForge

CurseForge API には API キーが必要です（[CurseForge for Studios](https://console.curseforge.com/) で取得できます）。

```sh
fern config curseforge-key <KEY>   # または環境変数 FERN_CURSEFORGE_API_KEY / TUI の /cf-key
```

キーがなければ Modrinth だけを使います。作者が外部ツールからのダウンロードを許可していないファイルは自動では取得せず、配布ページの URL を表示します。

## 設定

- `fern.toml`: 環境ごとのマニフェスト（Minecraft のバージョン、ローダー、Mod 一覧）
- `~/.config/fern/config.toml`: CurseForge API キー、`allow_prerelease`（`fern config prerelease on`）、`auto_update`（`fern config auto-update on`）、`language`（`fern config language ja`）、`server_memory`（`fern config server-memory 4G`）

設定は `fern config` で一覧を表示し、`fern config <key> <value>` で変更します。TUI では `/config` と `/config <key> <value>` が同じ働きをします。

```sh
fern config                       # 一覧（TUI では /config）
fern config prerelease on         # 変更（TUI では /config prerelease on）
```

| key | 値 | 内容 |
|---|---|---|
| `curseforge-key` | API キー（空で削除） | CurseForge API キー |
| `prerelease` | `on` / `off` | beta / alpha を対象にする |
| `auto-update` | `on` / `off` | TUI の起動時に Fern 自体を自動更新する（単体バイナリのみ） |
| `language` | `ja` / `en` / `auto` | 表示言語（[詳しく](#表示言語)） |
| `server-memory` | `4G` など / `none` | `fern server start` で割り当てるメモリ（`none` で Java の既定） |

リリース版があればリリース版を選び、なければ beta / alpha を使います。

### 表示言語

画面（TUI、CLI のメッセージ、ヘルプ）は日本語と英語で表示できます。既定では OS のロケールに合わせ、`LANG`（または `LC_ALL` / `LC_MESSAGES`）が `ja` で始まれば日本語、それ以外は英語になります。

```sh
fern config language ja     # または en。auto で OS に合わせる設定に戻す（TUI では /config language ja）
FERN_LANG=en fern           # その回だけ切り替える（設定より優先）
```

TUI で変更した場合は、次回の起動から反映されます。

## 開発

```sh
uv run pytest
```

### バイナリのビルド

[PyInstaller](https://pyinstaller.org/) で単一の実行ファイルを作ります。ビルドした OS 向けのバイナリができます。

```sh
uv run --group build pyinstaller --noconfirm --clean fern.spec   # → dist/fern
```

`v*` のタグを push すると、GitHub Actions が Linux / macOS / Windows 向けにビルドしてリリースに添付します。
