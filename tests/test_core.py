"""Core logic against a fake Modrinth + CurseForge served by httpx.MockTransport."""

import hashlib
import json

import httpx
import pytest

from fern.config import Config
from fern.core import Fern, FernError, init_environment, split_filters
from fern.manifest import InstalledMod, Manifest
from fern.hashing import murmur2
from fern.sources import compatible_loaders
from fern.sources import hangar as hangar_source

JAR_A = b"jar-a-bytes"
JAR_CF = b"jar-cf-bytes"
JAR_DEP = b"jar-dep-bytes"
JAR_A_OLD = b"jar-a-old-bytes"
JAR_A_PREV = b"jar-a-previous-bytes"
JAR_DEP_OLD = b"jar-dep-old-bytes"
JAR_PLUGIN = b"jar-plugin-bytes"
JAR_HANGAR = b"jar-hangar-bytes"
JAR_HANGAR_DEP = b"jar-hangar-dep-bytes"
JAR_CLIENT = b"jar-client-only-bytes"
sha256 = lambda b: hashlib.sha256(b).hexdigest()
BROKEN = set()  # download paths that should fail
REQUESTS: list[httpx.Request] = []
sha = lambda b: hashlib.sha1(b).hexdigest()


def mr_version(pid, vid, name, data, deps=(), vtype="release", date="2026-01-01", mc="1.21.1", loaders=("fabric",)):
    return {
        "id": vid, "project_id": pid, "version_number": name, "version_type": vtype,
        "date_published": date, "game_versions": [mc], "loaders": list(loaders),
        "files": [{"filename": f"{pid}-{name}.jar", "primary": True, "size": len(data),
                   "url": f"https://cdn.modrinth.com/{pid}/{vid}.jar", "hashes": {"sha1": sha(data)}}],
        "dependencies": [{"project_id": d, "dependency_type": "required"} for d in deps],
        "changelog": f"- changes in {name}",
    }


MR_PROJECTS = {
    "alpha": {"id": "AAAA", "slug": "alpha", "title": "Alpha", "project_type": "mod"},
    "AAAA": {"id": "AAAA", "slug": "alpha", "title": "Alpha", "project_type": "mod"},
    "libdep": {"id": "DDDD", "slug": "libdep", "title": "Lib Dep", "project_type": "mod"},
    "beta": {"id": "BBBB", "slug": "beta", "title": "Beta", "project_type": "mod"},
    "BBBB": {"id": "BBBB", "slug": "beta", "title": "Beta", "project_type": "mod"},
    "gamma": {"id": "GGGG", "slug": "gamma", "title": "Gamma", "project_type": "mod"},
    "GGGG": {"id": "GGGG", "slug": "gamma", "title": "Gamma", "project_type": "mod"},
    "DDDD": {"id": "DDDD", "slug": "libdep", "title": "Lib Dep", "project_type": "mod"},
    "oldonly": {"id": "OOOO", "slug": "oldonly", "title": "Old Only", "project_type": "mod"},
    # Modrinth v2 reports plugins as project_type "mod"
    "perms": {"id": "PPPP", "slug": "perms", "title": "Perms", "project_type": "mod"},
    "PPPP": {"id": "PPPP", "slug": "perms", "title": "Perms", "project_type": "mod"},
    "shaders": {"id": "SSSS", "slug": "shaders", "title": "Shaders", "project_type": "mod",
                "client_side": "required", "server_side": "unsupported"},
    "SSSS": {"id": "SSSS", "slug": "shaders", "title": "Shaders", "project_type": "mod",
             "client_side": "required", "server_side": "unsupported"},
    "needsclient": {"id": "NNNN", "slug": "needsclient", "title": "Needs Client", "project_type": "mod",
                    "client_side": "optional", "server_side": "optional"},
    "faithful": {"id": "RRRR", "slug": "faithful", "title": "Faithful", "project_type": "resourcepack"},
    "RRRR": {"id": "RRRR", "slug": "faithful", "title": "Faithful", "project_type": "resourcepack"},
    "glow": {"id": "HHHH", "slug": "glow", "title": "Glow", "project_type": "shader"},
    "HHHH": {"id": "HHHH", "slug": "glow", "title": "Glow", "project_type": "shader"},
    # data packs are "mod" projects with datapack files (often next to mod builds)
    "terra": {"id": "TTTT", "slug": "terra", "title": "Terra", "project_type": "mod"},
    "TTTT": {"id": "TTTT", "slug": "terra", "title": "Terra", "project_type": "mod"},
}
MR_VERSIONS = {
    "AAAA": [mr_version("AAAA", "a2", "2.0-beta", b"newer-beta", vtype="beta", date="2026-03-01"),
             mr_version("AAAA", "a1", "1.0", JAR_A, deps=["DDDD"], date="2026-02-01"),
             mr_version("AAAA", "a05", "0.95", JAR_A_PREV, deps=["DDDD"], date="2026-01-15"),
             # published *earlier* than a1: migrating must not treat this as a downgrade
             mr_version("AAAA", "a0", "0.9", JAR_A_OLD, deps=["DDDD"], date="2025-06-01", mc="1.20.1")],
    "DDDD": [mr_version("DDDD", "d1", "1.0", JAR_DEP),
             mr_version("DDDD", "d0", "0.9", JAR_DEP_OLD, date="2025-06-01", mc="1.20.1")],
    "OOOO": [],
    "BBBB": [mr_version("BBBB", "b1", "1.0", b"beta-jar", deps=["DDDD"])],
    "GGGG": [mr_version("GGGG", "g1", "1.0", b"gamma-jar", deps=["BBBB"])],
    "SSSS": [mr_version("SSSS", "s1", "1.0", JAR_CLIENT)],
    "NNNN": [mr_version("NNNN", "n1", "1.0", JAR_A, deps=["SSSS"])],
    "PPPP": [mr_version("PPPP", "p2", "2.0-folia", b"folia-only", date="2026-03-01", loaders=("folia",)),
             mr_version("PPPP", "p1", "1.0", JAR_PLUGIN, loaders=("bukkit", "spigot", "paper"))],
    "RRRR": [mr_version("RRRR", "r1", "1.0", b"pack-bytes", loaders=("minecraft",))],
    "HHHH": [mr_version("HHHH", "h1", "1.0", b"shader-bytes", loaders=("iris", "optifine"))],
    "TTTT": [mr_version("TTTT", "t2", "2.0", b"terra-mod", loaders=("fabric",), date="2026-02-01"),
             mr_version("TTTT", "t1", "2.0-dp", b"terra-dp", loaders=("datapack",))],
}
CF_MOD = {"id": 777, "slug": "oldonly", "name": "Old Only", "summary": "cf", "downloadCount": 5,
          "authors": [{"name": "x"}], "links": {"websiteUrl": "https://cf/oldonly"}}
