"""One local JSON request per process. Diagnostics and protocol output have separate streams."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ENGINE_DIR = Path(__file__).resolve().parent
APP_DIR = ENGINE_DIR.parent
sys.path.insert(0, str(ENGINE_DIR))


def configure():
    for candidate in (APP_DIR / "LibreOffice", APP_DIR / "App/LibreOffice"):
        soffice = candidate / "program/soffice.com"
        if soffice.is_file():
            os.environ.setdefault("SWISSPDF_SOFFICE", str(soffice))
            break
    for folder in (APP_DIR / "tessdata", APP_DIR / "src-tauri/resources/tessdata"):
        if (folder / "eng.traineddata").is_file():
            os.environ.setdefault("SWISSPDF_TESSDATA", str(folder))
            break


def file_path(name):
    path = Path(name)
    if not path.is_absolute() or not path.is_file():
        raise ValueError("Choose an existing local input file.")
    return path.resolve(strict=True)


def checked_output(path, staging):
    path = Path(path)
    if path.is_symlink() or path.parent.resolve() != staging or not path.is_file() or not path.stat().st_size:
        raise ValueError("The engine did not produce a complete output file.")
    return path


def publish(staged, folder):
    """Publish complete files without replacing an existing name, including on simultaneous runs."""
    published = []
    try:
        for source in staged:
            index = 1
            while True:
                name = source.name if index == 1 else f"{source.stem} ({index}){source.suffix}"
                target = folder / name
                try:
                    if os.name == "nt":
                        source.rename(target)  # Windows atomically refuses an occupied destination.
                    else:
                        os.link(source, target)
                    published.append((target, target.stat()))
                    break
                except FileExistsError:
                    index += 1
    except BaseException:
        for path, identity in published:
            if path.exists() and os.path.samestat(path.stat(), identity):
                path.unlink(missing_ok=True)
        raise
    return {"files": [str(path) for path, _ in published]}


def process_job(request, registry):
    tool, spec = registry[request["op"]]
    files = [file_path(name) for name in request["files"]]
    minimum = spec.get("minFiles", 1)
    if len(files) < minimum or (not spec["multiple"] and len(files) > 1):
        raise ValueError(f"Choose {'one file' if not spec['multiple'] else f'at least {minimum} files'} for this tool.")
    if any(path.suffix.lower()[1:] not in spec["inputs"] for path in files):
        raise ValueError("One of the files has an unsupported format for this tool.")
    supplied = request.get("opts") or {}
    opts = {}
    for field in spec["options"]:
        key = field["key"]
        value = str(supplied.get(key, field.get("default", "")))
        if field["type"] == "select":
            choices = field["choices"]
            if key == "target":
                choices = spec.get("targetsByInput", {}).get(files[0].suffix[1:].lower(), choices)
            if value not in choices:
                raise ValueError(f"Choose an available value for {field['label']}.")
        opts[key] = value
    folder = Path(request["destination"]) if request.get("destination") else files[0].parent
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError("Choose an existing destination folder.")
    folder = folder.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix=".swisspdf-", dir=folder, ignore_cleanup_errors=True) as scratch:
        staging = Path(scratch).resolve()
        paths = [checked_output(path, staging) for path in tool.run(spec["id"], files, opts, staging)]
        if not paths or len(set(paths)) != len(paths):
            raise ValueError("The engine returned an incomplete set of output files.")
        return publish(paths, folder)


def editor(office, request):
    binary = office.find_soffice()
    if not binary:
        raise ValueError("LibreOffice is required to open the editor.")
    exe = Path(binary)
    if exe.with_suffix(".exe").is_file():
        exe = exe.with_suffix(".exe")
    if request["action"] == "edit":
        path = file_path(request["file"])
        if path.suffix.lower()[1:] not in [*office.INPUTS, *office.DRAW_INPUTS, "pdf"]:
            raise ValueError("Choose a Word, Excel, PowerPoint, OpenDocument, or PDF file.")
        arg = str(path)
    else:
        flags = {"word": "--writer", "sheet": "--calc", "slides": "--impress"}
        arg = flags[request["kind"]]
    profile = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SwissPDF" / "Editor"
    profile.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([str(exe), f"-env:UserInstallation={profile.as_uri()}", "--nologo", "--nofirststartwizard", arg],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    return True


def office_preview(office, pdf_tools, source, page, cache):
    with tempfile.TemporaryDirectory(prefix="swisspdf-render-", dir=cache, ignore_cleanup_errors=True) as scratch:
        output = None
        if cache:
            # File contents and the original name both affect rendering (fields, external links).
            with source.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256")
            digest.update(os.fsencode(source))
            output = Path(cache) / (digest.hexdigest() + ".pdf")
            if output.is_file():
                return pdf_tools.preview(output, page)
        operation = "convert-drawing" if source.suffix.lower()[1:] in office.DRAW_INPUTS else "convert-office"
        rendered = office.run(operation, [source], {"target": "pdf"}, Path(scratch))[0]
        if output:
            try:
                os.replace(rendered, output)
            except PermissionError:
                if not output.is_file():
                    raise
        return pdf_tools.preview(output or rendered, page)


def dispatch(request):
    configure()
    import office
    import office_parts
    import pdf_tools
    action = request["action"]
    if action in ("new", "edit"):
        return editor(office, request)
    if action == "preview":
        source = file_path(request["file"])
        page = int(request.get("page", 1))
        extension = source.suffix.lower()[1:]
        if extension in office.INPUTS or extension in office.DRAW_INPUTS:
            return office_preview(office, pdf_tools, source, page, request.get("cache"))
        return pdf_tools.preview(source, page)
    registry = {spec["id"]: (module, spec) for module in (office, pdf_tools, office_parts) for spec in module.operations()}
    if action == "catalog":
        return {"operations": [spec for _, spec in registry.values()],
                "engines": {"libreoffice": office.find_soffice() or "Unavailable",
                            "pymupdf": importlib.metadata.version("pymupdf"),
                            "pillow": importlib.metadata.version("pillow")}}
    if action == "run":
        return process_job(request, registry)
    raise ValueError("Unknown action.")


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        # A native PDF library may write directly to fd 1. Preserve the protocol handle.
        sys.stdout.flush()
        protocol = os.fdopen(os.dup(1), "w", encoding="utf-8")
        os.dup2(2, 1)
        with contextlib.redirect_stdout(sys.stderr):
            result = dispatch(json.load(sys.stdin))
        reply = {"ok": True, "value": result}
    except Exception as exc:
        reply = {"ok": False, "error": str(exc) or type(exc).__name__}
    with protocol:
        json.dump(reply, protocol, ensure_ascii=False)


if __name__ == "__main__":
    main()

