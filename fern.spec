# PyInstaller spec: builds a single-file `fern` executable.
#   uv run --group build pyinstaller fern.spec
# Output: dist/fern (dist/fern.exe on Windows)

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# Textual imports widgets lazily and Rich loads its Unicode tables by name,
# so PyInstaller's static analysis misses them; collect them explicitly.
hiddenimports = collect_submodules("textual") + collect_submodules("rich._unicode_data")
datas = collect_data_files("fern") + collect_data_files("textual")

a = Analysis(
    ["src/fern/__main__.py"],
    pathex=["src"],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["textual.demo", "tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="fern",
    console=True,
    upx=False,
)
