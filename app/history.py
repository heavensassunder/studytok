"""Incremental PDF coverage and conservative, local duplicate checks.

No embedding download: generation rotates over small page excerpts; concepts are
checked against *all* previously generated cards in this unit before insertion.
"""
import re
from difflib import SequenceMatcher
from .db import get_conn
from .retrieval import ensure_pages

STOP = set("the and for with from this that what does how why can will when which about into your these those give some more very have there their concept note notes idea explanation example happen works work important key point definition study question answer".split())


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", (text or "").casefold())) - STOP


def similar(a, b):
    """Prefer false negatives to collapsing different concepts in one topic."""
    ca, cb = tokens(a.get('concept')), tokens(b.get('concept'))
    # 'cell division' vs 'cell divides' can differ: also compare card content.
    if len(ca) >= 2 and len(cb) >= 2 and len(ca | cb) <= 8 and (ca == cb or len(ca & cb) / len(ca | cb) >= .8):
        return True
    fa, fb = tokens(a.get('front')), tokens(b.get('front'))
    ba, bb = tokens(a.get('back')), tokens(b.get('back'))
    if fa and fb and fa == fb:
        return True
    combined_a = fa | ba
    combined_b = fb | bb
    if len(combined_a & combined_b) >= 3 and len(combined_a & combined_b) / len(combined_a | combined_b) >= .76:
        return True
    normalized_a = ' '.join(sorted(combined_a))
    normalized_b = ' '.join(sorted(combined_b))
    return len(combined_a & combined_b) >= 3 and SequenceMatcher(None, normalized_a, normalized_b).ratio() >= .88


def new_cards(candidates, existing):
    result = []
    seen = list(existing)
    for candidate in candidates:
        if not any(similar(candidate, prior) for prior in seen):
            result.append(candidate)
            seen.append(candidate)
    return result


def page_window(unit_id, cursor, budget=18000):
    """Rotating window over PDF text (including later pages and new uploads)."""
    ensure_pages(unit_id)  # lazily index pre-upgrade PDFs
    conn = get_conn()
    rows = conn.execute("""SELECT d.filename,p.page_number,p.text FROM document_pages p
        JOIN documents d ON d.id=p.document_id WHERE d.unit_id=?
        ORDER BY d.id,p.page_number""", (unit_id,)).fetchall()
    conn.close()
    segments = []
    for row in rows:
        text = row['text'].strip()
        for offset in range(0, len(text), 4000):
            part = text[offset:offset+4000].strip()
            if part:
                segments.append(f"[{row['filename']} p.{row['page_number']}]\n{part}")
    if not segments:
        return '', 0
    start = cursor % len(segments)
    selected = []
    size = 0
    for i in range(len(segments)):
        part = segments[(start+i) % len(segments)]
        if selected and size + len(part) > budget:
            break
        selected.append(part)
        size += len(part)
    return '\n\n'.join(selected), (start + len(selected)) % len(segments)


def resume_index(conn, unit_id):
    cards = conn.execute("SELECT id FROM cards WHERE unit_id=? ORDER BY order_index,id", (unit_id,)).fetchall()
    row = conn.execute("SELECT last_viewed_id FROM history_progress WHERE unit_id=?", (unit_id,)).fetchone()
    ids = [r['id'] for r in cards]
    last_id = row['last_viewed_id'] if row else None
    return {"count": len(ids), "next_index": ids.index(last_id)+1 if last_id in ids else 0,
            "last_viewed_id": last_id if last_id in ids else None}
