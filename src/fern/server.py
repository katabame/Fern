"""Server software: find the newest build of Paper, Fabric, Forge, … for an environment.

Two kinds of software:
  * downloaded: the published jar is the server (Paper, Folia, Purpur, Velocity, Waterfall,
    BungeeCord, SpongeVanilla, and Fabric's server launcher)
  * installer: an installer jar is run with Java and lays out the server (Forge, NeoForge, Quilt)
Spigot and Bukkit are not published as jars at all (they have to be built with BuildTools),
so they aren't managed.
"""

import asyncio
import os
import re
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Any

import httpx

from fern.manifest import ServerInstall
from fern.sources import SourceError
from fern.i18n import tr

FILL = "https://fill.papermc.io/v3"
PURPUR = "https://api.purpurmc.org/v2/purpur"
FABRIC_META = "https://meta.fabricmc.net/v2"
QUILT_META = "https://meta.quiltmc.org/v3"
BUNGEE_JOB = "https://ci.md-5.net/job/BungeeCord"
SPONGE = "https://dl-api.spongepowered.org/v2/groups/org.spongepowered/artifacts/spongevanilla"
FORGE_PROMOTIONS = "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json"
FORGE_MAVEN = "https://maven.minecraftforge.net/net/minecraftforge/forge"
# The CreeperHost mirror carries the same artifacts, for when maven.neoforged.net can't be
# reached (the installer itself still downloads its libraries from maven.neoforged.net).
NEOFORGE_MAVENS = (
    "https://maven.neoforged.net/releases/net/neoforged/neoforge",
    "https://maven.creeperhost.net/net/neoforged/neoforge",
)

PAPER_PROJECTS = ("paper", "folia", "velocity", "waterfall")
PROXIES = ("velocity", "waterfall", "bungeecord")
INSTALLER_SOFTWARE = ("forge", "neoforge", "quilt")
SUPPORTED = (*PAPER_PROJECTS, "purpur", "bungeecord", "sponge", "fabric", *INSTALLER_SOFTWARE)
UNMANAGED = {
    "spigot": tr('Spigot は jar が配布されていないため管理できません (BuildTools でビルドが必要)。互換の paper の利用を検討してください'),
    "bukkit": tr('Bukkit は jar が配布されていないため管理できません (BuildTools でビルドが必要)。互換の paper の利用を検討してください'),
}
HOMEPAGES = {
    "paper": "https://papermc.io/software/paper",
    "folia": "https://papermc.io/software/folia",
    "velocity": "https://papermc.io/software/velocity",
    "waterfall": "https://papermc.io/software/waterfall",
    "purpur": "https://purpurmc.org/",
    "bungeecord": "https://www.spigotmc.org/wiki/bungeecord/",
    "sponge": "https://spongepowered.org/",
    "fabric": "https://fabricmc.net/use/server/",
    "forge": "https://files.minecraftforge.net/",
    "neoforge": "https://neoforged.net/",
    "quilt": "https://quiltmc.org/",
}
INSTALLER_TIMEOUT = 15 * 60
# files an installer writes that hold the user's own settings: never replaced or backed up
USER_FILES = ("user_jvm_args.txt",)


def unsupported_reason(software: str) -> str | None:
    if software in UNMANAGED:
        return UNMANAGED[software]
    if software not in SUPPORTED:
        return tr('{software} のサーバー本体は管理できません', software=software)
    return None


def version_key(s: str) -> tuple[int, ...]:
    """Rough ordering for build ids: "52.1.20" < "52.1.21", "1.21.1 #133" < "1.21.1 #140"."""
    return tuple(int(n) for n in re.findall(r"\d+", s))


def find_java() -> str | None:
    if home := os.environ.get("JAVA_HOME"):
        for name in ("java", "java.exe"):
            if (p := Path(home) / "bin" / name).exists():
                return str(p)
    return shutil.which("java")


