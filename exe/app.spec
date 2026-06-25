# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the IELTS Reading desktop app (onedir build)."""
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

PROJECT = r"D:\AI\claude practice\english-reading"
WORDNET = r"C:\Users\dangq\AppData\Roaming\nltk_data\corpora\wordnet.zip"
# rclone binary used for Google Drive sync (bundled at the _internal root).
RCLONE = r"C:\Users\dangq\AppData\Local\Microsoft\WinGet\Packages\Rclone.Rclone_Microsoft.Winget.Source_8wekyb3d8bbwe\rclone-v1.74.3-windows-amd64\rclone.exe"

datas = []
binaries = []
hiddenimports = []

# Pull in packages whose submodules/data PyInstaller can miss.
# NOTE: nltk is deliberately NOT collected whole — collect_all("nltk") drags in
# nltk.classify.scikitlearn -> the entire scikit-learn / scikit-image / scipy
# stack (~800 MB). The app only needs the WordNet lemmatizer.
for pkg in ("uvicorn", "fastapi", "starlette", "anyio", "openai",
            "pydantic", "dotenv", "click", "h11"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("api")
hiddenimports += [
    "api", "api.main", "generate_passage", "model_config", "openai_client",
    # Only the NLTK pieces the lemmatizer touches
    "nltk", "nltk.stem", "nltk.stem.wordnet", "nltk.corpus",
    "nltk.corpus.reader", "nltk.corpus.reader.wordnet",
    "nltk.data", "nltk.tokenize",
]

# Application data files (placed at bundle root to match the code's path logic)
datas += [
    (os.path.join(PROJECT, "frontend"), "frontend"),
    (os.path.join(PROJECT, "words.db"), "."),
    (os.path.join(PROJECT, "grammar.db"), "."),
    (os.path.join(PROJECT, "newwords.db"), "."),
    (os.path.join(PROJECT, "gram-vocab-scale.json"), "."),
    (os.path.join(PROJECT, "subdomains.json"), "."),
    (os.path.join(PROJECT, ".env"), "."),
    (os.path.join(PROJECT, "passages"), "passages"),
    (WORDNET, os.path.join("nltk_data", "corpora")),
    (RCLONE, "."),
]

a = Analysis(
    [os.path.join(PROJECT, "exe", "launcher.py")],
    pathex=[PROJECT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # GUI toolkits
        "tkinter", "matplotlib", "PyQt5", "PyQt6", "PySide2", "PySide6",
        "PyQt5.sip", "sip",
        # Scientific / ML stack (not used by this app; huge)
        "numpy", "scipy", "pandas", "sklearn", "scikit_learn",
        "skimage", "scikit_image", "numba", "llvmlite", "sympy",
        "tables", "bokeh", "dask", "distributed", "intake", "xarray",
        "statsmodels", "patsy", "gensim", "joblib", "threadpoolctl",
        "torch", "tensorflow", "PIL", "Pillow", "cv2", "networkx",
        "zope", "zmq", "tornado",
        # Notebook / dev tooling
        "IPython", "notebook", "ipykernel", "jupyter", "jupyter_client",
        "jupyter_core", "nbconvert", "nbformat", "pytest", "test", "tests",
        # Other unused heavy bits from the env
        "whisper", "playwright", "selenium",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="IELTS-Reading",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # hidden terminal; progress is shown in the web UI instead
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="IELTS-Reading",
)