CF_FILE = {"id": 9001, "modId": 777, "displayName": "OldOnly 3.0", "fileName": "oldonly-3.0.jar",
           "downloadUrl": "https://edge.forgecdn.net/oldonly-3.0.jar", "hashes": [{"value": sha(JAR_CF), "algo": 1}],
           "fileLength": len(JAR_CF), "releaseType": 1, "fileDate": "2026-01-05", "gameVersions": ["1.21.1", "Fabric"],
           "dependencies": [], "isAvailable": True}


def hg_version(vid, pid, name, data, platform="PAPER", versions=("1.21.1",), channel="Release", deps=(),
               date="2026-02-01"):
    return {
        "id": vid, "projectId": pid, "name": name, "createdAt": date, "channel": {"name": channel, "flags": []},
        "downloads": {platform: {
            "fileInfo": {"name": f"hg{pid}-{name}.jar", "sizeBytes": len(data), "sha256Hash": sha256(data)},
            "externalUrl": None, "downloadUrl": f"https://hangarcdn.papermc.io/{pid}/{vid}.jar",
        }},
        "pluginDependencies": {platform: [
            {"name": f"p{d}", "projectId": d, "required": True, "platform": platform} for d in deps
        ]},
        "platformDependencies": {platform: list(versions)},
    }


HG_PROJECTS = {
    "HangarOnly": {"id": 50, "name": "HangarOnly", "namespace": {"owner": "dev", "slug": "HangarOnly"},
                   "description": "only on hangar", "stats": {"downloads": 9}},
    "HgLib": {"id": 51, "name": "HgLib", "namespace": {"owner": "dev", "slug": "HgLib"}, "stats": {}},
    "ProxyTool": {"id": 52, "name": "ProxyTool", "namespace": {"owner": "dev", "slug": "ProxyTool"}, "stats": {}},
}
HG_PROJECTS |= {str(p["id"]): p for p in list(HG_PROJECTS.values())}
HG_VERSIONS = {
    "50": [hg_version(502, 50, "2.1", b"hg-snapshot2", channel="Snapshot", date="2026-03-02"),
           hg_version(500, 50, "2.0", b"hg-snapshot", channel="Snapshot", date="2026-03-01"),
           hg_version(501, 50, "1.0", JAR_HANGAR, deps=[51])],
    "51": [hg_version(510, 51, "1.0", JAR_HANGAR_DEP)],
    # proxy builds list Velocity versions, not Minecraft versions
    "52": [hg_version(520, 52, "1.0", JAR_HANGAR, platform="VELOCITY", versions=("3.4",))],
}


def hangar(request: httpx.Request) -> httpx.Response:
    url, path = request.url, request.url.path.removeprefix("/api/v1")
    if path == "/projects":
        q = url.params["q"].lower()
        return httpx.Response(200, json={"result": [p for k, p in HG_PROJECTS.items() if not k.isdigit() and q in k.lower()]})
    if path.startswith("/projects/") and path.endswith("/versions"):
        pid = str(HG_PROJECTS[path.split("/")[2]]["id"])
        platform, mc, channel = url.params["platform"], url.params.get("platformVersion"), url.params.get("channel")
        offset = int(url.params.get("offset", 0))
        return httpx.Response(200, json={"result": [
            v for v in HG_VERSIONS[pid] if platform in v["downloads"]
            and (mc is None or mc in v["platformDependencies"][platform])
            and (channel is None or v["channel"]["name"] == channel)
        ][offset:offset + int(url.params["limit"])]})
    if path.startswith("/projects/"):
        p = HG_PROJECTS.get(path.split("/")[2])
        return httpx.Response(200, json=p) if p else httpx.Response(404)
    if path.startswith("/versions/hash/"):
        h = path.rsplit("/", 1)[1]
        for pid, versions in HG_VERSIONS.items():
            if any(f["fileInfo"]["sha256Hash"] == h for v in versions for f in v["downloads"].values()):
                return httpx.Response(200, json=HG_PROJECTS[pid])
        return httpx.Response(404)
    return httpx.Response(404)


@pytest.fixture(autouse=True)
def tiny_hangar_pages(monkeypatch):
    # with 2 versions a page, snapshots fill the newest page and paging is exercised
    monkeypatch.setattr(hangar_source, "PAGE", 2)


