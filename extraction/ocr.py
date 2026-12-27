import csv
import hashlib
import io
import os
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tesseract_lines(
    image: Path, executable: str, psm: int
) -> tuple[str, dict[str, dict[str, int]]]:
    result = subprocess.run(
        [executable, str(image), "stdout", "tsv", "--psm", str(psm)],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    rows = csv.DictReader(io.StringIO(result.stdout), delimiter="\t")
    groups: dict[tuple[str, str, str], list[dict[str, str]]] = {}
    for row in rows:
        text = row.get("text", "").strip()
        if text:
            key = (row["block_num"], row["par_num"], row["line_num"])
            groups.setdefault(key, []).append(row)

    lines = []
    boxes = {}
    for words in groups.values():
        text = " ".join(word["text"].strip() for word in words)
        lines.append(text)
        boxes[text] = {
            "x": min(int(word["left"]) for word in words),
            "y": min(int(word["top"]) for word in words),
            "width": max(int(word["left"]) + int(word["width"]) for word in words)
            - min(int(word["left"]) for word in words),
            "height": max(int(word["top"]) + int(word["height"]) for word in words)
            - min(int(word["top"]) for word in words),
        }
    return "\n".join(lines), boxes


def _images(path: Path, work_dir: Path) -> Iterator[tuple[int, Path]]:
    with path.open("rb") as source:
        signature = source.read(8)
    if signature.startswith(b"%PDF-"):
        import fitz

        with fitz.open(path) as document:
            if not document.page_count:
                raise RuntimeError(f"No pages were rendered from {path.name}")
            for index, page in enumerate(document, 1):
                image = work_dir / f"page-{index:04}.png"
                page.get_pixmap(dpi=200).save(image)
                try:
                    yield index, image
                finally:
                    image.unlink(missing_ok=True)
        return
    if signature.startswith(b"\xff\xd8\xff") or signature.startswith(b"\x89PNG\r\n\x1a\n"):
        yield 1, path
        return
    raise ValueError(f"Unsupported document type: {path.name}")


def extract_documents(
    paths: list[Path],
    psm: int = 4,
    on_page: Callable[[str, int, str, bytes], None] | None = None,
) -> list[dict]:
    """OCR every image/PDF page and return seed-parser documents with provenance."""
    documents = []
    source_hashes = set()
    page_hashes = set()
    tesseract = os.environ.get("TESSERACT_PATH", "tesseract")
    for index, path in enumerate(paths, 1):
        source_hash = _file_hash(path)
        if source_hash in source_hashes:
            continue
        source_hashes.add(source_hash)
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp)
            for page_number, image in _images(path, work_dir):
                image_data = image.read_bytes()
                image_hash = hashlib.sha256(image_data).hexdigest()
                if image_hash in page_hashes:
                    continue
                page_hashes.add(image_hash)
                source_file = f"upload-{index}"
                if on_page is not None:
                    on_page(source_file, page_number, image_hash, image_data)
                del image_data
                text, line_boxes = _tesseract_lines(image, tesseract, psm)
                from rules.engine import parse

                document = parse(text)
                document.update(
                    file=source_file,
                    page=page_number,
                    box=None,
                    line_boxes=line_boxes,
                    text=text,
                    sha256=image_hash,
                )
                documents.append(document)
    return documents