async def _json(client: httpx.AsyncClient, url: str, params: dict | None = None) -> Any:
    try:
        r = await client.get(url, params=params)
    except httpx.HTTPError as e:
        raise SourceError(tr('{host} への接続に失敗しました: {e}', host=httpx.URL(url).host, e=e)) from e
    if r.status_code == 404:
        return None
    if r.status_code >= 400:
        raise SourceError(tr('{host} エラー {status_code}', host=httpx.URL(url).host, status_code=r.status_code))
    return r.json()


async def _text(client: httpx.AsyncClient, url: str) -> str | None:
    try:
        r = await client.get(url)
    except httpx.HTTPError as e:
        raise SourceError(tr('{host} への接続に失敗しました: {e}', host=httpx.URL(url).host, e=e)) from e
    return r.text if r.status_code < 400 else None


async def latest(
    client: httpx.AsyncClient, software: str, minecraft: str, prerelease: bool = False
) -> ServerInstall | None:
    """The newest build for ``minecraft`` (stable ones first), or None if there is none."""
    if why := unsupported_reason(software):
        raise SourceError(why)
    if software in ("paper", "folia"):
        return await _fill(client, software, minecraft, prerelease)
    if software in ("velocity", "waterfall"):
        return await _fill_proxy(client, software, prerelease)
    resolver = {
        "purpur": _purpur, "bungeecord": _bungeecord, "sponge": _sponge, "fabric": _fabric,
        "forge": _forge, "neoforge": _neoforge, "quilt": _quilt,
    }[software]
    return await resolver(client, minecraft, prerelease)


# --- PaperMC (Fill API v3) ----------------------------------------------------


def _fill_pick(software: str, version: str, builds: list[dict], prerelease: bool) -> ServerInstall | None:
    """Builds come newest first."""
    usable = [b for b in builds if "server:default" in (b.get("downloads") or {})]
    stable = [b for b in usable if b.get("channel") in ("STABLE", "RECOMMENDED")]
    build = (usable if prerelease else stable or usable or [None])[0]
    if not build:
        return None
    dl = build["downloads"]["server:default"]
    return ServerInstall(
        software=software,
        version=f"{version} #{build['id']}",
        build=f"{version}-{build['id']}",
        url=dl["url"],
        filename=dl["name"],
        hashes={"sha256": dl["checksums"]["sha256"]} if (dl.get("checksums") or {}).get("sha256") else {},
        release_type="release" if build.get("channel") in ("STABLE", "RECOMMENDED") else "beta",
    )


async def _fill(client, project: str, minecraft: str, prerelease: bool) -> ServerInstall | None:
    builds = await _json(client, f"{FILL}/projects/{project}/versions/{minecraft}/builds")
    return _fill_pick(project, minecraft, builds or [], prerelease)


async def _fill_proxy(client, project: str, prerelease: bool) -> ServerInstall | None:
    """Proxies are versioned on their own (Velocity 3.4, …), not by Minecraft version."""
    data = await _json(client, f"{FILL}/projects/{project}") or {}
    versions = [*group for group in (data.get("versions") or {}).values()]  # newest first
    if not prerelease:
        versions = [v for v in versions if "SNAPSHOT" not in v.upper()] or versions
    for version in versions[:5]:
        builds = await _json(client, f"{FILL}/projects/{project}/versions/{version}/builds")
        if found := _fill_pick(project, version, builds or [], prerelease):
            return found
    return None


# --- other downloaded servers -------------------------------------------------


async def _purpur(client, minecraft: str, prerelease: bool) -> ServerInstall | None:
    data = await _json(client, f"{PURPUR}/{minecraft}")
    build = ((data or {}).get("builds") or {}).get("latest")
    if not build:
        return None
    info = await _json(client, f"{PURPUR}/{minecraft}/{build}") or {}
    return ServerInstall(
        software="purpur",
        version=f"{minecraft} #{build}",
        build=f"{minecraft}-{build}",
        url=f"{PURPUR}/{minecraft}/{build}/download",
        filename=f"purpur-{minecraft}-{build}.jar",
        hashes={"md5": info["md5"]} if info.get("md5") else {},
    )