def handler(request: httpx.Request) -> httpx.Response:
    REQUESTS.append(request)
    url, path = request.url, request.url.path
    if url.host == "hangar.papermc.io":
        return hangar(request)
    if url.host == "api.modrinth.com":
        if path.startswith("/v2/project/") and path.endswith("/version"):
            mc = json.loads(url.params["game_versions"])[0]
            loaders = set(json.loads(url.params["loaders"]))
            return httpx.Response(200, json=[
                v for v in MR_VERSIONS[path.split("/")[3]] if mc in v["game_versions"] and loaders & set(v["loaders"])
            ])
        if path == "/v2/tag/game_version":
            return httpx.Response(200, json=[{"version": v, "version_type": "release"} for v in ("1.21.1", "1.20.1")])
        if path.startswith("/v2/project/"):
            p = MR_PROJECTS.get(path.split("/")[3])
            return httpx.Response(200, json=p) if p else httpx.Response(404)
        if path == "/v2/search":
            return httpx.Response(200, json={"hits": []})
        if path == "/v2/version_files/update":
            body = json.loads(request.content)
            out = {h: MR_VERSIONS["AAAA"][1] for h in body["hashes"] if h == sha(JAR_A)}
            return httpx.Response(200, json=out)
        if path == "/v2/version_files":
            body = json.loads(request.content)
            out: dict = {}
            for v in (v for vs in MR_VERSIONS.values() for v in vs):
                for f in v["files"]:
                    if f["hashes"]["sha1"] in body["hashes"]:
                        out.setdefault(f["hashes"]["sha1"], v)  # the first project using these bytes
            return httpx.Response(200, json=out)
    if url.host == "meta.fabricmc.net":
        if path.startswith("/v2/versions/loader/"):
            return httpx.Response(200, json=[{"loader": {"version": "0.16.9", "stable": True}}])
        if path == "/v2/versions/installer":
            return httpx.Response(200, json=[{"version": "1.0.1", "stable": True}])
    if url.host == "api.curseforge.com" and path.startswith("/v1/fingerprints/"):
        fp = murmur2(JAR_CF.translate(None, bytes((9, 10, 13, 32))), 1)
        hit = fp in json.loads(request.content)["fingerprints"]
        return httpx.Response(200, json={"data": {"exactMatches": [{"file": CF_FILE | {"fileFingerprint": fp}}] if hit else []}})
    if url.host == "api.curseforge.com":
        assert request.headers["x-api-key"] == "test-key"
        if path == "/v1/mods/search":
            hits = [CF_MOD] if url.params.get("slug") == "oldonly" else []
            return httpx.Response(200, json={"data": hits})
        if path == "/v1/mods/777/files":
            ok = url.params.get("gameVersion") in CF_FILE["gameVersions"]
            return httpx.Response(200, json={"data": [CF_FILE] if ok else []})
        if path == "/v1/mods/777":
            return httpx.Response(200, json={"data": CF_MOD})
        if path == "/v1/mods/777/files/9001/changelog":
            return httpx.Response(200, json={"data": "<ul><li>Fixed &amp; improved</li></ul>"})
    downloads = {
        "/AAAA/a1.jar": JAR_A, "/DDDD/d1.jar": JAR_DEP, "/oldonly-3.0.jar": JAR_CF,
        "/AAAA/a0.jar": JAR_A_OLD, "/AAAA/a05.jar": JAR_A_PREV, "/AAAA/a2.jar": b"newer-beta", "/DDDD/d0.jar": JAR_DEP_OLD, "/PPPP/p1.jar": JAR_PLUGIN,
        "/SSSS/s1.jar": JAR_CLIENT, "/RRRR/r1.jar": b"pack-bytes", "/HHHH/h1.jar": b"shader-bytes",
        "/TTTT/t1.jar": b"terra-dp", "/TTTT/t2.jar": b"terra-mod", "/50/501.jar": JAR_HANGAR, "/51/510.jar": JAR_HANGAR_DEP, "/52/520.jar": JAR_HANGAR,
    }
    if path in downloads and path not in BROKEN:
        return httpx.Response(200, content=downloads[path])
    return httpx.Response(404)


@pytest.fixture
async def fern(tmp_path):
    manifest = init_environment(tmp_path, "t", "1.21.1", "fabric")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    f = Fern(manifest, Config(curseforge_api_key="test-key"), client)
    yield f
    await f.close()


async def test_install_resolves_dependencies_and_prefers_release(fern):
    plan = await fern.plan_install(["alpha"])
    assert [(c.project.slug, c.file.version, c.dependency) for c in plan.changes] == [
        ("alpha", "1.0", False),
        ("libdep", "1.0", True),
    ]
    assert not await fern.execute(plan)
    assert sorted(p.name for p in fern.manifest.mods_path.iterdir()) == ["AAAA-1.0.jar", "DDDD-1.0.jar"]
    alpha = fern.manifest.find("alpha")
    assert alpha.depends_on == ["DDDD"]


@pytest.mark.parametrize("refs", [["alpha", "beta"], ["beta", "alpha"]])
async def test_install_shares_a_dependency_and_keeps_the_given_order(fern, refs):
    REQUESTS.clear()
    plan = await fern.plan_install(refs)
    assert [(c.project.slug, c.dependency) for c in plan.changes] == [(r, False) for r in refs] + [("libdep", True)]
    assert all(c.depends_on == ["DDDD"] for c in plan.changes[:2]) and not plan.problems
    # both mods need libdep at once: it is looked up a single time
    assert sum(r.url.path == "/v2/project/DDDD" for r in REQUESTS) == 1


async def test_install_follows_dependencies_of_dependencies(fern):
    plan = await fern.plan_install(["gamma"])
    assert [(c.project.slug, c.dependency, c.depends_on) for c in plan.changes] == [
        ("gamma", False, ["BBBB"]),
        ("beta", True, ["DDDD"]),
        ("libdep", True, []),
    ]


async def test_falls_back_to_curseforge_when_modrinth_has_no_file(fern):
    plan = await fern.plan_install(["oldonly"])
    assert [(c.file.source, c.file.version) for c in plan.changes] == [("curseforge", "OldOnly 3.0")]
    assert not await fern.execute(plan)
    assert (fern.manifest.mods_path / "oldonly-3.0.jar").read_bytes() == JAR_CF


async def test_remove_reports_orphans(fern):
    await fern.execute(await fern.plan_install(["alpha"]))
    res = fern.remove(["alpha"])
    assert [m.slug for m in res.removed] == ["alpha"]
    assert [m.slug for m in res.orphans] == ["libdep"]


async def test_update_check_is_quiet_when_current(fern):
    await fern.execute(await fern.plan_install(["alpha"]))
    plan = await fern.plan_updates(["alpha"])
    assert not plan.changes


async def test_hash_mismatch_is_rejected(fern):
    plan = await fern.plan_install(["alpha"])
    plan.changes[0].file.sha1 = "0" * 40
    errors = await fern.execute(plan)
    assert errors and "ハッシュ" in errors[0]
    assert not (fern.manifest.mods_path / "AAAA-1.0.jar").exists()


async def test_toggle_renames_file(fern):
    await fern.execute(await fern.plan_install(["alpha"]))
    fern.toggle("alpha")
    assert (fern.manifest.mods_path / "AAAA-1.0.jar.disabled").exists()
    fern.toggle("alpha")
    assert (fern.manifest.mods_path / "AAAA-1.0.jar").exists()


@pytest.fixture
async def populated(fern):
    assert not await fern.execute(await fern.plan_install(["alpha", "oldonly"]))
    return fern


