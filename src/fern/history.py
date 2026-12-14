"""Undo history: the environment as it was before each change Fern made.

Each change is a folder in ``.fern/history/`` with the previous fern.toml and the files Fern
managed at the time (the mods / plugins / packs and the server's top-level files). Downloaded
files are hard-linked where the file system allows it, so a snapshot costs almost no space:
Fern never writes into an existing download, it fetches a new file and replaces the old one.
Only the server's other files (run.sh and the like, which installers may rewrite) are copied.
"""

import filecmp
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from rich.markup import escape

from fern.i18n import tr
from fern.manifest import MANIFEST_NAME, InstalledMod, Manifest

KEEP = 20  # snapshots kept; older ones are deleted
META = "meta.json"
FILES = "files"


class HistoryError(Exception):
    pass


@dataclass
class Snapshot:
    path: Path
    time: float
    files: list[str]  # paths relative to the environment root

    def manifest(self) -> Manifest:
        return Manifest.load(self.path / MANIFEST_NAME)


@dataclass
class UndoResult:
    snapshot: Snapshot
    changes: list[str]
    restored: int = 0
    moved: list[str] = field(default_factory=list)  # files Fern had added, now in ``backup``
    backup: Path | None = None
    missing: list[str] = field(default_factory=list)  # snapshot files that couldn't be put back


def managed_files(manifest: Manifest) -> list[str]:
    """Files Fern placed in the environment, relative to its root, that exist now."""
    root = manifest.root
    paths = [f"{manifest.dir_name(m.kind)}/{m.disk_name}" for m in manifest.mods]
    if s := manifest.server:
        paths += s.files or [s.filename]
    return sorted({p for p in paths if (root / p).is_file()})


def _copied(manifest: Manifest) -> set[str]:
    """Managed files that may be changed in place, so snapshots copy them instead of linking."""
    s = manifest.server
    return {f for f in (s.files or [s.filename]) if not f.endswith(".jar")} if s else set()


def _inside(root: Path, rel: str) -> Path | None:
    """``root / rel``, or None when ``rel`` would leave ``root`` (a snapshot not written by Fern)."""
    p = Path(rel)
    if p.is_absolute() or p.drive or ".." in p.parts or not p.parts:
        return None
    return root / p