async def _bungeecord(client, minecraft: str, prerelease: bool) -> ServerInstall | None:
    data = await _json(client, f"{BUNGEE_JOB}/lastSuccessfulBuild/api/json", {"tree": "number"})
    if not data:
        return None
    n = data["number"]
    return ServerInstall(
        software="bungeecord",
        version=f"#{n}",
        build=str(n),
        url=f"{BUNGEE_JOB}/{n}/artifact/bootstrap/target/BungeeCord.jar",
        filename="BungeeCord.jar",
    )


async def _sponge(client, minecraft: str, prerelease: bool) -> ServerInstall | None:
    params = {"tags": f"minecraft:{minecraft}", "limit": 1}
    found = await _json(client, f"{SPONGE}/versions", {**params, "recommended": "true"})
    release_type = "release"
    if not (found or {}).get("artifacts"):
        found = await _json(client, f"{SPONGE}/versions", params)
        release_type = "beta"
    artifacts = list((found or {}).get("artifacts") or {})
    if not artifacts:
        return None
    version = artifacts[0]
    info = await _json(client, f"{SPONGE}/versions/{version}") or {}
    asset = next(
        (a for a in info.get("assets", []) if a.get("classifier") == "universal" and a.get("extension") == "jar"), None
    )
    if not asset:
        return None
    return ServerInstall(
        software="sponge",
        version=version,
        build=version,
        url=asset["downloadUrl"],
        filename=asset["downloadUrl"].rsplit("/", 1)[1],
        hashes={"sha1": asset["sha1"]} if asset.get("sha1") else {},
        release_type=release_type,
    )


async def _fabric(client, minecraft: str, prerelease: bool) -> ServerInstall | None:
    loaders = await _json(client, f"{FABRIC_META}/versions/loader/{minecraft}") or []
    loader = next((l["loader"] for l in loaders if prerelease or l["loader"].get("stable")), None)
    installers = await _json(client, f"{FABRIC_META}/versions/installer") or []
    installer = next((i for i in installers if i.get("stable")), installers[0] if installers else None)
    if not loader or not installer:
        return None
    lv, iv = loader["version"], installer["version"]
    return ServerInstall(
        software="fabric",
        version=f"loader {lv}",
        build=f"{lv}+{iv}",
        # the launcher fetches the vanilla server and libraries on first start
        url=f"{FABRIC_META}/versions/loader/{minecraft}/{lv}/{iv}/server/jar",
        filename=f"fabric-server-mc.{minecraft}-loader.{lv}-launcher.{iv}.jar",
        release_type="release" if loader.get("stable") else "beta",
    )


# --- installer-based servers --------------------------------------------------


async def _forge(client, minecraft: str, prerelease: bool) -> ServerInstall | None:
    promos = ((await _json(client, FORGE_PROMOTIONS)) or {}).get("promos", {})
    recommended, newest = promos.get(f"{minecraft}-recommended"), promos.get(f"{minecraft}-latest")
    version = (newest if prerelease else recommended) or recommended or newest
    if not version:
        return None
    full = f"{minecraft}-{version}"
    url = f"{FORGE_MAVEN}/{full}/forge-{full}-installer.jar"
    sha1 = await _text(client, url + ".sha1")
    return ServerInstall(
        software="forge",
        version=version,
        build=version,
        url=url,
        filename=f"forge-{full}-installer.jar",
        hashes={"sha1": sha1.split()[0]} if sha1 and sha1.strip() else {},
        installer=["--installServer"],
        release_type="release" if version == recommended else "beta",
    )


def neoforge_prefix(minecraft: str) -> str:
    """NeoForge versions follow Minecraft: 1.21.1 -> 21.1.x, 1.21 -> 21.0.x, 26.1.2 -> 26.1.2.x, 26.4 -> 26.4.0.x."""
    parts = minecraft.split(".")
    if parts[0] == "1":
        return f"{parts[1]}.{parts[2] if len(parts) > 2 else 0}."
    return ".".join((parts + ["0", "0"])[:3]) + "."