async def test_migrate_to_older_minecraft(populated):
    fern = populated
    mp = await fern.plan_migration("1.20.1")
    assert sorted((c.project.slug, c.file.version) for c in mp.plan.changes) == [("alpha", "0.9"), ("libdep", "0.9")]
    assert [m.slug for m in mp.unavailable] == ["oldonly"]

    res = await fern.migrate(mp, "disable")
    assert not res.errors and not res.rolled_back
    assert fern.manifest.minecraft == "1.20.1"
    assert fern.manifest.find("alpha").version == "0.9"
    assert fern.manifest.find("oldonly").disabled
    files = sorted(p.name for p in fern.manifest.mods_path.iterdir())
    assert files == ["AAAA-0.9.jar", "DDDD-0.9.jar", "oldonly-3.0.jar.disabled"]
    assert sorted(p.name for p in res.backup.iterdir()) == ["AAAA-1.0.jar", "DDDD-1.0.jar", "fern.toml"]
    # and the saved manifest agrees
    from fern.manifest import Manifest
    assert Manifest.load(fern.manifest.path).minecraft == "1.20.1"


async def test_migrate_remove_unavailable(populated):
    fern = populated
    res = await fern.migrate(await fern.plan_migration("1.20.1"), "remove")
    assert [m.slug for m in res.removed] == ["oldonly"]
    assert fern.manifest.find("oldonly") is None
    assert (res.backup / "oldonly-3.0.jar").exists()


async def test_migrate_rolls_back_on_failure(populated):
    fern = populated
    before = sorted(p.name for p in fern.manifest.mods_path.iterdir())
    mp = await fern.plan_migration("1.20.1")
    BROKEN.add("/DDDD/d0.jar")
    try:
        res = await fern.migrate(mp, "disable")
    finally:
        BROKEN.clear()
    assert res.errors and res.rolled_back
    assert sorted(p.name for p in fern.manifest.mods_path.iterdir()) == before
    assert fern.manifest.minecraft == "1.21.1"
    assert fern.manifest.find("alpha").version == "1.0"
    assert not res.backup.exists()


async def test_migrate_rejects_unknown_version(fern):
    from fern.core import FernError
    with pytest.raises(FernError):
        await fern.plan_migration("9.9.9")


# ----------------------------------------------------------------- plugins


@pytest.fixture
async def paper(tmp_path):
    manifest = init_environment(tmp_path, "srv", "1.21.1", "paper")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    f = Fern(manifest, Config(curseforge_api_key="test-key"), client)
    REQUESTS.clear()
    yield f
    await f.close()


def test_plugin_loader_compatibility():
    assert compatible_loaders("paper") == ["paper", "spigot", "bukkit"]
    assert "bukkit" in compatible_loaders("purpur")
    assert compatible_loaders("folia") == ["folia"]
    assert compatible_loaders("waterfall") == ["waterfall", "bungeecord"]


async def test_plugin_environment_installs_into_plugins_dir(paper):
    assert paper.manifest.mods_dir == "plugins"
    plan = await paper.plan_install(["perms"])
    # the newer Folia-only build doesn't run on Paper
    assert [(c.project.slug, c.file.version) for c in plan.changes] == [("perms", "1.0")]
    assert not await paper.execute(plan)
    assert (paper.manifest.root / "plugins" / "PPPP-1.0.jar").read_bytes() == JAR_PLUGIN


async def test_plugin_search_uses_plugin_facets(paper):
    await paper.search("perms")
    facets = json.loads(next(r for r in REQUESTS if r.url.path == "/v2/search").url.params["facets"])
    assert ["project_type:plugin"] in facets
    assert ["categories:paper", "categories:spigot", "categories:bukkit"] in facets


async def test_plugin_environment_does_not_use_curseforge(paper):
    plan = await paper.plan_install(["oldonly"])
    assert not plan.changes and plan.problems
    assert not any(r.url.host == "api.curseforge.com" for r in REQUESTS)
    with pytest.raises(FernError):
        await paper.resolve("cf:oldonly")


@pytest.mark.parametrize("url", [
    "https://modrinth.com/mod/alpha",
    "https://modrinth.com/project/AAAA/versions",
    "  modrinth.com/mod/alpha?tab=gallery  ",
])
async def test_search_looks_up_modrinth_url(fern, url):
    REQUESTS.clear()
    hits, warnings = await fern.search(url)
    assert [(p.source, p.slug) for p in hits] == [("modrinth", "alpha")] and not warnings
    assert not any(r.url.path in ("/v2/search", "/v1/mods/search") and "slug" not in r.url.params for r in REQUESTS)


async def test_search_looks_up_curseforge_url(fern):
    hits, warnings = await fern.search("https://www.curseforge.com/minecraft/mc-mods/oldonly/files/9001")
    assert [(p.source, p.id) for p in hits] == [("curseforge", "777")] and not warnings


async def test_search_reports_unknown_url(fern):
    hits, warnings = await fern.search("https://modrinth.com/mod/nope")
    assert not hits and warnings == ["https://modrinth.com/mod/nope が見つかりません"]


async def test_search_looks_up_hangar_url(paper):
    hits, warnings = await paper.search("https://hangar.papermc.io/dev/HangarOnly")
    assert [(p.source, p.name) for p in hits] == [("hangar", "HangarOnly")] and not warnings


async def test_search_rejects_url_from_unusable_source(paper):
    hits, warnings = await paper.search("https://www.curseforge.com/minecraft/mc-mods/oldonly")
    assert not hits and warnings == ["プラグイン環境では CurseForge は使えません"]
    assert not any(r.url.host == "api.curseforge.com" for r in REQUESTS)


async def test_cannot_migrate_between_mods_and_plugins(paper):
    with pytest.raises(FernError, match="切り替えられません"):
        await paper.plan_migration("1.21.1", "fabric")


# ------------------------------------------------------------- client / server


async def make(tmp_path, loader, side=None):
    manifest = init_environment(tmp_path, "t", "1.21.1", loader, side=side)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    REQUESTS.clear()
    return Fern(manifest, Config(curseforge_api_key="test-key"), client)


