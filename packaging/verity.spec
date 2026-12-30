# Build from the repository root: pyinstaller --noconfirm packaging/verity.spec
a = Analysis(
    ["../src/verity/__main__.py"],
    pathex=["../src"],
    datas=[("../src/verity/icon.ico", "verity"), ("../src/verity/resources", "verity/resources")],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Verity", console=False, icon="../src/verity/icon.ico")
coll = COLLECT(exe, a.binaries, a.datas, name="Verity")