async def _neoforge(client, minecraft: str, prerelease: bool) -> ServerInstall | None:
    metadata, base, errors = None, "", []
    for base in NEOFORGE_MAVENS:
        try:
            metadata = await _text(client, f"{base}/maven-metadata.xml")
        except SourceError as e:
            errors.append(str(e))
            continue
        if metadata:
            break
    if not metadata:
        raise SourceError(errors[0] if errors else tr('NeoForge のバージョン一覧を取得できませんでした'))
    prefix = neoforge_prefix(minecraft)
    versions = [v for v in re.findall(r"<version>([^<]+)</version>", metadata) if v.startswith(prefix)]
    if not versions:
        return None
    stable = [v for v in versions if "beta" not in v and "alpha" not in v]
    version = max(versions if prerelease or not stable else stable, key=version_key)
    url = f"{base}/{version}/neoforge-{version}-installer.jar"
    sha1 = await _text(client, url + ".sha1")
    return ServerInstall(
        software="neoforge",
        version=version,
        build=version,
        url=url,
        filename=f"neoforge-{version}-installer.jar",
        hashes={"sha1": sha1.split()[0]} if sha1 and sha1.strip() else {},
        installer=["--install-server"],
        release_type="release" if version in stable else "beta",
    )


async def _quilt(client, minecraft: str, prerelease: bool) -> ServerInstall | None:
    loaders = await _json(client, f"{QUILT_META}/versions/loader/{minecraft}") or []
    names = [l["loader"]["version"] for l in loaders]  # not sorted
    stable = [v for v in names if not re.search(r"beta|pre|rc", v)]
    candidates = names if prerelease else stable or names
    version = max(candidates, key=version_key) if candidates else None
    installers = await _json(client, f"{QUILT_META}/versions/installer") or []
    if not version or not installers:
        return None
    inst = installers[0]
    return ServerInstall(
        software="quilt",
        version=f"loader {version}",
        build=version,
        url=inst["url"],
        filename=inst["url"].rsplit("/", 1)[1],
        hashes={"sha256": inst["hashes"]["sha256"]} if (inst.get("hashes") or {}).get("sha256") else {},
        installer=["install", "server", minecraft, version, "--download-server", "--install-dir=."],
        release_type="release" if version in stable else "beta",
    )


# --- every build, for choosing an older one ---------------------------------

BUILDS_LIMIT = 100  # newest first; enough to step back a few months


async def builds(client: httpx.AsyncClient, software: str, minecraft: str) -> list[ServerInstall]:
    """The builds of ``software`` for ``minecraft``, newest first, at most BUILDS_LIMIT.

    Entries may lack their hash (and, for Sponge, the download URL): pass the chosen one
    through ``complete()`` before installing it.
    """
    if why := unsupported_reason(software):
        raise SourceError(why)
    lister = {
        "paper": _fill_builds, "folia": _fill_builds, "velocity": _fill_builds, "waterfall": _fill_builds,
        "purpur": _purpur_builds, "bungeecord": _bungeecord_builds, "sponge": _sponge_builds,
        "fabric": _fabric_builds, "forge": _forge_builds, "neoforge": _neoforge_builds, "quilt": _quilt_builds,
    }[software]
    return (await lister(client, software, minecraft))[:BUILDS_LIMIT]


def _fill_entry(software: str, version: str, b: dict) -> ServerInstall | None:
    dl = (b.get("downloads") or {}).get("server:default")
    if not dl:
        return None
    sha256 = (dl.get("checksums") or {}).get("sha256")
    return ServerInstall(
        software=software,
        version=f"{version} #{b['id']}",
        build=f"{version}-{b['id']}",
        url=dl["url"],
        filename=dl["name"],
        hashes={"sha256": sha256} if sha256 else {},
        release_type="release" if b.get("channel") in ("STABLE", "RECOMMENDED") else "beta",
    )