async def test_server_environment_rejects_client_only_mods(tmp_path):
    fern = await make(tmp_path, "fabric", side="server")
    assert fern.manifest.side == "server"
    plan = await fern.plan_install(["shaders"])
    assert not plan.changes
    assert "クライアント専用" in plan.problems[0]
    await fern.close()


async def test_server_environment_skips_client_only_dependency(tmp_path):
    fern = await make(tmp_path, "fabric", side="server")
    plan = await fern.plan_install(["needsclient"])
    assert [c.project.slug for c in plan.changes] == ["needsclient"]
    assert any("Shaders" in p and "クライアント専用" in p for p in plan.problems)
    await fern.close()


async def test_server_search_filters_by_side(tmp_path):
    fern = await make(tmp_path, "fabric", side="server")
    await fern.search("x", source="modrinth")
    facets = json.loads(next(r for r in REQUESTS if r.url.path == "/v2/search").url.params["facets"])
    assert ["server_side:required", "server_side:optional", "server_side:unknown"] in facets
    await fern.close()


async def test_set_side_reports_installed_conflicts(fern):
    assert not await fern.execute(await fern.plan_install(["shaders", "alpha"]))
    fern._projects.clear()  # e.g. a fresh `fern side server` run: nothing cached yet
    conflicts = await fern.set_side("server")
    assert [(m.slug, why) for m, why in conflicts] == [("shaders", "クライアント専用")]
    assert "side = \"server\"" in fern.manifest.path.read_text("utf-8")
    await fern.set_side(None)
    assert "side" not in fern.manifest.path.read_text("utf-8")


async def test_plugin_environment_ignores_side(tmp_path):
    fern = await make(tmp_path, "paper", side="server")
    assert fern.manifest.side is None
    with pytest.raises(FernError):
        await fern.set_side("client")
    await fern.close()


# ------------------------------------------------------------------- hangar


async def test_hangar_fallback_with_dependencies_and_sha256(tmp_path):
    fern = await make(tmp_path, "paper")
    plan = await fern.plan_install(["HangarOnly"])
    # the newer Snapshot build is skipped; HgLib comes along as a required dependency
    assert [(c.file.source, c.project.name, c.file.version, c.dependency) for c in plan.changes] == [
        ("hangar", "HangarOnly", "1.0", False),
        ("hangar", "HgLib", "1.0", True),
    ]
    assert not await fern.execute(plan)
    mod = fern.manifest.find("HangarOnly")
    assert mod.sha256 == sha256(JAR_HANGAR) and mod.depends_on == ["51"]
    assert (fern.manifest.mods_path / "hg50-1.0.jar").read_bytes() == JAR_HANGAR
    await fern.close()


async def test_hangar_download_is_verified_with_sha256(tmp_path):
    fern = await make(tmp_path, "paper")
    plan = await fern.plan_install(["hg:HangarOnly"])
    plan.changes[0].file.sha256 = "0" * 64
    errors = await fern.execute(plan)
    assert any("ハッシュ" in e for e in errors)
    await fern.close()


async def test_hangar_velocity_ignores_minecraft_version(tmp_path):
    fern = await make(tmp_path, "velocity")
    plan = await fern.plan_install(["ProxyTool"])
    assert [(c.project.name, c.file.version) for c in plan.changes] == [("ProxyTool", "1.0")]
    versions = next(r for r in REQUESTS if r.url.path.endswith("/versions"))
    assert "platformVersion" not in versions.url.params
    await fern.close()


async def test_hangar_not_used_for_unsupported_platforms(tmp_path):
    fern = await make(tmp_path, "spigot")
    assert not fern.use_hangar
    with pytest.raises(FernError, match="Hangar"):
        await fern.resolve("hg:HangarOnly")
    fabric = await make(tmp_path / "f", "fabric")
    with pytest.raises(FernError, match="Hangar"):
        await fabric.resolve("https://hangar.papermc.io/dev/HangarOnly")
    await fern.close()
    await fabric.close()


async def test_scan_identifies_hangar_jars(tmp_path):
    fern = await make(tmp_path, "paper")
    (fern.manifest.mods_path / "renamed.jar").write_bytes(JAR_HANGAR)
    res = await fern.scan()
    assert [(m.source, m.name, m.version, m.sha256) for m in res.added] == [
        ("hangar", "HangarOnly", "1.0", sha256(JAR_HANGAR))
    ]
    await fern.close()


async def test_mod_versions_lists_every_file_for_the_environment(fern):
    await fern.execute(await fern.plan_install(["alpha"]))
    mod, files = await fern.mod_versions("alpha")
    assert mod.version == "1.0"
    assert [(f.version, f.release_type) for f in files] == [("2.0-beta", "beta"), ("1.0", "release"), ("0.95", "release")]


async def test_switch_to_older_version_pins_it(fern):
    await fern.execute(await fern.plan_install(["alpha"]))
    plan = await fern.plan_switch("alpha", "0.95")
    [change] = plan.changes  # libdep is already there
    assert (change.kind, change.downgrade, change.pin) == ("switch", True, True)
    assert not await fern.execute(plan)
    alpha = fern.manifest.find("alpha")
    assert (alpha.version, alpha.pinned) == ("0.95", True)
    assert sorted(p.name for p in fern.manifest.mods_path.iterdir()) == ["AAAA-0.95.jar", "DDDD-1.0.jar"]
    assert not (await fern.plan_updates()).changes  # pinned: update leaves it alone


async def test_switch_without_pin_and_to_newer(fern):
    await fern.execute(await fern.plan_install(["alpha"]))
    plan = await fern.plan_switch("alpha", "a2", pin=False)  # by version id, to the newer beta
    assert (plan.changes[0].downgrade, plan.changes[0].pin) == (False, False)
    assert not await fern.execute(plan)
    assert (fern.manifest.find("alpha").version, fern.manifest.find("alpha").pinned) == ("2.0-beta", False)


async def test_switch_rejects_current_and_unknown_versions(fern):
    await fern.execute(await fern.plan_install(["alpha"]))
    with pytest.raises(FernError, match="既に"):
        await fern.plan_switch("alpha", "1.0")
    with pytest.raises(FernError, match="ありません"):
        await fern.plan_switch("alpha", "9.9")
    with pytest.raises(FernError, match="インストールされていません"):
        await fern.plan_switch("nothing", "1.0")


