import csv
import hashlib
import io
import os
import subprocess
import tempfile
from pathlib import Path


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


def _images(path: Path, work_dir: Path) -> list[Path]:
    data = path.read_bytes()
    if data.startswith(b"%PDF-"):
        import fitz

        pages = []
        with fitz.open(path) as document:
            for index, page in enumerate(document, 1):
                image = work_dir / f"page-{index:04}.png"
                page.get_pixmap(dpi=200).save(image)
                pages.append(image)
        if not pages:
            raise RuntimeError(f"No pages were rendered from {path.name}")
        return pages
    if data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n"):
        return [path]
    raise ValueError(f"Unsupported document type: {path.name}")


def extract_documents(paths: list[Path], psm: int = 4) -> list[dict]:
    """OCR every image/PDF page and return seed-parser documents with provenance."""
    documents = []
    source_hashes = set()
    page_hashes = set()
    tesseract = os.environ.get("TESSERACT_PATH", "tesseract")
    for index, path in enumerate(paths, 1):
        source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        if source_hash in source_hashes:
            continue
        source_hashes.add(source_hash)
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp)
            for page_number, image in enumerate(_images(path, work_dir), 1):
                image_hash = hashlib.sha256(image.read_bytes()).hexdigest()
                if image_hash in page_hashes:
                    continue
                page_hashes.add(image_hash)
                text, line_boxes = _tesseract_lines(image, tesseract, psm)
                from rules.engine import parse

                document = parse(text)
                document.update(
                    file=f"upload-{index}",
                    page=page_number,
                    box=None,
                    line_boxes=line_boxes,
                    text=text,
                    sha256=image_hash,
                )
                documents.append(document)
    return documents
