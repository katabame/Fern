"""Managing the server software itself, against fake PaperMC / Forge endpoints."""

import hashlib

import httpx
import pytest

from fern import server as server_sw
from fern.config import Config
from fern.core import Fern, FernError, init_environment
from fern.manifest import Manifest, ServerInstall

sha256 = lambda b: hashlib.sha256(b).hexdigest()
sha1 = lambda b: hashlib.sha1(b).hexdigest()

PAPER = {  # minecraft -> builds, newest first
    "1.21.1": [(140, "BETA", b"paper-140"), (133, "STABLE", b"paper-133"), (120, "STABLE", b"paper-120")],
    "1.21.4": [(232, "STABLE", b"paper-232")],
}
FORGE_INSTALLER = b"forge-installer-bytes"
BROKEN: set[str] = set()


def fill_build(mc, n, channel, data):
    name = f"paper-{mc}-{n}.jar"
    return {"id": n, "channel": channel, "downloads": {"server:default": {
        "name": name, "checksums": {"sha256": sha256(data)}, "size": len(data),
        "url": f"https://fill-data.papermc.io/{name}",
    }}}


def handler(request: httpx.Request) -> httpx.Response:
    url, path = request.url, request.url.path
    if url.host == "fill.papermc.io":
        mc = path.split("/")[5]
        if mc not in PAPER:
            return httpx.Response(404)
        return httpx.Response(200, json=[fill_build(mc, *b) for b in PAPER[mc]])
    if url.host == "fill-data.papermc.io":
        name = path.rsplit("/", 1)[1]
        for mc, builds in PAPER.items():
            for n, _, data in builds:
                if name == f"paper-{mc}-{n}.jar" and name not in BROKEN:
                    return httpx.Response(200, content=data)
        return httpx.Response(404)
    if url.host == "files.minecraftforge.net":
        return httpx.Response(200, json={"promos": {"1.21.1-recommended": "52.1.20", "1.21.1-latest": "52.1.21"}})
    if url.host == "maven.minecraftforge.net":
        if path.endswith("maven-metadata.xml"):
            versions = ("1.21.4-54.0.1", "1.21.1-52.1.21", "1.21.1-52.1.20", "1.21.1-52.0.3")
            return httpx.Response(200, text="".join(f"<version>{v}</version>" for v in versions))
        if path.endswith(".sha1"):
            return httpx.Response(200, text=sha1(FORGE_INSTALLER))
        return httpx.Response(200, content=FORGE_INSTALLER)
    if url.host == "api.modrinth.com":
        if path == "/v2/tag/game_version":
            return httpx.Response(200, json=[{"version": v, "version_type": "release"} for v in ("1.21.4", "1.21.1")])
        if path == "/v2/version_files/update":
            return httpx.Response(200, json={})
    return httpx.Response(404)


async def make(tmp_path, loader, side=None, prerelease=False):
    manifest = init_environment(tmp_path, "srv", "1.21.1", loader, side=side)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return Fern(manifest, Config(allow_prerelease=prerelease), client)


@pytest.fixture(autouse=True)
def reset():
    BROKEN.clear()


async def test_install_paper_prefers_stable_and_verifies(tmp_path):
    fern = await make(tmp_path, "paper")
    release = await fern.latest_server()
    assert (release.version, release.hashes) == ("1.21.1 #133", {"sha256": sha256(b"paper-133")})
    installed = await fern.install_server(release)
    assert (tmp_path / "paper-1.21.1-133.jar").read_bytes() == b"paper-133"
    assert installed.files == ["paper-1.21.1-133.jar"]
    assert installed.launch == "java -jar paper-1.21.1-133.jar nogui"
    # stored in fern.toml and read back
    assert Manifest.load(tmp_path / "fern.toml").server == installed
    await fern.close()


async def test_prerelease_setting_allows_beta_builds(tmp_path):
    fern = await make(tmp_path, "paper", prerelease=True)
    assert (await fern.latest_server()).version == "1.21.1 #140"
    await fern.close()