class History:
    def __init__(self, manifest: Manifest) -> None:
        self.manifest = manifest
        self.dir = manifest.root / ".fern" / "history"

    # --- recording -------------------------------------------------------

    def record(self) -> Snapshot:
        """Keep the environment as it is now, before a change."""
        root = self.manifest.root
        ns = time.time_ns()
        stamp = ns / 1e9
        # sorts by name in time order, also for several changes within a second
        path = self.dir / f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(ns // 10**9))}-{ns % 10**9:09d}"
        (path / FILES).mkdir(parents=True)
        files = managed_files(self.manifest)
        copied = _copied(self.manifest)
        made: set[Path] = set()
        for rel in files:
            dest = path / FILES / rel
            if dest.parent not in made:
                dest.parent.mkdir(parents=True, exist_ok=True)
                made.add(dest.parent)
            _place(root / rel, dest, link=rel not in copied)
        if self.manifest.path.exists():
            shutil.copy2(self.manifest.path, path / MANIFEST_NAME)
        else:
            self.manifest.save()  # hasn't been written yet: keep the state Fern has in memory
            shutil.copy2(self.manifest.path, path / MANIFEST_NAME)
        (path / META).write_text(json.dumps({"time": stamp, "files": files}), "utf-8")
        return Snapshot(path, stamp, files)

    def discard_if_unchanged(self, snap: Snapshot) -> None:
        """Drop a snapshot when the change left fern.toml as it was (nothing done, or it failed)."""
        try:
            same = (snap.path / MANIFEST_NAME).read_bytes() == self.manifest.path.read_bytes()
        except OSError:
            same = False
        if same:
            shutil.rmtree(snap.path, ignore_errors=True)
            for d in (self.dir, self.dir.parent):  # don't leave empty .fern/history behind
                try:
                    d.rmdir()
                except OSError:
                    break
        else:
            self._prune()

    def _prune(self) -> None:
        for old in self.snapshots()[KEEP:]:
            shutil.rmtree(old.path, ignore_errors=True)

    # --- reading ---------------------------------------------------------

    def snapshots(self) -> list[Snapshot]:
        """Newest first."""
        out = []
        for d in self.dir.glob("*/") if self.dir.is_dir() else ():
            try:
                meta = json.loads((d / META).read_text("utf-8"))
            except OSError, ValueError:
                continue  # half-written or foreign folder
            if (d / MANIFEST_NAME).is_file():
                out.append(Snapshot(d, float(meta.get("time", 0)), list(meta.get("files", []))))
        # by the recorded time: folder names are local time, which can go back (DST)
        return sorted(out, key=lambda s: (s.time, s.path.name), reverse=True)

    def entries(self) -> list[tuple[Snapshot, list[str]]]:
        """Each snapshot with what the change after it did, newest first."""
        snaps = self.snapshots()
        out = []
        after: Manifest = self.manifest
        for snap in snaps:
            try:
                before = snap.manifest()
            except Exception:  # noqa: BLE001 - a broken snapshot shouldn't hide the others
                continue
            out.append((snap, describe(before, after)))
            after = before
        return out

    # --- undoing ---------------------------------------------------------

    def undo(self, expected: Path | None = None) -> UndoResult:
        """Put the environment back as it was before the latest change, and forget that change."""
        snaps = self.snapshots()
        if not snaps:
            raise HistoryError(tr('元に戻せる変更がありません'))
        snap = snaps[0]
        if expected is not None and snap.path != expected:
            raise HistoryError(tr('確認のあとに別の変更があったため、元に戻しませんでした。もう一度確認してください'))
        before = snap.manifest()
        res = UndoResult(snap, describe(before, self.manifest))
        root = self.manifest.root
        if any(_inside(root, rel) is None for rel in snap.files):
            raise HistoryError(tr('{path} は Fern の記録ではないため使えません', path=snap.path))
        keep = set(snap.files)

        def set_aside(rel: str) -> None:
            """Move a file out of the way into this undo's backup folder (never just deleted)."""
            res.backup = res.backup or root / ".fern" / "backups" / f"{time.strftime('%Y%m%d-%H%M%S')}-undo"
            dest = res.backup / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(root / rel, dest)
            res.moved.append(rel)

        # files the change added: renamed ones (toggle: the same file, hard-linked in the
        # snapshot) get their old name back, the others are set aside
        for rel in managed_files(self.manifest):
            if rel not in keep:
                renamed = next(
                    (old for old in snap.files if not (root / old).exists() and _samefile(snap.path / FILES / old, root / rel)),
                    None,
                )
                if renamed:
                    (root / rel).rename(root / renamed)
                else:
                    set_aside(rel)

        for rel in snap.files:
            src, dest = snap.path / FILES / rel, root / rel
            if not src.exists():
                res.missing.append(rel)
                continue
            if dest.exists():
                if _same(src, dest):
                    continue
                set_aside(rel)
            _place(src, dest)  # the snapshot goes away next, so even copies can be linked back
            res.restored += 1

        shutil.copy2(snap.path / MANIFEST_NAME, self.manifest.path)
        loaded = Manifest.load(self.manifest.path)
        self.manifest.__dict__.update({k: v for k, v in loaded.__dict__.items() if k != "path"})
        shutil.rmtree(snap.path, ignore_errors=True)
        return res


def _place(src: Path, dest: Path, link: bool = True) -> None:
    """Hard-link ``src`` to ``dest`` (or copy it, if asked to or links aren't possible there)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if link:
        try:
            os.link(src, dest)
            return
        except OSError:
            pass  # another file system, or no hard links there
    shutil.copy2(src, dest)


def _samefile(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


def _same(a: Path, b: Path) -> bool:
    """Same content (compared in chunks: packs can be hundreds of MB)."""
    try:
        return a.samefile(b) or filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def describe(before: Manifest, after: Manifest) -> list[str]:
    """What changed from ``before`` to ``after``, one line each (Rich markup)."""
    lines: list[str] = []
    if (before.minecraft, before.loader) != (after.minecraft, after.loader):
        lines.append(tr('環境: {old} → {new}', old=f"{before.minecraft} / {before.loader}", new=f"{after.minecraft} / {after.loader}"))
    if before.side != after.side:
        lines.append(tr('side: {old} → {new}', old=before.side or "both", new=after.side or "both"))
    bs, as_ = before.server, after.server
    if (bs and (bs.software, bs.build)) != (as_ and (as_.software, as_.build)):
        old = f"{bs.software} {bs.version}" if bs else "-"
        new = f"{as_.software} {as_.version}" if as_ else "-"
        lines.append(tr('サーバー本体: {old} → {new}', old=escape(old), new=escape(new)))
    old_mods: dict[str, InstalledMod] = {m.project_id: m for m in before.mods}
    new_mods: dict[str, InstalledMod] = {m.project_id: m for m in after.mods}
    for pid, m in new_mods.items():
        name = escape(m.name)
        if (o := old_mods.get(pid)) is None:
            lines.append(f"[green]+[/] {name} {escape(m.version)}")
            continue
        if o.version_id != m.version_id:
            lines.append(f"[yellow]~[/] {name} {escape(o.version)} → {escape(m.version)}")
        if o.pinned != m.pinned:
            lines.append(tr('[cyan]~[/] {name}: 固定', name=name) if m.pinned else tr('[cyan]~[/] {name}: 固定を解除', name=name))
        if o.disabled != m.disabled:
            lines.append(tr('[cyan]~[/] {name}: 無効化', name=name) if m.disabled else tr('[cyan]~[/] {name}: 有効化', name=name))
    for pid, o in old_mods.items():
        if pid not in new_mods:
            lines.append(f"[red]-[/] {escape(o.name)} {escape(o.version)}")
    return lines
