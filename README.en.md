# 🌿 Fern

[日本語](README.md) | English

A terminal tool for managing Minecraft mod setups and server plugin setups. You drive it from a btop-style panel UI and a Claude Code-style prompt with slash-command completion.

Fern's interface is available in English and Japanese ([more](#language)).

- **Sources**: Modrinth first. CurseForge (mods) or Hangar (plugins) is used only when Modrinth doesn't have the project or a matching file
- **Dependencies**: required dependencies are added automatically, and dependencies nothing needs any more are offered for removal
- **Updates**: check and update everything at once, or pin versions. Updates never downgrade on their own
- **Downgrades**: replace a mod, a plugin or the server software with a version picked from the published list ([more](#going-back-to-a-specific-version-downgrade))
- **Migration**: change the Minecraft version or loader later. Mods are swapped for files that fit the new target, and everything is rolled back if something fails
- **Importing existing setups**: jars already in `mods/` are identified by SHA-1 (Modrinth) and fingerprint (CurseForge)
- **Sharing**: hand out `fern.toml`, and `fern sync` rebuilds the same setup
- Loaders: Fabric / Forge / NeoForge / Quilt (Quilt setups can use Fabric mods too)
- **Server plugins**: Paper / Purpur / Folia / Spigot / Bukkit / Sponge / Velocity / BungeeCord / Waterfall ([more](#server-plugins))
- **Server-side mod setups**: client-only mods can be left out ([more](#server-side-mod-setups))
- **Server software**: install and update Paper, Fabric, Forge and other server software too ([more](#managing-the-server-software))

## Installation

```sh
uv tool install .        # or: uv run fern
```

Running from source needs Python 3.15 or later. uv fetches it for you if it isn't installed.

### Standalone binaries

Standalone binaries that don't need Python (Linux / macOS / Windows) are on the [Releases](https://github.com/katabame/Fern/releases) page. Rename the downloaded file to `fern` (`fern.exe` on Windows) and put it in a folder on your PATH.

- **Linux / macOS**: make it executable.

  ```sh
  chmod +x fern
  ```

- **macOS**: the binary isn't signed, so Gatekeeper blocks it on first launch. Allow it in "System Settings → Privacy & Security", or remove the quarantine attribute:

  ```sh
  xattr -d com.apple.quarantine fern
  ```

- **Windows**: if SmartScreen warns you, choose "More info" → "Run anyway".

#### Updating Fern itself

The standalone binary can update itself (from v0.4.0; replace older versions by hand once).

```sh
fern self-update            # update to the latest release (TUI: /self-update)
fern self-update --check    # only check
fern config auto-update on  # update automatically when the TUI starts
```

- The TUI checks for a new release at startup and mentions it in the activity panel (GitHub is asked at every start)
- The downloaded binary is verified against the SHA-256 recorded in the release before it replaces the old one. The new version takes effect on the next start
- If the binary lives somewhere you can't write to (such as `/usr/local/bin`), run the update as a user who can, or update by hand
- If you installed from source (`uv tool install .`), run `git pull` in the repository and then `uv tool install --reinstall .`

## Usage

```sh
cd ~/.minecraft          # an instance or server directory
fern                     # start the TUI (shows a setup screen if there's no fern.toml)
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

- Type in the prompt and press Enter to search. Press Enter on a search result to add it (a confirmation screen lists the dependencies too)
- Paste a Modrinth, CurseForge or Hangar page URL and press Enter to get just that project as the search result (`fern search <URL>` does the same)
- `/` lists the commands, Tab completes them, and ↑↓ walks through your input history
- Keys in the lists: `u` update / `U` update all / `c` check for updates / `v` pick a version / `d` remove / `p` pin / `Space` enable or disable / `o` open in browser / `?` help / `q` quit
- `Ctrl+P` opens the command palette, where you can also change the theme

### CLI

```sh
fern init -m 1.21.1 -l fabric      # create a setup
fern search sodium                 # search
fern add sodium iris cf:jei        # add (slug / name / URL / mr:x / cf:x)
fern list
fern update --check                # only check for updates
fern update -y                     # update everything
fern remove iris
fern pin sodium | fern unpin sodium
fern versions sodium               # versions usable in this setup
fern switch sodium                 # pick one from the list and switch (downgrade)
fern toggle lithium                # disable by renaming to *.jar.disabled
fern migrate 1.20.1                # switch Minecraft version (mods are swapped too)
fern migrate 1.21.1 -l neoforge -u remove   # change the loader too; remove mods with no matching file
fern scan                          # import unregistered jars in mods/
fern sync                          # download jars listed in fern.toml but missing locally
fern -C path/to/instance list      # work on another directory
```

#### Tab completion

`fern completion <shell>` prints a completion script for your shell. Add one of these lines to your shell's startup file and Tab completes commands, options and choices such as loader names. `remove` / `update` / `pin` / `unpin` / `toggle` / `versions` / `switch` also complete the installed mods (read straight from `fern.toml`, so pressing Tab doesn't start Fern).

```sh
eval "$(fern completion bash)"                       # bash: ~/.bashrc
eval "$(fern completion zsh)"                        # zsh: ~/.zshrc (after compinit)
fern completion fish | source                        # fish: ~/.config/fish/config.fish
fern completion powershell | Out-String | Invoke-Expression   # PowerShell: $PROFILE
```

## Migrating to another version

`fern migrate <version> [-l loader]` (TUI: `/migrate <version> [loader]`) switches a setup like this:

1. For every mod, it looks for the newest file that fits the target version and loader (CurseForge if Modrinth has none). Mods are swapped even when going back to an older version
2. You see which mods will be replaced, which work as they are, and which have no matching file
3. Mods with no matching file can be disabled (default), removed, or left as they are (`-u disable|remove|keep`)
4. The jars being replaced and `fern.toml` are saved to `.fern/backups/<date>-<old version>/`. If a download fails, everything is put back automatically

## Going back to a specific version (downgrade)

Mods, plugins and the server software can be replaced with a version picked from the list the APIs publish. Newer versions can be picked too.

- **TUI**: select the item in the list and press `v`. A version list opens: pick one with ↑↓, press Enter, then `y` on the confirmation screen (`/versions <mod>` or `/versions server` opens it too)
- **CLI**:

```sh
fern versions sodium              # list (the current one is marked)
fern switch sodium                # pick by number and switch
fern switch sodium 0.5.11         # name the version (or its ID) directly
fern switch sodium 0.5.11 --no-pin
fern server versions              # builds of the server software
fern server switch                # pick by number and switch
fern server switch 1.21.4-230     # name the build directly
```

- Only versions that fit the setup's Minecraft version and loader are listed (beta / alpha included)
- Mods and plugins are **pinned** after switching, so `update` won't bring them back to the latest. Unpin with `fern unpin` (`p` in the TUI)
- Missing required dependencies are added along with it
- The server software isn't pinned, so a newer build is still announced with `↑`. The replaced server files go to `.fern/backups/`
- Lists are newest first: up to 100 builds for server software; for Hangar plugins, the 25 newest versions plus 25 releases

## Server plugins

Choosing a server as the loader makes the setup a plugin setup. Jars go to `plugins/` by default.

```sh
fern init -m 1.21.1 -l paper      # in the TUI, choose "paper  (plugins)" on the setup screen
fern add luckperms
```

| Setup | Plugins it uses |
|---|---|
| `paper` | for Paper / Spigot / Bukkit |
| `purpur` | for Purpur / Paper / Spigot / Bukkit |
| `spigot` | for Spigot / Bukkit |
| `folia` | only those that state Folia support |
| `waterfall` | for Waterfall / BungeeCord |
| `bukkit` / `sponge` / `velocity` / `bungeecord` | their own plugins only |

- Plugins come from Modrinth first, then [Hangar](https://hangar.papermc.io/) (PaperMC's official plugin site). CurseForge isn't used
  - Hangar is available for `paper` / `purpur` / `velocity` / `waterfall` setups
  - To add from Hangar explicitly, use `hg:<slug>` or a Hangar URL. To search it: `fern search -s hg <words>`
  - Velocity / Waterfall plugins are published against proxy versions rather than Minecraft versions, so they aren't filtered by Minecraft version
- You can't `migrate` between a mod setup and a plugin setup; create a new setup in another folder (changing the Minecraft version works)

## Server-side mod setups

When running a mod server with Fabric, Forge and so on, set the setup's side to `server`. Mods that Modrinth marks as client-only (Sodium, Iris, …) are then left out of search results and never added. If a required dependency is client-only, it isn't installed and you are told.

```sh
fern init -m 1.21.1 -l fabric --side server   # in the TUI, choose it under "Side" on the setup screen
fern side server                              # change an existing setup (none to clear)
```

- Fern can manage the server software too ([Managing the server software](#managing-the-server-software))
- When you switch an existing setup to `server`, or import with `fern scan`, installed client-only mods are flagged (not removed)
- Setting `client` instead leaves out server-only mods
- This uses Modrinth's data. CurseForge mods can't be checked, so they are installed as usual

## Managing the server software

In a server setup, Fern can manage the server software as well as the mods or plugins. It lives in the setup folder (next to `fern.toml`) and is recorded under `[server]` in `fern.toml`.

```sh
fern server            # status and available updates (TUI: /server)
fern server install    # install the latest stable build (/server install)
fern server update     # update to a newer build (/server update)
fern server switch     # pick a build from the list (v in the list)
fern server remove     # stop managing it (its files go to a backup folder)
```

| Setup | Source | How |
|---|---|---|
| `paper` / `folia` / `velocity` / `waterfall` | PaperMC | download the jar (verified with SHA-256) |
| `purpur` | PurpurMC | download the jar (verified with MD5) |
| `sponge` | SpongeVanilla recommended builds | download the jar (verified with SHA-1) |
| `bungeecord` | latest successful build on md-5's Jenkins | download the jar |
| `fabric` | Fabric server launcher | download the jar (fetches the server and libraries on first start) |
| `forge` / `neoforge` / `quilt` | each project's official installer | run the installer with Java (**Java required**) |
| `spigot` / `bukkit` | — | not managed, because no jar is published (`paper` is a compatible alternative) |

- Stable builds come first. With `fern config prerelease on`, beta / development builds are used too
- On update, the old server files move to `.fern/backups/`, and are put back if the update fails
- `fern migrate` swaps the server software for the target version and loader too. If the target has no server build, the migration doesn't happen
- `fern sync` reinstalls the server software as recorded in `fern.toml` if its files are missing
- Forge / NeoForge's `user_jvm_args.txt` (memory settings and so on) is never overwritten
- Installing server software in a mod setup sets its side to `server` automatically
- Accepting the Minecraft EULA (`eula.txt`) and starting the server are up to you. `fern server` shows the launch command

## CurseForge

The CurseForge API needs an API key (get one from [CurseForge for Studios](https://console.curseforge.com/)).

```sh
fern config curseforge-key <KEY>   # or the FERN_CURSEFORGE_API_KEY environment variable / /cf-key in the TUI
```

Without a key, only Modrinth is used. Files whose authors don't allow downloads from third-party tools aren't fetched automatically; Fern shows the download page URL instead.

## Configuration

- `fern.toml`: the per-setup manifest (Minecraft version, loader, installed mods)
- `~/.config/fern/config.toml`: CurseForge API key, `allow_prerelease` (`fern config prerelease on`), `auto_update` (`fern config auto-update on`), `language` (`fern config language en`)

`fern config` lists the settings, and `fern config <key> <value>` changes one. In the TUI, `/config` and `/config <key> <value>` do the same.

```sh
fern config                       # list (TUI: /config)
fern config prerelease on         # change (TUI: /config prerelease on)
```

| key | Value | What it does |
|---|---|---|
| `curseforge-key` | API key (empty to remove) | CurseForge API key |
| `prerelease` | `on` / `off` | Consider beta / alpha versions |
| `auto-update` | `on` / `off` | Update Fern itself when the TUI starts (standalone binary only) |
| `language` | `ja` / `en` / `auto` | Display language ([more](#language)) |

Release versions are preferred; beta / alpha are used only when there's no release.

### Language

Fern shows its interface (TUI, CLI messages, help) in English or Japanese. By default it follows the OS locale: Japanese if `LANG` (or `LC_ALL` / `LC_MESSAGES`) starts with `ja`, English otherwise.

```sh
fern config language en     # or ja; auto follows the OS again (TUI: /config language en)
FERN_LANG=ja fern           # for one run; takes precedence over the setting
```

A change made in the TUI takes effect the next time Fern starts.

## Development

```sh
uv run pytest
```

### Building the binary

[PyInstaller](https://pyinstaller.org/) builds a single executable for the OS it runs on.

```sh
uv run --group build pyinstaller --noconfirm --clean fern.spec   # → dist/fern
```

Pushing a `v*` tag makes GitHub Actions build Linux / macOS / Windows binaries and attach them to the release.
