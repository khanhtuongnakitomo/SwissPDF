"""Assemble a Windows x64 portable release using the project's locked Python environment."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OCR_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/eng.traineddata"
OCR_DIGEST = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"


def copy(src, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, target)


def copy_office(source, destination):
    # Keep the complete filter registry and content-import libraries. Trim translations and proofing data.
    extensions = source / "share/extensions"
    translations = source / "program/resource"
    def omitted(folder, names):
        parent = Path(folder)
        if parent == extensions:
            return [name for name in names if name.startswith("dict-") and name not in {"dict-en", "dict-vi"}]
        if parent == translations:
            return [name for name in names if (parent / name).is_dir() and
                    name not in {"common", "vi"} and not name.startswith("en")]
        return []
    if source == destination:
        return
    if source in destination.parents or destination in source.parents:
        raise SystemExit("Choose a LibreOffice source separate from the destination tree.")
    shutil.copytree(source, destination, dirs_exist_ok=True, ignore=omitted)


def copy_locked_packages(destination):
    site = (Path(sys.prefix) / "Lib/site-packages").resolve()
    lock = ROOT / "engine/requirements.lock"
    for line in lock.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, version = line.split("==")
        try:
            package = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            raise SystemExit(f"Install {name}=={version} from engine/requirements.lock.") from None
        if package.version != version or not package.files:
            raise SystemExit(f"Install the locked wheel for {name}=={version}.")
        for entry in package.files:
            source = Path(package.locate_file(entry)).resolve()
            # A wheel may also install console wrappers outside site-packages.
            # RECORD retains their paths; only local engine libraries and data are needed.
            if not source.is_relative_to(site) or "__pycache__" in entry.parts:
                continue
            if source.suffix in (".pyc", ".pyo") or source.name == "direct_url.json":
                continue
            copy(source, destination / source.relative_to(site))


def build_runtime(app):
    if os.name != "nt" or sys.prefix == sys.base_prefix or sys.version_info[:2] != (3, 11) or struct.calcsize("P") != 8:
        raise SystemExit("Run with the project's 64-bit Windows Python 3.11 virtual environment after installing requirements.lock.")
    base = Path(sys.base_prefix)
    runtime = app / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    version = f"python{sys.version_info.major}{sys.version_info.minor}"
    for name in ("python.exe", "python3.dll", version + ".dll", "LICENSE.txt"):
        copy(base / name, runtime / name)
    for dll in base.glob("vcruntime*.dll"):
        copy(dll, runtime / dll.name)
    for dll in (base / "DLLs").iterdir():
        if dll.suffix.lower() in (".pyd", ".dll") and not dll.name.startswith(("_test", "_ctypes_test", "_tkinter", "tcl", "tk")):
            copy(dll, runtime / "DLLs" / dll.name)
    skip = {"__pycache__", "site-packages", "test", "tests", "idlelib", "ensurepip", "tkinter", "turtledemo"}
    with zipfile.ZipFile(runtime / (version + ".zip"), "w", zipfile.ZIP_DEFLATED) as archive:
        for folder, dirs, names in os.walk(base / "Lib"):
            dirs[:] = [d for d in dirs if d not in skip]
            for name in names:
                source = Path(folder) / name
                if source.suffix not in (".pyc", ".pyo"):
                    archive.write(source, source.relative_to(base / "Lib"))
    (runtime / (version + "._pth")).write_text(
        f"{version}.zip\nDLLs\nLib/site-packages\n.\n", encoding="ascii")
    copy_locked_packages(runtime / "Lib/site-packages")
    model = ROOT / "src-tauri/resources/tessdata/eng.traineddata"
    model.parent.mkdir(parents=True, exist_ok=True)
    if not model.is_file() or hashlib.sha256(model.read_bytes()).hexdigest() != OCR_DIGEST:
        with tempfile.TemporaryDirectory(dir=model.parent) as tmp:
            downloaded = Path(tmp) / model.name
            urllib.request.urlretrieve(OCR_URL, downloaded)
            if hashlib.sha256(downloaded.read_bytes()).hexdigest() != OCR_DIGEST:
                raise SystemExit("The OCR model failed its integrity check.")
            downloaded.replace(model)
    copy(model, app / "tessdata" / model.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "App", help="Portable app folder. Full builds require an empty folder.")
    parser.add_argument("--libreoffice", type=Path, help="Copy an extracted LibreOffice directory into the app")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare-runtime", action="store_true", help="Prepare runtimes before the Rust build")
    mode.add_argument("--finish", action="store_true", help="Update code and the executable in an already prepared runtime folder")
    args = parser.parse_args()
    app = args.output.resolve()
    if not args.finish:
        if app.exists() and (not app.is_dir() or any(app.iterdir())):
            raise SystemExit("For a clean distribution, choose an empty --output folder. Use --finish to update a prepared folder.")
        build_runtime(app)
    if args.libreoffice:
        lo = args.libreoffice.resolve(strict=True)
        if not (lo / "program/soffice.exe").is_file():
            raise SystemExit("Provide the directory containing program/soffice.exe.")
        copy_office(lo, app / "LibreOffice")
    if args.prepare_runtime:
        return
    if not (app / "runtime/python.exe").is_file() or not (app / "tessdata/eng.traineddata").is_file():
        raise SystemExit("Prepare the document engine runtime first.")
    for source in (ROOT / "engine").glob("*.py"):
        if not source.name.startswith("test_"):
            copy(source, app / "engine" / source.name)
    copy(ROOT / "engine/requirements.lock", app / "engine/requirements.lock")
    for source in (ROOT / "README.md", ROOT / "THIRD-PARTY.md", *ROOT.glob("LICENSE*"), ROOT / "docs/swisspdf-windows.png"):
        if source.is_file():
            copy(source, app / source.relative_to(ROOT))
    if (ROOT / "licenses").is_dir():
        shutil.copytree(ROOT / "licenses", app / "licenses", dirs_exist_ok=True)
    if (ROOT / "ui/fonts").is_dir():
        for license_file in (ROOT / "ui/fonts").glob("*.txt"):
            copy(license_file, app / "licenses" / license_file.name)
    target = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "src-tauri/target"))
    binary = target / "release/swisspdf.exe"
    if not binary.is_file():
        raise SystemExit("Build the SwissPDF release executable with scripts/build-rust.ps1 first.")
    copy(binary, app / "SwissPDF.exe")
    loader = binary.parent / "WebView2Loader.dll"
    if loader.is_file():
        copy(loader, app / loader.name)
    print(app / "SwissPDF.exe")


if __name__ == "__main__":
    main()

