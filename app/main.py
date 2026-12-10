"""StudyTok — FastAPI backend. Lightweight, runs in proot on Android."""
import json
import os
import uuid
import threading
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Literal

from .db import init_db, get_conn, get_setting, set_setting, UPLOAD_DIR
from .pdf_utils import extract_pdf_pages
from . import gemini, ai, retrieval, history

init_db()

app = FastAPI(title="StudyTok", version="1.0.0")
_generation_lock = threading.Lock()  # one generation at a time in this local, single-user app

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


# ---------- Models ----------
class UnitIn(BaseModel):
    name: str
    description: str = ""


class KeyIn(BaseModel):
    api_key: str
    label: str = ""


class SettingsIn(BaseModel):
    model: str | None = None
    auto_rotate: bool | None = None


class AnswerIn(BaseModel):
    user_answer: str = ""


class BookmarkIn(BaseModel):
    saved: bool


class HistoryProgressIn(BaseModel):
    last_viewed_id: int | None = None


class AskIn(BaseModel):
    source: Literal["feed", "saved"]
    card_id: int = Field(gt=0)
    question: str = Field(min_length=1, max_length=500)
    difficulty: Literal["eli5", "normal", "exam"] = "normal"


# ---------- Health ----------
@app.get("/api/health")
def health():
    return {"ok": True, "app": "StudyTok", "keys": len(gemini.list_keys())}


