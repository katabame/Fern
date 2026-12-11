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
sha = lambda b: hashlib.sha1(b).hexdigest()


def mr_version(pid, vid, name, data, deps=(), vtype="release", date="2026-01-01"):
    return {
        "id": vid, "project_id": pid, "version_number": name, "version_type": vtype,
        "date_published": date, "game_versions": ["1.21.1"], "loaders": ["fabric"],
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
             mr_version("AAAA", "a1", "1.0", JAR_A, deps=["DDDD"], date="2026-02-01")],
    "DDDD": [mr_version("DDDD", "d1", "1.0", JAR_DEP)],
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
            return httpx.Response(200, json=MR_VERSIONS[path.split("/")[3]])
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
            return httpx.Response(200, json={"data": [CF_FILE]})
        if path == "/v1/mods/777":
            return httpx.Response(200, json={"data": CF_MOD})
    downloads = {
        "/AAAA/a1.jar": JAR_A, "/DDDD/d1.jar": JAR_DEP, "/oldonly-3.0.jar": JAR_CF,
    }
    if path in downloads:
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
