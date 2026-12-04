"""Text extraction from text-based PDFs, using pure-Python pypdf for ARM/proot."""
from pathlib import Path
from pypdf import PdfReader


def extract_pdf_text(filepath: str) -> tuple[str, int]:
    """Return extracted text and page count, or raise a user-friendly error."""
    if not Path(filepath).exists():
        raise ValueError("PDF file not found")
    try:
        reader = PdfReader(filepath)
        if reader.is_encrypted:
            raise ValueError("This PDF is password-protected. Unlock it before uploading.")
        pages = len(reader.pages)
        texts = [(page.extract_text() or "") for page in reader.pages]
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("Could not read this PDF. Is it a valid text-based PDF?") from e
    full = "\n".join(texts).strip()
    if not full:
        raise ValueError("No extractable text found. Scanned/image PDFs need OCR before uploading.")
    return full, pages
