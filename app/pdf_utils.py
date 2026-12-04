"""Text extraction from text-based PDFs, using pure-Python pypdf for ARM/proot."""
from pathlib import Path
from pypdf import PdfReader


def extract_pdf_pages(filepath: str) -> list[str]:
    """Return page texts with their order preserved (including blank pages)."""
    if not Path(filepath).exists():
        raise ValueError("PDF file not found")
    try:
        reader = PdfReader(filepath)
        if reader.is_encrypted:
            raise ValueError("This PDF is password-protected. Unlock it before uploading.")
        texts = [(page.extract_text() or "") for page in reader.pages]
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("Could not read this PDF. Is it a valid text-based PDF?") from e
    if not any(text.strip() for text in texts):
        raise ValueError("No extractable text found. Scanned/image PDFs need OCR before uploading.")
    return texts


def extract_pdf_text(filepath: str) -> tuple[str, int]:
    """Backwards-compatible combined text and page count."""
    texts = extract_pdf_pages(filepath)
    return "\n".join(texts).strip(), len(texts)
