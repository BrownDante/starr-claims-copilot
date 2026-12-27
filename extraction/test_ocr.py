import fitz

import extraction.ocr as ocr


def test_exact_repeat_pdf_pages_are_saved_and_ocrd_once(tmp_path, monkeypatch):
    source = tmp_path / "repeat.pdf"
    document = fitz.open()
    for _ in range(2):
        document.new_page().insert_text((72, 72), "same synthetic page")
    document.save(source)
    document.close()
    monkeypatch.setattr(ocr, "_tesseract_lines", lambda *_args: ("same page", {}))
    saved_pages = []

    pages = ocr.extract_documents(
        [source],
        on_page=lambda source_file, page, digest, data: saved_pages.append(
            (source_file, page, digest, data[:8])
        ),
    )

    assert len(saved_pages) == 1
    assert saved_pages[0][0:2] == ("upload-1", 1)
    assert saved_pages[0][3] == b"\x89PNG\r\n\x1a\n"
    assert len(pages) == 1
    assert pages[0]["page"] == 1