async def _fill_builds(client, software: str, minecraft: str) -> list[ServerInstall]:
    if software in ("velocity", "waterfall"):
        data = await _json(client, f"{FILL}/projects/{software}") or {}
        versions = [*group for group in (data.get("versions") or {}).values()][:5]
    else:
        versions = [minecraft]
    out: list[ServerInstall] = []
    for version in versions:
        for b in await _json(client, f"{FILL}/projects/{software}/versions/{version}/builds") or []:
            if e := _fill_entry(software, version, b):
                if "SNAPSHOT" in version.upper():
                    e.release_type = "beta"
                out.append(e)
        if len(out) >= BUILDS_LIMIT:
            break
    return out


async def _purpur_builds(client, software: str, minecraft: str) -> list[ServerInstall]:
    data = await _json(client, f"{PURPUR}/{minecraft}") or {}
    return [
        ServerInstall(
            software="purpur", version=f"{minecraft} #{n}", build=f"{minecraft}-{n}",
            url=f"{PURPUR}/{minecraft}/{n}/download", filename=f"purpur-{minecraft}-{n}.jar",
        )
        for n in reversed((data.get("builds") or {}).get("all") or [])
    ]


async def _bungeecord_builds(client, software: str, minecraft: str) -> list[ServerInstall]:
    data = await _json(client, f"{BUNGEE_JOB}/api/json", {"tree": "builds[number,result]"}) or {}
    return [
        ServerInstall(
            software="bungeecord", version=f"#{b['number']}", build=str(b["number"]),
            url=f"{BUNGEE_JOB}/{b['number']}/artifact/bootstrap/target/BungeeCord.jar", filename="BungeeCord.jar",
        )
        for b in data.get("builds") or []
        if b.get("result") == "SUCCESS"
    ]


async def _sponge_builds(client, software: str, minecraft: str) -> list[ServerInstall]:
    # the newest page is often all release candidates: fetch the recommended ones as well
    params = {"tags": f"minecraft:{minecraft}", "limit": BUILDS_LIMIT}
    artifacts: dict[str, dict] = {}
    for extra in ({}, {"recommended": "true"}):
        data = await _json(client, f"{SPONGE}/versions", {**params, **extra}) or {}
        artifacts.update(data.get("artifacts") or {})
    return [
        ServerInstall(
            software="sponge", version=v, build=v, url="", filename=f"spongevanilla-{v}-universal.jar",
            release_type="release" if artifacts[v].get("recommended") else "beta",
        )
        for v in sorted(artifacts, key=version_key, reverse=True)
    ]


async def _fabric_builds(client, software: str, minecraft: str) -> list[ServerInstall]:
    loaders = await _json(client, f"{FABRIC_META}/versions/loader/{minecraft}") or []
    installers = await _json(client, f"{FABRIC_META}/versions/installer") or []
    installer = next((i for i in installers if i.get("stable")), installers[0] if installers else None)
    if not installer:
        return []
    iv = installer["version"]
    return [
        ServerInstall(
            software="fabric", version=f"loader {l['loader']['version']}", build=f"{l['loader']['version']}+{iv}",
            url=f"{FABRIC_META}/versions/loader/{minecraft}/{l['loader']['version']}/{iv}/server/jar",
            filename=f"fabric-server-mc.{minecraft}-loader.{l['loader']['version']}-launcher.{iv}.jar",
            release_type="release" if l["loader"].get("stable") else "beta",
        )
        for l in loaders  # newest first
    ]


async def _forge_builds(client, software: str, minecraft: str) -> list[ServerInstall]:
    metadata = await _text(client, f"{FORGE_MAVEN}/maven-metadata.xml") or ""
    prefix = f"{minecraft}-"
    versions = [v.removeprefix(prefix) for v in re.findall(r"<version>([^<]+)</version>", metadata) if v.startswith(prefix)]
    promos = ((await _json(client, FORGE_PROMOTIONS)) or {}).get("promos", {})
    recommended = promos.get(f"{minecraft}-recommended")
    out = []
    for v in sorted(versions, key=version_key, reverse=True):
        full = f"{minecraft}-{v}"
        newer_than_recommended = not recommended or version_key(v) > version_key(recommended)
        out.append(ServerInstall(
            software="forge", version=v, build=v,
            url=f"{FORGE_MAVEN}/{full}/forge-{full}-installer.jar", filename=f"forge-{full}-installer.jar",
            installer=["--installServer"], release_type="beta" if newer_than_recommended else "release",
        ))
    return out


