"""Small offline PDF passage retriever with real page references.

No vector database, embedding service or Node required. Existing installations
index older uploaded PDFs lazily the first time they ask a question.
"""
import heapq
import re
from .db import get_conn
from .pdf_utils import extract_pdf_pages

STOP = set("a an and are as at be by can could do does for from give how i in into is it me my of on or our that the their them there these this to was were what when where which who why will with would you your about explain simpler example concept using only pdf note notes question answer level more less exam work works mean means happen happens important please detail illustrate demonstrate".split())


def terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{2,}", text.lower())
    return {word[:-1] if word.endswith('s') and len(word) > 4 else word
            for word in words if word not in STOP}


def ensure_pages(unit_id: int):
    conn = get_conn()
    docs = conn.execute("""SELECT d.id, d.filepath FROM documents d WHERE d.unit_id=?
        AND NOT EXISTS (SELECT 1 FROM document_pages p WHERE p.document_id=d.id)""", (unit_id,)).fetchall()
    conn.close()
    for doc in docs:
        try:
            pages = extract_pdf_pages(doc['filepath'])
        except ValueError:
            continue  # Missing/unreadable original: never invent page citations.
        conn = get_conn()
        if conn.execute("SELECT 1 FROM documents WHERE id=?", (doc['id'],)).fetchone():
            conn.executemany("INSERT OR IGNORE INTO document_pages(document_id,page_number,text) VALUES(?,?,?)",
                             [(doc['id'], i, text) for i, text in enumerate(pages, 1)])
            conn.commit()
        conn.close()


def retrieve(unit_id: int, question: str, card_text: str, limit: int = 4) -> list[dict]:
    """Return top passages with filename/page, or [] when no relevant page exists."""
    ensure_pages(unit_id)
    qterms = terms(question)
    cterms = terms(card_text)
    if not qterms and not cterms:
        return []
    conn = get_conn()
    cursor = conn.execute("""SELECT d.id AS document_id, d.filename, p.page_number, p.text FROM document_pages p
        JOIN documents d ON d.id=p.document_id WHERE d.unit_id=? ORDER BY d.id,p.page_number""", (unit_id,))
    ranked = []
    index = 0
    for row in cursor:
        page = row['text']
        # Chunk *within* one page so citations remain precise and context stays small.
        for start in range(0, len(page), 1700):
            chunk = page[start:start + 2000]
            words = terms(chunk)
            qmatch = len(qterms & words)
            if qterms and not qmatch:
                continue
            cmatch = len(cterms & words)
            score = 4*qmatch + cmatch
            if score < 1:
                continue
            index += 1
            item = (score, -index, row['document_id'], row['filename'], row['page_number'], chunk)
            if len(ranked) < limit:
                heapq.heappush(ranked, item)
            elif item > ranked[0]:
                heapq.heapreplace(ranked, item)
    conn.close()
    return [{'id': f'S{i}', 'document_id': item[2], 'filename': item[3], 'page': item[4], 'text': item[5]}
            for i, item in enumerate(sorted(ranked, reverse=True), 1)]
