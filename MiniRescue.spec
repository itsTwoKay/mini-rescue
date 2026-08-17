# PyInstaller build recipe. Produces a single double-clickable app.
# Windows:  pyinstaller MiniRescue.spec  ->  dist/MiniRescue.exe
# macOS:    pyinstaller MiniRescue.spec  ->  dist/MiniRescue.app
#
# Windows gets a one-file executable. macOS gets a proper .app folder bundle,
# because one-file and .app bundles fight with each other (and with Gatekeeper).

import sys

IS_MAC = sys.platform == "darwin"

a = Analysis(
    ["mini_rescue.py"],
    pathex=["."],
    binaries=[],
    datas=[],
    hiddenimports=[
        "minirescue.gui",
        "minirescue.eureka",
        "minirescue.mdns",
        "minirescue.rsa_min",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["numpy", "pandas", "matplotlib", "PIL", "pytest", "setuptools"],
)

pyz = PYZ(a.pure, a.zipped_data)

if IS_MAC:
    exe = EXE(
        pyz,
        a.scripts,
        exclude_binaries=True,
        name="MiniRescue",
        debug=False,
        strip=False,
        upx=False,
        console=False,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.zipfiles,
        a.datas,
        strip=False,
        upx=False,
        name="MiniRescue",
    )
    app = BUNDLE(
        coll,
        name="MiniRescue.app",
        bundle_identifier="net.minirescue.app",
        info_plist={
            "CFBundleShortVersionString": "1.0",
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.utilities",
            "NSLocalNetworkUsageDescription":
                "Mini Rescue talks to your speaker directly on your local "
                "network to hand it your Wi-Fi details.",
        },
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        name="MiniRescue",
        debug=False,
        strip=False,
        upx=False,
        console=False,
    )