async def _neoforge_builds(client, software: str, minecraft: str) -> list[ServerInstall]:
    metadata, base = None, ""
    for base in NEOFORGE_MAVENS:
        try:
            if metadata := await _text(client, f"{base}/maven-metadata.xml"):
                break
        except SourceError:
            continue
    if not metadata:
        raise SourceError(tr('NeoForge のバージョン一覧を取得できませんでした'))
    prefix = neoforge_prefix(minecraft)
    versions = [v for v in re.findall(r"<version>([^<]+)</version>", metadata) if v.startswith(prefix)]
    return [
        ServerInstall(
            software="neoforge", version=v, build=v,
            url=f"{base}/{v}/neoforge-{v}-installer.jar", filename=f"neoforge-{v}-installer.jar",
            installer=["--install-server"], release_type="beta" if "beta" in v or "alpha" in v else "release",
        )
        for v in sorted(versions, key=version_key, reverse=True)
    ]


async def _quilt_builds(client, software: str, minecraft: str) -> list[ServerInstall]:
    loaders = await _json(client, f"{QUILT_META}/versions/loader/{minecraft}") or []
    installers = await _json(client, f"{QUILT_META}/versions/installer") or []
    if not installers:
        return []
    inst = installers[0]
    sha256 = (inst.get("hashes") or {}).get("sha256")
    names = sorted((l["loader"]["version"] for l in loaders), key=version_key, reverse=True)
    return [
        ServerInstall(
            software="quilt", version=f"loader {v}", build=v, url=inst["url"], filename=inst["url"].rsplit("/", 1)[1],
            hashes={"sha256": sha256} if sha256 else {},
            installer=["install", "server", minecraft, v, "--download-server", "--install-dir=."],
            release_type="beta" if re.search(r"beta|pre|rc", v) else "release",
        )
        for v in names
    ]


async def complete(client: httpx.AsyncClient, release: ServerInstall) -> ServerInstall:
    """Fill in what ``builds()`` leaves out for one entry: its hash, and Sponge's download URL."""
    if release.hashes and release.url:
        return release
    if release.software == "purpur":
        mc, n = release.build.rsplit("-", 1)
        info = await _json(client, f"{PURPUR}/{mc}/{n}") or {}
        if info.get("md5"):
            release.hashes = {"md5": info["md5"]}
    elif release.software in ("forge", "neoforge"):
        sha1 = await _text(client, release.url + ".sha1")
        if sha1 and sha1.strip():
            release.hashes = {"sha1": sha1.split()[0]}
    elif release.software == "sponge":
        info = await _json(client, f"{SPONGE}/versions/{release.build}") or {}
        asset = next(
            (a for a in info.get("assets", []) if a.get("classifier") == "universal" and a.get("extension") == "jar"), None
        )
        if not asset:
            raise SourceError(tr('SpongeVanilla {version} の jar が見つかりません', version=release.version))
        release.url = asset["downloadUrl"]
        release.filename = asset["downloadUrl"].rsplit("/", 1)[1]
        if asset.get("sha1"):
            release.hashes = {"sha1": asset["sha1"]}
    return release


# --- installing -------------------------------------------------------------


