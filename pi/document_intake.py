"""Normalize document bundles into page records for the shared index."""
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZipFile

PDF = {".pdf"}
OFFICE = {".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".odt", ".odp", ".ods"}
IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
TEXT = {".md", ".txt", ".csv", ".tsv"}
SUPPORTED = PDF | OFFICE | IMAGES | TEXT
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024


def command(*args):
    if not shutil.which(args[0]):
        raise ValueError(f"Document intake requires {args[0]}")
    return subprocess.run(args, check=True, timeout=300, capture_output=True).stdout


def ocr(path):
    return command("tesseract", str(path), "stdout").decode("utf-8", errors="replace")


def store_image(path, root):
    """Keep immutable evidence after the intake staging directory is removed."""
    root.mkdir(parents=True, exist_ok=True)
    digest = sha256()
    with NamedTemporaryFile(dir=root, delete=False) as output:
        staged = Path(output.name)
        try:
            with path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
                    output.write(block)
            output.close()
            target = root / (digest.hexdigest() + path.suffix.lower())
            os.replace(staged, target)
            return str(target)
        finally:
            staged.unlink(missing_ok=True)


def pdf_pages(path, temp, evidence_root=None):
    output = command("pdftotext", "-layout", str(path), "-")
    pages = output.decode("utf-8", errors="replace").split("\f")
    if not pages[-1].strip() and len(pages) > 1:
        pages.pop()
    for number, text in enumerate(pages, 1):
        image = None
        if evidence_root is not None or not text.strip():
            target = temp / "ocr-page"
            command("pdftoppm", "-f", str(number), "-l", str(number),
                    "-r", "180", "-png", "-singlefile", str(path), str(target))
            rendered = target.with_suffix(".png")
            if not text.strip():
                text = ocr(rendered)
            if evidence_root is not None:
                image = store_image(rendered, evidence_root)
        yield number, text, image


def directory_pages(directory, mixed, evidence_root=None):
    if not directory.is_dir():
        raise ValueError("Ingest directory does not exist")
    paths = directory.rglob("*") if mixed else directory.iterdir()
    pages = {}
    with TemporaryDirectory(prefix="me4-convert-") as work:
        temp = Path(work)
        for path in sorted(paths):
            if not path.is_file() or path.is_symlink():
                continue
            suffix = path.suffix.lower()
            relative = path.relative_to(directory)
            stem = relative.with_suffix("").as_posix()
            if suffix == ".md":
                page = pages.setdefault(stem, ["", None])
                page[0] = path.read_text(encoding="utf-8", errors="replace")
            elif suffix == ".png" and path.with_suffix(".md").is_file():
                page = pages.setdefault(stem, ["", None])
                page[1] = store_image(path, evidence_root) if evidence_root else str(path.resolve())
            elif suffix == ".png" and not mixed:
                image = store_image(path, evidence_root) if evidence_root else str(path.resolve())
                pages.setdefault(stem, ["", image])
            elif mixed and suffix in SUPPORTED:
                if suffix in TEXT:
                    pages[relative.as_posix()] = [path.read_text(encoding="utf-8-sig", errors="replace"), None]
                elif suffix in IMAGES:
                    image = store_image(path, evidence_root) if evidence_root else None
                    pages[relative.as_posix()] = [ocr(path), image]
                else:
                    pdf = path
                    if suffix in OFFICE:
                        pdf = temp / path.with_suffix(".pdf").name
                        command("libreoffice", f"-env:UserInstallation={(temp / 'lo-profile').as_uri()}",
                                "--headless", "--convert-to", "pdf", "--outdir", str(temp), str(path))
                    for number, text, image in pdf_pages(pdf, temp, evidence_root):
                        pages[f"{relative.as_posix()}__p{number}"] = [text, image]
                    if suffix in OFFICE:
                        pdf.unlink()
    return pages


def read_pages(source, mixed=False, evidence_root=None):
    if not (mixed and source.is_file() and source.suffix.lower() == ".zip"):
        return directory_pages(source, mixed, evidence_root)
    with TemporaryDirectory(prefix="me4-bundle-") as work, ZipFile(source) as archive:
        root = Path(work)
        members = [entry for entry in archive.infolist()
                   if not entry.is_dir() and PurePosixPath(entry.filename).suffix.lower() in SUPPORTED]
        if sum(entry.file_size for entry in members) > MAX_ARCHIVE_BYTES:
            raise ValueError("Expanded document bundle exceeds 512 MiB")
        for entry in members:
            relative = PurePosixPath(entry.filename)
            if relative.is_absolute() or ".." in relative.parts or "\\" in entry.filename:
                raise ValueError("Unsafe document bundle member path")
            target = root.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
        pages = directory_pages(root, True, evidence_root)
        if evidence_root is None:
            return {key: [value[0], None] for key, value in pages.items()}
        return pages