async def test_update_replaces_jar_and_backs_up_old_one(tmp_path):
    PAPER["1.21.1"].insert(0, (150, "STABLE", b"paper-150"))
    try:
        fern = await make(tmp_path, "paper")
        await fern.install_server(await fern.latest_server())
        assert await fern.server_update() is None
        PAPER["1.21.1"].insert(0, (160, "STABLE", b"paper-160"))
        newer = await fern.server_update()
        assert newer.version == "1.21.1 #160"
        await fern.install_server(newer)
        assert sorted(p.name for p in tmp_path.glob("*.jar")) == ["paper-1.21.1-160.jar"]
        backups = list((tmp_path / ".fern" / "backups").glob("*/server/paper-1.21.1-150.jar"))
        assert len(backups) == 1
    finally:
        del PAPER["1.21.1"][:2]
    await fern.close()


async def test_failed_update_puts_old_server_back(tmp_path):
    fern = await make(tmp_path, "paper")
    old = await fern.install_server(await fern.latest_server())
    BROKEN.add("paper-1.21.4-232.jar")
    with pytest.raises(FernError):
        await fern.install_server(await fern.latest_server("1.21.4"))
    assert (tmp_path / "paper-1.21.1-133.jar").read_bytes() == b"paper-133"
    assert not (tmp_path / "paper-1.21.4-232.jar").exists()
    assert fern.manifest.server == old
    await fern.close()


async def test_migrate_switches_server_too(tmp_path):
    fern = await make(tmp_path, "paper")
    await fern.install_server(await fern.latest_server())
    mp = await fern.plan_migration("1.21.4")
    assert mp.server.version == "1.21.4 #232"
    res = await fern.migrate(mp)
    assert not res.errors
    assert (tmp_path / "paper-1.21.4-232.jar").exists() and not (tmp_path / "paper-1.21.1-133.jar").exists()
    assert (res.backup / "server" / "paper-1.21.1-133.jar").exists()
    assert fern.manifest.server.version == "1.21.4 #232" and fern.manifest.minecraft == "1.21.4"
    await fern.close()


async def test_migrate_rolls_back_when_server_download_fails(tmp_path):
    fern = await make(tmp_path, "paper")
    await fern.install_server(await fern.latest_server())
    BROKEN.add("paper-1.21.4-232.jar")
    res = await fern.migrate(await fern.plan_migration("1.21.4"))
    assert res.rolled_back
    assert (tmp_path / "paper-1.21.1-133.jar").exists()
    assert fern.manifest.minecraft == "1.21.1" and fern.manifest.server.version == "1.21.1 #133"
    await fern.close()


async def test_migrate_refuses_when_server_has_no_build(tmp_path):
    PAPER["1.21.5"] = []
    try:
        fern = await make(tmp_path, "paper")
        await fern.install_server(await fern.latest_server())
        # 1.21.5 is a real Minecraft version, but has no Paper build here
        fern.mr.game_versions = lambda include_snapshots=False: _async(["1.21.5", "1.21.1"])
        mp = await fern.plan_migration("1.21.5")
        assert mp.server_missing and any("サーバー本体" in p for p in mp.plan.problems)
        with pytest.raises(FernError):
            await fern.migrate(mp)
        assert fern.manifest.minecraft == "1.21.1"
    finally:
        del PAPER["1.21.5"]
    await fern.close()


async def _async(value):
    return value


async def test_sync_restores_missing_server_jar(tmp_path):
    fern = await make(tmp_path, "paper")
    await fern.install_server(await fern.latest_server())
    (tmp_path / "paper-1.21.1-133.jar").unlink()
    n, errors = await fern.sync()
    assert not errors and n == 1
    assert (tmp_path / "paper-1.21.1-133.jar").read_bytes() == b"paper-133"
    await fern.close()