# ---------- Units ----------
@app.get("/api/units")
def list_units():
    conn = get_conn()
    rows = conn.execute("""
        SELECT u.*,
               (SELECT COUNT(*) FROM documents d WHERE d.unit_id=u.id) AS doc_count,
               (SELECT COUNT(*) FROM cards c WHERE c.unit_id=u.id) AS card_count
        FROM units u ORDER BY u.id DESC
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/units")
def create_unit(body: UnitIn):
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(400, "Unit name is required")
    conn = get_conn()
    cur = conn.execute("INSERT INTO units(name, description) VALUES(?, ?)", (name, body.description))
    conn.commit()
    uid = cur.lastrowid
    conn.close()
    return {"id": uid, "name": name, "description": body.description}


@app.delete("/api/units/{unit_id}")
def delete_unit(unit_id: int):
    conn = get_conn()
    unit = conn.execute("SELECT * FROM units WHERE id=?", (unit_id,)).fetchone()
    if not unit:
        conn.close()
        raise HTTPException(404, "Unit not found")
    docs = conn.execute("SELECT filepath FROM documents WHERE unit_id=?", (unit_id,)).fetchall()
    conn.execute("DELETE FROM units WHERE id=?", (unit_id,))
    conn.commit()
    conn.close()
    for d in docs:
        try:
            os.remove(d["filepath"])
        except OSError:
            pass
    return {"ok": True}


# ---------- Documents ----------
@app.get("/api/units/{unit_id}/documents")
def list_docs(unit_id: int):
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, unit_id, filename, size, pages, char_count, uploaded_at FROM documents WHERE unit_id=? ORDER BY id DESC",
        (unit_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/documents/{doc_id}/file")
def view_doc(doc_id: int):
    conn = get_conn()
    row = conn.execute("SELECT filename, filepath FROM documents WHERE id=?", (doc_id,)).fetchone()
    conn.close()
    if not row or not Path(row["filepath"]).is_file():
        raise HTTPException(404, "PDF not found")
    return FileResponse(row["filepath"], media_type="application/pdf",
                        filename=row["filename"], content_disposition_type="inline")


@app.post("/api/units/{unit_id}/documents")
async def upload_doc(unit_id: int, file: UploadFile = File(...)):
    conn = get_conn()
    unit = conn.execute("SELECT * FROM units WHERE id=?", (unit_id,)).fetchone()
    conn.close()
    if not unit:
        raise HTTPException(404, "Unit not found")
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported in v1")

    safe_name = Path(file.filename).name
    dest = UPLOAD_DIR / f"{uuid.uuid4().hex}.pdf"
    # Stream to disk with a hard cap: don't let large uploads exhaust phone storage.
    size = 0
    try:
        with open(dest, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 20 * 1024 * 1024:
                    raise HTTPException(413, "PDF is too large (20 MB limit).")
                f.write(chunk)
    except Exception:
        dest.unlink(missing_ok=True)
        raise

    try:
        page_texts = extract_pdf_pages(str(dest))
        pages = len(page_texts)
        text = "\n".join(page_texts).strip()
    except ValueError as e:
        try:
            os.remove(dest)
        except OSError:
            pass
        raise HTTPException(400, str(e))

    size = dest.stat().st_size
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO documents(unit_id, filename, filepath, size, pages, char_count, extracted_text) VALUES(?,?,?,?,?,?,?)",
        (unit_id, safe_name, str(dest), size, pages, len(text), text),
    )
    did = cur.lastrowid
    conn.executemany("INSERT INTO document_pages(document_id, page_number, text) VALUES(?,?,?)",
                     [(did, i, page) for i, page in enumerate(page_texts, start=1)])
    conn.commit()
    conn.close()
    return {"id": did, "filename": safe_name, "pages": pages, "char_count": len(text), "size": size}


@app.delete("/api/documents/{doc_id}")
def delete_doc(doc_id: int):
    conn = get_conn()
    row = conn.execute("SELECT filepath FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Document not found")
    conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    conn.commit()
    conn.close()
    try:
        os.remove(row["filepath"])
    except OSError:
        pass
    return {"ok": True}


def _unit_text(unit_id: int) -> str:
    conn = get_conn()
    rows = conn.execute("SELECT extracted_text FROM documents WHERE unit_id=? ORDER BY id", (unit_id,)).fetchall()
    conn.close()
    return "\n\n".join(r["extracted_text"] for r in rows if r["extracted_text"])


# ---------- Feed ----------
def _card_payload(row):
    card = dict(row)
    try:
        card["visual"] = ai.normalize_visual(json.loads(card["visual"] or "{}"))
    except (ValueError, TypeError):
        card["visual"] = ai.normalize_visual(None)
    try:
        card["scene"] = ai.normalize_scene(json.loads(card["scene"] or "[]"), card["visual"])
    except (ValueError, TypeError):
        card["scene"] = []
    try:
        card["prediction"] = ai.normalize_prediction(json.loads(card["prediction"] or "null")) if card["scene"] else None
    except (ValueError, TypeError):
        card["prediction"] = None
    return card


@app.get("/api/units/{unit_id}/feed")
def get_feed(unit_id: int):
    conn = get_conn()
    rows = conn.execute("""SELECT c.*, (SELECT b.id FROM bookmarks b WHERE b.unit_id=c.unit_id
        AND b.front=c.front AND b.back=c.back) AS bookmark_id
        FROM cards c WHERE c.unit_id=? ORDER BY c.order_index, c.id""", (unit_id,)).fetchall()
    conn.close()
    return [_card_payload(row) for row in rows]


@app.get("/api/history")
def list_history():
    conn = get_conn()
    units = conn.execute("SELECT id,name FROM units ORDER BY id DESC").fetchall()
    result = [{**dict(unit), **history.resume_index(conn, unit['id'])} for unit in units]
    conn.close()
    return result


@app.get("/api/units/{unit_id}/history")
def get_history(unit_id: int):
    conn = get_conn()
    if not conn.execute("SELECT 1 FROM units WHERE id=?", (unit_id,)).fetchone():
        conn.close()
        raise HTTPException(404, "Unit not found")
    result = history.resume_index(conn, unit_id)
    conn.close()
    return result


@app.put("/api/units/{unit_id}/history")
def put_history(unit_id: int, body: HistoryProgressIn):
    conn = get_conn()
    if not conn.execute("SELECT 1 FROM units WHERE id=?", (unit_id,)).fetchone():
        conn.close()
        raise HTTPException(404, "Unit not found")
    if body.last_viewed_id is not None and not conn.execute(
            "SELECT 1 FROM cards WHERE unit_id=? AND id=?", (unit_id, body.last_viewed_id)).fetchone():
        conn.close()
        raise HTTPException(400, "Card does not belong to this unit")
    conn.execute("INSERT INTO history_progress(unit_id,last_viewed_id) VALUES(?,?) "
                 "ON CONFLICT(unit_id) DO UPDATE SET last_viewed_id=excluded.last_viewed_id",
                 (unit_id, body.last_viewed_id))
    conn.commit()
    result = history.resume_index(conn, unit_id)
    conn.close()
    return result


@app.get("/api/bookmarks")
def list_bookmarks():
    conn = get_conn()
    rows = conn.execute("""SELECT b.*, u.name AS unit_name FROM bookmarks b
        JOIN units u ON u.id=b.unit_id ORDER BY b.saved_at DESC, b.id DESC""").fetchall()
    conn.close()
    return [_card_payload(row) for row in rows]


@app.put("/api/cards/{card_id}/bookmark")
def set_bookmark(card_id: int, body: BookmarkIn):
    conn = get_conn()
    card = conn.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
    if not card:
        conn.close()
        raise HTTPException(404, "Concept not found")
    if body.saved:
        conn.execute("""INSERT OR IGNORE INTO bookmarks(unit_id,type,front,back,extra,hook,prediction,visual,scene)
            VALUES(?,?,?,?,?,?,?,?,?)""", (card["unit_id"], card["type"], card["front"],
                               card["back"], card["extra"], card["hook"], card["prediction"],
                               card["visual"], card["scene"]))
    else:
        conn.execute("DELETE FROM bookmarks WHERE unit_id=? AND front=? AND back=?",
                     (card["unit_id"], card["front"], card["back"]))
    conn.commit()
    row = conn.execute("SELECT id FROM bookmarks WHERE unit_id=? AND front=? AND back=?",
                       (card["unit_id"], card["front"], card["back"])).fetchone()
    conn.close()
    return {"saved": bool(row), "bookmark_id": row["id"] if row else None}


@app.delete("/api/bookmarks/{bookmark_id}")
def delete_bookmark(bookmark_id: int):
    conn = get_conn()
    cur = conn.execute("DELETE FROM bookmarks WHERE id=?", (bookmark_id,))
    conn.commit()
    conn.close()
    if not cur.rowcount:
        raise HTTPException(404, "Bookmark not found")
    return {"ok": True}


@app.post("/api/ask")
def ask_card(body: AskIn):
    question = body.question.strip()
    if not question:
        raise HTTPException(400, "Enter a question.")
    table = "cards" if body.source == "feed" else "bookmarks"
    conn = get_conn()
    card = conn.execute(f"SELECT unit_id,front,back FROM {table} WHERE id=?", (body.card_id,)).fetchone()
    conn.close()
    if not card:
        raise HTTPException(404, "Concept not found")
    passages = retrieval.retrieve(card["unit_id"], question, card["front"] + " " + card["back"])
    try:
        return ai.answer_from_pages(question, dict(card), passages, body.difficulty)
    except (RuntimeError, ValueError) as e:
        raise HTTPException(502, str(e))


@app.post("/api/units/{unit_id}/generate-feed")
def generate_feed(unit_id: int):
    # Lock across the read / AI call / write so two taps cannot append duplicates.
    with _generation_lock:
        conn = get_conn()
        if not conn.execute("SELECT 1 FROM units WHERE id=?", (unit_id,)).fetchone():
            conn.close()
            raise HTTPException(404, "Unit not found")
        cursor_row = conn.execute("SELECT next_page FROM feed_generation WHERE unit_id=?", (unit_id,)).fetchone()
        cursor = cursor_row['next_page'] if cursor_row else 0
        existing = [dict(row) for row in conn.execute(
            "SELECT concept,front,back FROM cards WHERE unit_id=? ORDER BY order_index,id", (unit_id,))]
        conn.close()
        text, next_page = history.page_window(unit_id, cursor)
        if not text:
            raise HTTPException(400, "Upload at least one readable PDF to this unit first.")
        covered = [row['concept'] or row['front'] for row in existing]
        try:
            candidates = ai.generate_feed_cards(text, covered=covered)
            cards = history.new_cards(candidates, existing)
        except (RuntimeError, ValueError) as e:
            raise HTTPException(502, str(e))
        conn = get_conn()
        # Preserve all previous cards and IDs, so bookmarks and History survive.
        order = conn.execute("SELECT COALESCE(MAX(order_index),-1)+1 FROM cards WHERE unit_id=?", (unit_id,)).fetchone()[0]
        for i, c in enumerate(cards):
            visual = ai.normalize_visual(c.get("visual"))
            scene = ai.normalize_scene(c.get("scene"), visual)
            conn.execute(
                """INSERT INTO cards(unit_id,type,concept,front,back,extra,hook,prediction,visual,scene,order_index)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (unit_id, c["type"], c.get("concept", ""), c["front"], c.get("back", ""),
                 c.get("extra", ""), c.get("hook", ""),
                 json.dumps(ai.normalize_prediction(c.get("prediction")) if scene else None),
                 json.dumps(visual), json.dumps(scene), order+i),
            )
        conn.execute("INSERT INTO feed_generation(unit_id,next_page) VALUES(?,?) "
                     "ON CONFLICT(unit_id) DO UPDATE SET next_page=excluded.next_page", (unit_id, next_page))
        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM cards WHERE unit_id=?", (unit_id,)).fetchone()[0]
        conn.close()
        return {"count": len(cards), "total": total, "duplicates_skipped": len(candidates)-len(cards)}