# ----------------------------------------------------------------------- why


def _mod(slug: str, pid: str, deps=(), dependency=False) -> InstalledMod:
    return InstalledMod(slug, slug.title(), "modrinth", pid, "v", "1.0", f"{slug}.jar",
                        dependency=dependency, depends_on=list(deps))


async def test_why_follows_chains_up_to_mods_added_by_hand(fern):
    fern.manifest.mods = [
        _mod("alpha", "AAAA", ["DDDD"]),
        _mod("gamma", "GGGG", ["BBBB"]),
        _mod("beta", "BBBB", ["DDDD"], dependency=True),
        _mod("libdep", "DDDD", dependency=True),
    ]
    mod, chains = fern.why("libdep")
    assert mod.slug == "libdep"
    assert [[m.slug for m in c] for c in chains] == [["alpha"], ["beta", "gamma"]]
    assert fern.why("gamma")[1] == []


async def test_why_stops_at_cycles(fern):
    fern.manifest.mods = [_mod("a", "A", ["B"]), _mod("b", "B", ["A"], dependency=True)]
    assert [[m.slug for m in c] for c in fern.why("b")[1]] == [["a"]]


# ----------------------------------------------------------------- changelog


async def test_changelog_lists_versions_up_to_the_update(fern):
    fern.manifest.mods = [InstalledMod("alpha", "Alpha", "modrinth", "AAAA", "a05", "0.95", "a.jar", published="2026-01-15")]
    mod, files = await fern.changelog("alpha")
    # the beta in between is left out, as `update` wouldn't install it
    assert [(f.version, f.changelog) for f in files] == [("1.0", "- changes in 1.0")]
    fern.config.allow_prerelease = True
    _, files = await fern.changelog("alpha")
    assert [f.version for f in files] == ["2.0-beta", "1.0"]


async def test_changelog_is_empty_when_up_to_date(fern):
    fern.manifest.mods = [InstalledMod("alpha", "Alpha", "modrinth", "AAAA", "a1", "1.0", "a.jar", published="2026-02-01")]
    assert (await fern.changelog("alpha"))[1] == []


async def test_changelog_converts_curseforge_html(fern):
    fern.manifest.mods = [InstalledMod("oldonly", "Old Only", "curseforge", "777", "1", "2.0", "o.jar", published="2026-01-01")]
    _, files = await fern.changelog("oldonly")
    assert [(f.version, f.changelog) for f in files] == [("OldOnly 3.0", "- Fixed & improved")]


# ------------------------------------------------------------- search filters


def test_split_filters_takes_out_sort_and_category():
    f = split_filters("fast sort:Downloads cat:optimization render type:shader")
    assert (f.query, f.sort, f.category, f.kind) == ("fast render", "downloads", "optimization", "shader")
    f = split_filters("https://modrinth.com/mod/sodium")
    assert (f.query, f.sort, f.category, f.kind) == ("https://modrinth.com/mod/sodium", "relevance", None, None)


async def test_search_passes_sort_and_category(fern):
    REQUESTS.clear()
    await fern.search("", sort="downloads", category="optimization")
    mr = next(r for r in REQUESTS if r.url.path == "/v2/search")
    assert mr.url.params["index"] == "downloads"
    assert ["categories:optimization"] in json.loads(mr.url.params["facets"])
    # categories are Modrinth's, so CurseForge isn't asked
    assert not any(r.url.host == "api.curseforge.com" for r in REQUESTS)


async def test_search_sort_maps_to_curseforge(fern):
    REQUESTS.clear()
    await fern.search("x", sort="updated")
    cf = next(r for r in REQUESTS if r.url.path == "/v1/mods/search")
    assert cf.url.params["sortField"] == "3"


async def test_search_rejects_unknown_sort(fern):
    with pytest.raises(FernError):
        await fern.search("x", sort="stars")


# ---------------------------------------------------------------------- undo


def _jars(fern) -> list[str]:
    return sorted(p.name for p in fern.manifest.mods_path.iterdir())


async def test_undo_takes_back_an_install(fern):
    assert not await fern.execute(await fern.plan_install(["alpha"]))
    (snap, changes), = fern.history.entries()
    assert changes == ["[green]+[/] Alpha 1.0", "[green]+[/] Lib Dep 1.0"]
    res = fern.undo()
    assert fern.manifest.mods == [] and _jars(fern) == []
    # the added jars are set aside, not deleted
    assert sorted(res.moved) == ["mods/AAAA-1.0.jar", "mods/DDDD-1.0.jar"]
    assert (res.backup / "mods" / "AAAA-1.0.jar").read_bytes() == JAR_A
    assert not fern.history.snapshots()


async def test_undo_restores_the_replaced_jar(fern):
    assert not await fern.execute(await fern.plan_install(["alpha"]))
    assert not await fern.execute(await fern.plan_switch("alpha", "0.95"))
    assert _jars(fern) == ["AAAA-0.95.jar", "DDDD-1.0.jar"]
    fern.undo()
    assert _jars(fern) == ["AAAA-1.0.jar", "DDDD-1.0.jar"]
    assert (fern.manifest.mods_path / "AAAA-1.0.jar").read_bytes() == JAR_A
    alpha = fern.manifest.find("alpha")
    assert (alpha.version, alpha.pinned) == ("1.0", False)
    # one more step back: before the install
    fern.undo()
    assert _jars(fern) == []
    with pytest.raises(FernError):
        fern.undo()


async def test_undo_reverses_remove_and_toggle(fern):
    assert not await fern.execute(await fern.plan_install(["alpha"]))
    fern.toggle("alpha")
    fern.remove(["libdep"])
    assert _jars(fern) == ["AAAA-1.0.jar.disabled"]
    fern.undo()
    assert _jars(fern) == ["AAAA-1.0.jar.disabled", "DDDD-1.0.jar"]
    res = fern.undo()
    assert _jars(fern) == ["AAAA-1.0.jar", "DDDD-1.0.jar"] and not fern.manifest.find("alpha").disabled
    assert not res.moved  # the disabled jar is renamed back, not set aside