async def run_installer(java: str, installer: Path, args: list[str], cwd: Path) -> None:
    """Run ``java -jar <installer> <args>`` in ``cwd``."""
    proc = await asyncio.create_subprocess_exec(
        java, "-jar", str(installer), *args,
        cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), INSTALLER_TIMEOUT)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise SourceError(tr('インストーラーが {x} 分以内に終わりませんでした', x=INSTALLER_TIMEOUT // 60)) from None
    if proc.returncode != 0:
        text = out.decode("utf-8", "replace")
        if m := re.search(r"Failed to establish connection to (https?://[^/\s]+)", text):
            host = httpx.URL(m.group(1)).host
            raise SourceError(
                tr('インストーラーが {host} に接続できませんでした。ネットワークや DNS フィルタ、プロキシで {host} がブロックされていないか確認してください', host=host)
            )
        tail = "\n".join(text.strip().splitlines()[-8:])
        raise SourceError(tr('インストーラーが失敗しました (終了コード {returncode})\n{tail}', returncode=proc.returncode, tail=tail))


EULA_URL = "https://aka.ms/MinecraftEULA"
MEMORY = re.compile(r"\d+[KkMmGg]")


def needs_eula(install: ServerInstall, root: Path) -> bool:
    """Minecraft servers (not proxies) don't start until eula.txt says eula=true."""
    if install.software in PROXIES:
        return False
    try:
        text = (root / "eula.txt").read_text("utf-8", errors="replace")
    except OSError:
        return True
    return not re.search(r"(?mi)^\s*eula\s*=\s*true\s*$", text)


def accept_eula(root: Path) -> None:
    path = root / "eula.txt"
    try:
        text = path.read_text("utf-8", errors="replace")
    except OSError:
        text = ""
    if re.search(r"(?mi)^\s*eula\s*=", text):
        text = re.sub(r"(?mi)^\s*eula\s*=.*$", "eula=true", text)
    else:
        text = f"# Agreed to the Minecraft EULA ({EULA_URL}) through Fern\n" + text + "eula=true\n"
    path.write_text(text, "utf-8")


def start_args(install: ServerInstall, root: Path, java: str, memory: str | None = None) -> tuple[list[str], bool]:
    """The command that starts the server, and whether ``memory`` (e.g. "4G") went into it.

    Forge / NeoForge 1.17+ start through run.sh / run.bat, which take JVM options from
    user_jvm_args.txt instead.
    """
    nogui = [] if install.software in PROXIES else ["nogui"]
    mem = [f"-Xms{memory}", f"-Xmx{memory}"] if memory else []
    if install.installer:
        if os.name == "nt" and (root / "run.bat").exists():
            return ["cmd", "/c", "run.bat", *nogui], False
        if os.name != "nt" and (root / "run.sh").exists():
            return ["sh", "run.sh", *nogui], False
        if (root / "quilt-server-launch.jar").exists():
            return [java, *mem, "-jar", "quilt-server-launch.jar", *nogui], bool(mem)
        jar = next((f for f in install.files if f.endswith(".jar")), None)  # older Forge: forge-<ver>.jar
        return ([java, *mem, "-jar", jar, *nogui], bool(mem)) if jar else ([], False)
    return [java, *mem, "-jar", install.filename, *nogui], bool(mem)


def run_foreground(args: list[str], cwd: Path) -> int:
    """Run the server in this terminal until it stops; returns its exit code.

    Ctrl+C reaches the server as well, which saves the worlds and stops by itself: Fern
    ignores it meanwhile instead of killing the server half-way. (Ignored only once the
    server has started: a JVM started with SIGINT ignored would not stop on Ctrl+C.)
    """
    proc = subprocess.Popen(args, cwd=cwd)
    old = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        return proc.wait()
    finally:
        signal.signal(signal.SIGINT, old)


def launch_command(install: ServerInstall, root: Path) -> str:
    """How to start the server once installed."""
    nogui = "" if install.software in PROXIES else " nogui"
    if install.installer:
        if (root / "run.sh").exists() or (root / "run.bat").exists():  # Forge / NeoForge 1.17+
            script = "run.bat" if os.name == "nt" else "./run.sh"
            return f"{script}{nogui}"
        if (root / "quilt-server-launch.jar").exists():
            return f"java -jar quilt-server-launch.jar{nogui}"
        jar = next((f for f in install.files if f.endswith(".jar")), None)  # older Forge: forge-<ver>.jar
        return f"java -jar {jar}{nogui}" if jar else ""
    return f"java -jar {install.filename}{nogui}"