@app.delete("/api/units/{unit_id}/feed")
def clear_feed(unit_id: int):
    # Legacy API: explicitly clearing the feed also clears its resume and coverage.
    conn = get_conn()
    conn.execute("DELETE FROM cards WHERE unit_id=?", (unit_id,))
    conn.execute("DELETE FROM history_progress WHERE unit_id=?", (unit_id,))
    conn.execute("DELETE FROM feed_generation WHERE unit_id=?", (unit_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


# ---------- Quiz ----------
@app.post("/api/units/{unit_id}/generate-quiz")
def generate_quiz(unit_id: int):
    text = _unit_text(unit_id)
    if not text.strip():
        raise HTTPException(400, "Upload at least one PDF to this unit first.")
    try:
        questions = ai.generate_quiz(text)
    except (RuntimeError, ValueError) as e:
        raise HTTPException(502, str(e))
    conn = get_conn()
    cur = conn.execute("INSERT INTO quizzes(unit_id) VALUES(?)", (unit_id,))
    qid = cur.lastrowid
    for i, q in enumerate(questions):
        conn.execute(
            "INSERT INTO questions(quiz_id, type, question, options, correct_answer, explanation, order_index) VALUES(?,?,?,?,?,?,?)",
            (qid, q["type"], q["question"], json.dumps(q["options"]), q["correct_answer"], q["explanation"], i),
        )
    conn.commit()
    conn.close()
    return {"quiz_id": qid, "count": len(questions)}


@app.get("/api/units/{unit_id}/quizzes")
def list_quizzes(unit_id: int):
    conn = get_conn()
    rows = conn.execute(
        "SELECT q.id, q.created_at, (SELECT COUNT(*) FROM questions WHERE quiz_id=q.id) AS qcount FROM quizzes q WHERE q.unit_id=? ORDER BY q.id DESC",
        (unit_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/quizzes/{quiz_id}")
def get_quiz(quiz_id: int):
    conn = get_conn()
    quiz = conn.execute("SELECT * FROM quizzes WHERE id=?", (quiz_id,)).fetchone()
    if not quiz:
        conn.close()
        raise HTTPException(404, "Quiz not found")
    qs = conn.execute("SELECT * FROM questions WHERE quiz_id=? ORDER BY order_index, id", (quiz_id,)).fetchall()
    out = []
    for q in qs:
        ans = conn.execute("SELECT * FROM answers WHERE question_id=? ORDER BY id DESC LIMIT 1", (q["id"],)).fetchone()
        out.append({
            "id": q["id"], "type": q["type"], "question": q["question"],
            "options": json.loads(q["options"] or "[]"),
            "correct_answer": q["correct_answer"] if ans else "",
            "explanation": q["explanation"] if ans else "",
            "answer": dict(ans) if ans else None,
        })
    conn.close()
    return {"id": quiz["id"], "unit_id": quiz["unit_id"], "created_at": quiz["created_at"], "questions": out}


@app.post("/api/quizzes/{quiz_id}/questions/{question_id}/answer")
def answer_question(quiz_id: int, question_id: int, body: AnswerIn):
    conn = get_conn()
    q = conn.execute("SELECT * FROM questions WHERE id=? AND quiz_id=?", (question_id, quiz_id)).fetchone()
    conn.close()
    if not q:
        raise HTTPException(404, "Question not found")
    user_answer = (body.user_answer or "").strip()
    if q["type"] == "mcq":
        is_correct = user_answer.lower() == (q["correct_answer"] or "").lower()
        score = 100 if is_correct else 0
        feedback = q["explanation"] or ("Correct! ✓" if is_correct else f"Correct answer: {q['correct_answer']}")
    else:
        try:
            score, feedback, is_correct = ai.grade_open_answer(q["question"], q["correct_answer"], user_answer)
        except (RuntimeError, ValueError) as e:
            raise HTTPException(502, str(e))
    conn = get_conn()
    conn.execute(
        "INSERT INTO answers(question_id, user_answer, is_correct, score, feedback) VALUES(?,?,?,?,?)",
        (question_id, user_answer, 1 if is_correct else 0, score, feedback),
    )
    conn.commit()
    conn.close()
    return {"is_correct": is_correct, "score": score, "feedback": feedback, "correct_answer": q["correct_answer"]}


# ---------- Gemini Keys ----------
@app.get("/api/keys")
def get_keys():
    return gemini.list_keys()


@app.post("/api/keys")
def post_key(body: KeyIn):
    try:
        return gemini.add_key(body.api_key, body.label)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/keys/{key_id}")
def remove_key(key_id: int):
    gemini.delete_key(key_id)
    return {"ok": True}


@app.post("/api/keys/{key_id}/test")
def test_key(key_id: int):
    return gemini.test_key(key_id)


@app.post("/api/keys/{key_id}/reset")
def reset_key(key_id: int):
    gemini.reset_key(key_id)
    return {"ok": True}


@app.post("/api/keys/reset-all")
def reset_all():
    gemini.reset_all_exhausted()
    return {"ok": True}


# ---------- Settings ----------
@app.get("/api/settings")
def get_settings():
    return {
        "model": get_setting("model", "gemini-2.5-flash"),
        "auto_rotate": get_setting("auto_rotate", "true").lower() == "true",
        "models": ["gemini-2.5-flash", "gemini-2.5-flash-lite"],
    }


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    if body.model:
        if not __import__("re").fullmatch(r"[a-zA-Z0-9._-]{3,80}", body.model):
            raise HTTPException(400, "Invalid model name")
        set_setting("model", body.model)
    if body.auto_rotate is not None:
        set_setting("auto_rotate", "true" if body.auto_rotate else "false")
    return get_settings()


# ---------- Static ----------
@app.get("/")
def root():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