async def test_nothing_is_recorded_when_nothing_changes(fern):
    assert not await fern.execute(await fern.plan_install(["alpha"]))
    plan = await fern.plan_install(["alpha"])  # already installed
    await fern.execute(plan)
    fern.set_pinned("alpha", False)  # already unpinned
    assert len(fern.history.snapshots()) == 1


async def test_migration_is_one_undo_step(fern):
    assert not await fern.execute(await fern.plan_install(["alpha"]))
    res = await fern.migrate(await fern.plan_migration("1.20.1"))
    assert not res.rolled_back
    assert len(fern.history.snapshots()) == 2
    fern.undo()
    assert (fern.mc, _jars(fern)) == ("1.21.1", ["AAAA-1.0.jar", "DDDD-1.0.jar"])


# ------------------------------------------------ resource packs, shaders, data packs


async def test_packs_go_to_their_own_folders(fern):
    plan = await fern.plan_install(["faithful", "glow", "https://modrinth.com/datapack/terra"])
    assert [(c.project.slug, c.project.kind, c.file.version) for c in plan.changes] == [
        ("faithful", "resourcepack", "1.0"), ("glow", "shader", "1.0"), ("terra", "datapack", "2.0-dp"),
    ]
    assert not await fern.execute(plan)
    root = fern.manifest.root
    assert (root / "resourcepacks" / "RRRR-1.0.jar").read_bytes() == b"pack-bytes"
    assert (root / "shaderpacks" / "HHHH-1.0.jar").exists()
    assert (root / "datapacks" / "TTTT-2.0-dp.jar").read_bytes() == b"terra-dp"
    assert not any(fern.manifest.mods_path.iterdir())
    # kept across a reload, and found again by toggle / remove
    reloaded = Manifest.load(fern.manifest.path)
    assert {m.slug: m.kind for m in reloaded.mods} == {"faithful": "resourcepack", "glow": "shader", "terra": "datapack"}
    fern.toggle("faithful")
    assert (root / "resourcepacks" / "RRRR-1.0.jar.disabled").exists()
    fern.remove(["terra"])
    assert not (root / "datapacks" / "TTTT-2.0-dp.jar").exists()


async def test_data_pack_needs_the_type_unless_the_url_says_so(fern):
    plan = await fern.plan_install(["terra"])
    assert [(c.project.kind, c.file.version) for c in plan.changes] == [(None, "2.0")]  # the mod build
    plan = await fern.plan_install(["terra"], kind="datapack")
    assert [(c.project.kind, c.file.version) for c in plan.changes] == [("datapack", "2.0-dp")]
    plan = await fern.plan_install(["alpha"], kind="shader")
    assert not plan.changes and "シェーダー" in plan.problems[0]


async def test_pack_updates_use_the_pack_loader(fern):
    assert not await fern.execute(await fern.plan_install(["terra"], kind="datapack"))
    plan = await fern.plan_updates()
    assert not plan.changes and not plan.problems  # the newer mod build isn't an update for the data pack


async def test_client_packs_are_refused_on_servers(paper):
    plan = await paper.plan_install(["faithful"])
    assert not plan.changes and "サーバー環境" in plan.problems[0]
    plan = await paper.plan_install(["terra"], kind="datapack")
    assert [c.file.version for c in plan.changes] == ["2.0-dp"]
    assert paper.manifest.datapacks_dir == "world/datapacks"


async def test_undo_puts_packs_back(fern):
    assert not await fern.execute(await fern.plan_install(["faithful"]))
    fern.remove(["faithful"])
    fern.undo()
    assert (fern.manifest.root / "resourcepacks" / "RRRR-1.0.jar").exists()


# -------------------------------------------------------------------- .mrpack


async def test_mrpack_round_trip(fern, tmp_path_factory):
    import zipfile

    from fern import mrpack

    assert not await fern.execute(await fern.plan_install(["alpha", "oldonly", "faithful"]))
    assert not await fern.execute(await fern.plan_install(["terra"], kind="datapack"))
    (fern.manifest.root / "config").mkdir()
    (fern.manifest.root / "config" / "alpha.toml").write_text("x = 1")
    out = fern.manifest.root / "out" / "pack.mrpack"
    res = await fern.export_mrpack(out, "2.0", include=["config"])
    assert (res.files, res.overrides) == (4, 2)  # alpha, libdep, faithful, terra / oldonly (CurseForge), config
    with zipfile.ZipFile(out) as z:
        index = json.loads(z.read("modrinth.index.json"))
        assert sorted(z.namelist()) == ["modrinth.index.json", "overrides/config/alpha.toml", "overrides/mods/oldonly-3.0.jar"]
    assert index["dependencies"] == {"minecraft": "1.21.1", "fabric-loader": "0.16.9"}
    assert {f["path"] for f in index["files"]} == {
        "mods/AAAA-1.0.jar", "mods/DDDD-1.0.jar", "resourcepacks/RRRR-1.0.jar", "datapacks/TTTT-2.0-dp.jar"
    }
    assert all(len(f["hashes"]["sha512"]) == 128 for f in index["files"])

    other = tmp_path_factory.mktemp("other")
    manifest = init_environment(other, "o", "1.21.1", "fabric")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with Fern(manifest, Config(curseforge_api_key="test-key"), client) as f2:
        res = await f2.import_mrpack(out)
        assert (res.downloaded, res.overrides, res.errors) == (4, 2, [])
        assert (other / "config" / "alpha.toml").read_text() == "x = 1"
        assert {(m.slug, m.kind) for m in f2.manifest.mods} == {
            ("alpha", None), ("libdep", None), ("faithful", "resourcepack"), ("oldonly", None), ("terra", "datapack")
        }
        # one undo step takes the whole import back
        f2.undo()
        assert f2.manifest.mods == []
        with pytest.raises(mrpack.PackError, match="1.21.1 / fabric"):
            f2.manifest.minecraft = "1.20.1"
            await f2.import_mrpack(out)


