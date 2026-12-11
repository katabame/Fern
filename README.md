# 🌿 Fern

ターミナルで Minecraft の Mod 環境やサーバーのプラグイン環境を管理するツールです。btop 風のパネル UI と、Claude Code 風のプロンプト（スラッシュコマンド補完つき）で操作します。

- **入手先**: Modrinth を優先し、見つからないときや対応ファイルがないときだけ CurseForge（Mod）や Hangar（プラグイン）を使います
- **依存関係**: 必須の依存 Mod を自動で追加し、不要になった依存は削除時に提案します
- **更新**: 一括チェックと更新。バージョンの固定 (pin) もできます。ダウングレードはしません
- **バージョン切り替え**: Minecraft のバージョンやローダーを後から変更できます。Mod は切り替え先に合うファイルに入れ替わり、失敗したら自動で元に戻ります
- **既存環境の取り込み**: `mods/` にある jar を、SHA-1 (Modrinth) と fingerprint (CurseForge) で識別します
- **共有**: `fern.toml` を配れば、`fern sync` で同じ環境を再現できます
- 対応ローダー: Fabric / Forge / NeoForge / Quilt（Quilt 環境では Fabric 用 Mod も対象になります）
- **サーバープラグイン**: Paper / Purpur / Folia / Spigot / Bukkit / Sponge / Velocity / BungeeCord / Waterfall（[詳しく](#サーバープラグイン)）
- **サーバー用 Mod 環境**: クライアント専用の Mod を除外できます（[詳しく](#サーバー用の-mod-環境)）

## インストール

```sh
uv tool install .        # または: uv run fern
```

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
- `/` でコマンド一覧を表示し、Tab で補完します。↑↓ で入力履歴をたどれます
- 一覧でのキー: `u` 更新 / `U` 全更新 / `c` 更新確認 / `d` 削除 / `p` 固定 / `Space` 有効・無効 / `o` ブラウザで開く / `?` ヘルプ / `q` 終了
- `Ctrl+P` でコマンドパレットを開き、テーマも変更できます

### CLI

```sh
fern init -m 1.21.1 -l fabric      # 環境を作成
fern search sodium                 # 検索
fern add sodium iris cf:jei        # 追加 (slug / 名前 / URL / mr:x / cf:x)
fern list
fern update --check                # 更新の確認だけ
fern update -y                     # すべて更新
fern remove iris
fern pin sodium | fern unpin sodium
fern toggle lithium                # *.jar.disabled にして無効化
fern migrate 1.20.1                # Minecraft バージョンを切り替え (Mod も入れ替え)
fern migrate 1.21.1 -l neoforge -u remove   # ローダーも変更。非対応 Mod は削除
fern scan                          # mods/ の未登録 jar を取り込む
fern sync                          # fern.toml にあって手元にない jar を取得
fern -C path/to/instance list      # 別のディレクトリを対象にする
```

## バージョンの切り替え

`fern migrate <version> [-l loader]`（TUI では `/migrate <version> [loader]`）を実行すると、次のように切り替わります。

1. すべての Mod について、切り替え先のバージョン・ローダーに合う最新ファイルを探します（Modrinth に無ければ CurseForge）。古いバージョンへ戻す場合も入れ替えます
2. 入れ替える Mod、そのまま使える Mod、対応ファイルがない Mod を一覧で確認できます
3. 対応ファイルがない Mod は、無効化（既定）・削除・そのまま残す、から選べます（`-u disable|remove|keep`）
4. 置き換える前の jar と `fern.toml` を `.fern/backups/<日時>-<元のバージョン>/` に保存します。ダウンロードに失敗した場合は自動で元の状態に戻します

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

- 既存の環境を `server` に切り替えたときや `fern scan` で取り込んだときは、入っているクライアント専用 Mod を警告します（自動では削除しません）
- 逆に `client` にすると、サーバー専用の Mod を除外します
- 判定には Modrinth の情報を使います。CurseForge の Mod は判定できないため、そのまま入ります

## CurseForge

CurseForge API には API キーが必要です（[CurseForge for Studios](https://console.curseforge.com/) で取得できます）。

```sh
fern config curseforge-key <KEY>   # または環境変数 FERN_CURSEFORGE_API_KEY / TUI の /cf-key
```

キーがなければ Modrinth だけを使います。作者が外部ツールからのダウンロードを許可していないファイルは自動では取得せず、配布ページの URL を表示します。

## 設定

- `fern.toml`: 環境ごとのマニフェスト（Minecraft のバージョン、ローダー、Mod 一覧）
- `~/.config/fern/config.toml`: CurseForge API キー、`allow_prerelease`（`fern config prerelease on`）

リリース版があればリリース版を選び、なければ beta / alpha を使います。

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