async def test_installer_based_server(tmp_path, monkeypatch):
    fern = await make(tmp_path, "forge")
    monkeypatch.setattr(server_sw, "find_java", lambda: "/usr/bin/java")
    (tmp_path / "user_jvm_args.txt").write_text("-Xmx8G\n")
    calls = []

    async def fake_installer(java, installer, args, cwd):
        calls.append((installer.read_bytes(), args))
        (cwd / "run.sh").write_text("#!/bin/sh\n")
        (cwd / "run.bat").write_text("@echo off\n")
        (cwd / "user_jvm_args.txt").write_text("# default\n")  # the installer resets it
        (cwd / f"{installer.name}.log").write_text("log")
        (cwd / "libraries").mkdir()

    monkeypatch.setattr(fern, "_run_installer", fake_installer)
    release = await fern.latest_server()
    assert (release.version, release.installer) == ("52.1.20", ["--installServer"])
    installed = await fern.install_server(release)
    assert calls == [(FORGE_INSTALLER, ["--installServer"])]
    assert installed.files == ["run.bat", "run.sh"]  # no installer, no log, not the user's JVM args
    assert installed.launch == "./run.sh nogui"
    assert (tmp_path / "user_jvm_args.txt").read_text() == "-Xmx8G\n"
    assert not (tmp_path / ".fern" / "tmp" / release.filename).exists()
    assert fern.manifest.side == "server"  # a mod environment with a server is a server environment
    await fern.close()


async def test_failed_installer_leaves_nothing_behind(tmp_path, monkeypatch):
    fern = await make(tmp_path, "forge")
    monkeypatch.setattr(server_sw, "find_java", lambda: "/usr/bin/java")

    async def broken_installer(java, installer, args, cwd):
        (cwd / "libraries").mkdir()
        (cwd / "run.sh").write_text("")
        raise server_sw.SourceError("インストーラーが失敗しました")

    monkeypatch.setattr(fern, "_run_installer", broken_installer)
    with pytest.raises(FernError, match="導入に失敗"):
        await fern.install_server(await fern.latest_server())
    assert sorted(p.name for p in tmp_path.iterdir()) == ["fern.toml", "mods"]
    assert fern.manifest.server is None
    await fern.close()


async def test_installer_needs_java(tmp_path, monkeypatch):
    fern = await make(tmp_path, "forge")
    monkeypatch.setattr(server_sw, "find_java", lambda: None)
    with pytest.raises(FernError, match="Java"):
        await fern.install_server(await fern.latest_server())
    await fern.close()


async def test_unmanaged_and_client_environments(tmp_path):
    spigot = await make(tmp_path / "s", "spigot")
    with pytest.raises(FernError, match="BuildTools"):
        await spigot.latest_server()
    client = await make(tmp_path / "c", "fabric", side="client")
    with pytest.raises(FernError, match="クライアント"):
        await client.latest_server()
    await spigot.close()
    await client.close()


async def test_remove_server_moves_files_to_backup(tmp_path):
    fern = await make(tmp_path, "paper")
    await fern.install_server(await fern.latest_server())
    backup = fern.remove_server()
    assert not (tmp_path / "paper-1.21.1-133.jar").exists()
    assert (backup / "server" / "paper-1.21.1-133.jar").exists()
    assert fern.manifest.server is None and "[server]" not in (tmp_path / "fern.toml").read_text()
    await fern.close()


def test_neoforge_version_prefix():
    assert server_sw.neoforge_prefix("1.21.1") == "21.1."
    assert server_sw.neoforge_prefix("1.21") == "21.0."
    assert server_sw.neoforge_prefix("26.1.2") == "26.1.2."
    assert server_sw.neoforge_prefix("26.4") == "26.4.0."


def test_version_key_orders_builds():
    assert server_sw.version_key("1.21.1-160") > server_sw.version_key("1.21.1-133")
    assert server_sw.version_key("52.1.21") > server_sw.version_key("52.1.20")