async def test_mrpack_rejects_paths_outside_the_setup(fern):
    import zipfile

    pack = fern.manifest.root / "evil.mrpack"
    with zipfile.ZipFile(pack, "w") as z:
        z.writestr("modrinth.index.json", json.dumps({
            "game": "minecraft", "dependencies": {"minecraft": "1.21.1", "fabric-loader": "0.16.9"},
            "files": [{"path": "../escape.jar", "hashes": {"sha1": "x"}, "downloads": ["https://cdn.modrinth.com/AAAA/a1.jar"]}],
        }))
        z.writestr("overrides/../../escape.txt", "no")
    res = await fern.import_mrpack(pack)
    assert len(res.errors) == 2 and res.downloaded == 0
    assert not (fern.manifest.root.parent / "escape.jar").exists()
    assert not (fern.manifest.root.parent.parent / "escape.txt").exists()


# ------------------------------------------------------------ review fixes


async def test_pack_updates_never_pull_in_mods(fern):
    assert not await fern.execute(await fern.plan_install(["glow"]))
    newer = mr_version("HHHH", "h2", "2.0", b"shader-2", loaders=("iris",), deps=["DDDD"], date="2026-03-01")
    MR_VERSIONS["HHHH"].insert(0, newer)
    try:
        plan = await fern.plan_updates()
    finally:
        MR_VERSIONS["HHHH"].remove(newer)
    assert [(c.project.slug, c.file.version) for c in plan.changes] == [("glow", "2.0")]


async def test_versions_and_changelog_reuse_the_list_from_a_check(fern):
    assert not await fern.execute(await fern.plan_install(["alpha"]))
    assert not await fern.execute(await fern.plan_switch("alpha", "0.95", pin=False))
    lists = lambda: [r for r in REQUESTS if r.url.path == "/v2/project/AAAA/version"]  # noqa: E731
    REQUESTS.clear()
    assert (await fern.plan_updates(["alpha"])).changes
    assert len(lists()) == 1  # a check always asks
    _, files = await fern.changelog("alpha")
    await fern.mod_versions("alpha")
    assert len(lists()) == 1 and [f.version for f in files] == ["1.0"]
    await fern.plan_updates(["alpha"])
    assert len(lists()) == 2


def _pack_entry(root, name: str, data: bytes) -> InstalledMod:
    (root / "resourcepacks").mkdir(exist_ok=True)
    (root / "resourcepacks" / name).write_bytes(data)
    return InstalledMod(name, name, "modrinth", name, "v", "1", name, kind="resourcepack")


async def test_snapshots_link_packs_instead_of_copying(fern):
    root = fern.manifest.root
    fern.manifest.mods = [_pack_entry(root, "big.zip", b"x" * 1000)]
    fern.manifest.save()
    snap = fern.history.record()
    assert (snap.path / "files" / "resourcepacks" / "big.zip").samefile(root / "resourcepacks" / "big.zip")


async def test_snapshots_are_ordered_by_recorded_time(fern):
    fern.manifest.save()
    first = fern.history.record()
    second = fern.history.record()
    # local clocks can go back (DST): the folder name of the newer one sorts first
    renamed = second.path.with_name("00000000-000000-000000000")
    second.path.rename(renamed)
    assert [s.path for s in fern.history.snapshots()] == [renamed, first.path]


async def test_undo_sets_aside_a_file_it_replaces(fern):
    assert not await fern.execute(await fern.plan_install(["alpha"]))
    fern.set_pinned("alpha", True)
    jar = fern.manifest.mods_path / "AAAA-1.0.jar"
    jar.unlink()
    jar.write_bytes(b"edited by hand")  # a different file under the same name
    res = fern.undo()
    assert jar.read_bytes() == JAR_A
    assert (res.backup / "mods" / "AAAA-1.0.jar").read_bytes() == b"edited by hand"


async def test_undo_refuses_snapshots_pointing_outside(fern):
    fern.manifest.save()
    snap = fern.history.record()
    (snap.path / "meta.json").write_text(json.dumps({"time": snap.time + 1, "files": ["../outside.jar"]}))
    with pytest.raises(FernError):
        fern.undo()
    assert not (fern.manifest.root.parent / "outside.jar").exists()


async def test_undo_only_the_confirmed_change(fern):
    assert not await fern.execute(await fern.plan_install(["alpha"]))
    shown = fern.history.snapshots()[0].path
    fern.toggle("alpha")  # came in after the confirmation
    with pytest.raises(FernError):
        fern.undo(expected=shown)
    assert fern.manifest.find("alpha").disabled


async def test_mrpack_cannot_touch_fern_files(fern):
    import zipfile

    fern.manifest.save()
    before = fern.manifest.path.read_bytes()
    pack = fern.manifest.root / "evil.mrpack"
    with zipfile.ZipFile(pack, "w") as z:
        z.writestr("modrinth.index.json", json.dumps({
            "game": "minecraft", "dependencies": {"minecraft": "1.21.1", "fabric-loader": "0.16.9"},
            "files": [{"path": ".FERN/history/x/meta.json", "hashes": {"sha1": sha(JAR_A)},
                       "downloads": ["https://cdn.modrinth.com/AAAA/a1.jar"]}],
        }))
        z.writestr("overrides/fern.toml", "[environment]\nminecraft = '1.0'\nloader = 'forge'\n")
        z.writestr("overrides/.fern/history/1/meta.json", "{}")
    res = await fern.import_mrpack(pack)
    assert len(res.errors) == 3 and res.downloaded == res.overrides == 0
    assert fern.manifest.path.read_bytes() == before
    assert not (fern.manifest.root / ".fern" / "history" / "1").exists()


async def test_mrpack_download_sets_aside_the_file_it_replaces(fern):
    import zipfile

    (fern.manifest.mods_path / "AAAA-1.0.jar").write_bytes(b"older copy")
    pack = fern.manifest.root / "p.mrpack"
    with zipfile.ZipFile(pack, "w") as z:
        z.writestr("modrinth.index.json", json.dumps({
            "game": "minecraft", "dependencies": {"minecraft": "1.21.1", "fabric-loader": "0.16.9"},
            "files": [{"path": "mods/AAAA-1.0.jar", "hashes": {"sha1": sha(JAR_A)},
                       "downloads": ["https://cdn.modrinth.com/AAAA/a1.jar"]}],
        }))
    res = await fern.import_mrpack(pack)
    assert res.downloaded == 1 and (fern.manifest.mods_path / "AAAA-1.0.jar").read_bytes() == JAR_A
    assert (res.backup / "mods" / "AAAA-1.0.jar").read_bytes() == b"older copy"
