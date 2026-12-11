"""Core logic against a fake Modrinth + CurseForge served by httpx.MockTransport."""

import hashlib
import json

import httpx
import pytest

from fern.config import Config
from fern.core import Fern, init_environment

JAR_A = b"jar-a-bytes"
JAR_CF = b"jar-cf-bytes"
JAR_DEP = b"jar-dep-bytes"
JAR_A_OLD = b"jar-a-old-bytes"
JAR_DEP_OLD = b"jar-dep-old-bytes"
BROKEN = set()  # download paths that should fail
sha = lambda b: hashlib.sha1(b).hexdigest()


def mr_version(pid, vid, name, data, deps=(), vtype="release", date="2026-01-01", mc="1.21.1"):
    return {
        "id": vid, "project_id": pid, "version_number": name, "version_type": vtype,
        "date_published": date, "game_versions": [mc], "loaders": ["fabric"],
        "files": [{"filename": f"{pid}-{name}.jar", "primary": True, "size": len(data),
                   "url": f"https://cdn.modrinth.com/{pid}/{vid}.jar", "hashes": {"sha1": sha(data)}}],
        "dependencies": [{"project_id": d, "dependency_type": "required"} for d in deps],
    }


MR_PROJECTS = {
    "alpha": {"id": "AAAA", "slug": "alpha", "title": "Alpha", "project_type": "mod"},
    "AAAA": {"id": "AAAA", "slug": "alpha", "title": "Alpha", "project_type": "mod"},
    "libdep": {"id": "DDDD", "slug": "libdep", "title": "Lib Dep", "project_type": "mod"},
    "DDDD": {"id": "DDDD", "slug": "libdep", "title": "Lib Dep", "project_type": "mod"},
    "oldonly": {"id": "OOOO", "slug": "oldonly", "title": "Old Only", "project_type": "mod"},
}
MR_VERSIONS = {
    "AAAA": [mr_version("AAAA", "a2", "2.0-beta", b"newer-beta", vtype="beta", date="2026-03-01"),
             mr_version("AAAA", "a1", "1.0", JAR_A, deps=["DDDD"], date="2026-02-01"),
             # published *earlier* than a1: migrating must not treat this as a downgrade
             mr_version("AAAA", "a0", "0.9", JAR_A_OLD, deps=["DDDD"], date="2025-06-01", mc="1.20.1")],
    "DDDD": [mr_version("DDDD", "d1", "1.0", JAR_DEP),
             mr_version("DDDD", "d0", "0.9", JAR_DEP_OLD, date="2025-06-01", mc="1.20.1")],
    "OOOO": [],
}
CF_MOD = {"id": 777, "slug": "oldonly", "name": "Old Only", "summary": "cf", "downloadCount": 5,
          "authors": [{"name": "x"}], "links": {"websiteUrl": "https://cf/oldonly"}}
CF_FILE = {"id": 9001, "modId": 777, "displayName": "OldOnly 3.0", "fileName": "oldonly-3.0.jar",
           "downloadUrl": "https://edge.forgecdn.net/oldonly-3.0.jar", "hashes": [{"value": sha(JAR_CF), "algo": 1}],
           "fileLength": len(JAR_CF), "releaseType": 1, "fileDate": "2026-01-05", "gameVersions": ["1.21.1", "Fabric"],
           "dependencies": [], "isAvailable": True}


def handler(request: httpx.Request) -> httpx.Response:
    url, path = request.url, request.url.path
    if url.host == "api.modrinth.com":
        if path.startswith("/v2/project/") and path.endswith("/version"):
            mc = json.loads(url.params["game_versions"])[0]
            return httpx.Response(200, json=[v for v in MR_VERSIONS[path.split("/")[3]] if mc in v["game_versions"]])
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
    downloads = {
        "/AAAA/a1.jar": JAR_A, "/DDDD/d1.jar": JAR_DEP, "/oldonly-3.0.jar": JAR_CF,
        "/AAAA/a0.jar": JAR_A_OLD, "/DDDD/d0.jar": JAR_DEP_OLD,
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