async def test_server_builds_and_switch_to_older_build(tmp_path):
    fern = await make(tmp_path, "paper")
    builds = await fern.server_builds()
    assert [(b.version, b.release_type) for b in builds] == [
        ("1.21.1 #140", "beta"), ("1.21.1 #133", "release"), ("1.21.1 #120", "release")
    ]
    await fern.install_server(await fern.latest_server())
    older = await fern.server_build("1.21.1-120")
    installed = await fern.install_server(older)
    assert installed.version == "1.21.1 #120"
    assert sorted(p.name for p in tmp_path.glob("*.jar")) == ["paper-1.21.1-120.jar"]
    assert (await fern.server_update()).version == "1.21.1 #133"  # the newer build is still offered
    with pytest.raises(FernError, match="ありません"):
        await fern.server_build("1.21.1-999")
    await fern.close()


async def test_forge_builds_come_from_maven_and_get_their_hash(tmp_path):
    fern = await make(tmp_path, "forge")
    builds = await fern.server_builds()
    # newer than the recommended 52.1.20 counts as beta, like `latest`
    assert [(b.version, b.release_type) for b in builds] == [
        ("52.1.21", "beta"), ("52.1.20", "release"), ("52.0.3", "release")
    ]
    assert not builds[2].hashes
    ready = await fern.server_build(builds[2])
    assert ready.hashes == {"sha1": sha1(FORGE_INSTALLER)}
    assert ready.url.endswith("/1.21.1-52.0.3/forge-1.21.1-52.0.3-installer.jar")
    await fern.close()


# ------------------------------------------------------------------- start


async def test_start_command_and_eula(tmp_path, monkeypatch):
    fern = await make(tmp_path, "paper")
    with pytest.raises(FernError, match="管理されていません"):
        fern.server_start()
    await fern.install_server(await fern.latest_server())
    monkeypatch.setattr(server_sw, "find_java", lambda: "/opt/java")
    jar = fern.manifest.server.filename
    assert fern.server_start("4g") == (["/opt/java", "-Xms4G", "-Xmx4G", "-jar", jar, "nogui"], True)
    fern.config.server_memory = "2G"
    assert fern.server_start()[0][1:3] == ["-Xms2G", "-Xmx2G"]
    with pytest.raises(FernError, match="4G"):
        fern.server_start("lots")

    assert fern.needs_eula()
    (tmp_path / "eula.txt").write_text("#By changing the setting below to TRUE ...\neula=false\n")
    assert fern.needs_eula()
    fern.accept_eula()
    assert not fern.needs_eula()
    assert (tmp_path / "eula.txt").read_text().endswith("eula=true\n")

    (tmp_path / jar).unlink()
    with pytest.raises(FernError, match="sync"):
        fern.server_start()
    await fern.close()


def test_forge_scripts_take_memory_from_their_own_file(tmp_path):
    install = ServerInstall("forge", "52.0.1", "52.0.1", "u", "forge-installer.jar", installer=["--installServer"])
    (tmp_path / "run.sh").write_text("")
    (tmp_path / "run.bat").write_text("")
    args, applied = server_sw.start_args(install, tmp_path, "java", "4G")
    assert not applied and "run" in " ".join(args) and args[-1] == "nogui"


def test_proxies_need_no_eula(tmp_path):
    install = ServerInstall("velocity", "3.4.0", "1", "u", "velocity.jar")
    assert not server_sw.needs_eula(install, tmp_path)
    assert server_sw.start_args(install, tmp_path, "java")[0] == ["java", "-jar", "velocity.jar"]


async def test_start_reports_a_missing_program(tmp_path, monkeypatch):
    fern = await make(tmp_path, "paper")

    def missing(args, cwd):
        raise FileNotFoundError(2, "No such file or directory", args[0])

    monkeypatch.setattr(server_sw, "run_foreground", missing)
    with pytest.raises(FernError, match="起動できませんでした"):
        fern.run_server(["/nope/java", "-jar", "x.jar"])
    await fern.close()
