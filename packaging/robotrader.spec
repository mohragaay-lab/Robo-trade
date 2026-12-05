# PyInstaller recipe for the installed Windows app.  Build:  pyinstaller packaging/robotrader.spec
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
younit_datas = collect_data_files("younit", excludes=["**/mcp_server/**"])  # includes EFG's signer (younit/_bin)
hidden = [m for m in collect_submodules("younit") if ".mcp_server" not in m] + collect_submodules("lightstreamer")

a = Analysis(
    [str(ROOT / "packaging" / "robotrader_main.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "robotrader" / "dashboard.html"), "robotrader"),
        (str(ROOT / ".env.example"), "defaults"),
        (str(ROOT / "stocks.txt"), "defaults"),
        *younit_datas,
    ],
    hiddenimports=hidden + ["pystray._win32", "PIL._tkinter_finder"],
    excludes=["mcp", "younit.mcp_server", "tkinter", "matplotlib", "numpy", "pandas", "pytest", "playwright"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Robo Trader",
    icon=str(ROOT / "packaging" / "robotrader.ico"),
    console=False,
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Robo Trader")
