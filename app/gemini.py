"""Gemini API client with automatic key rotation.

Tries keys in order. On quota / rate-limit errors (429, RESOURCE_EXHAUSTED)
marks the key as 'exhausted' and automatically rotates to the next key.
On invalid-key errors marks as 'invalid' and rotates.
"""
import httpx
from .db import get_conn, get_setting

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _mask_key(k: str) -> str:
    if len(k) <= 8:
        return "****"
    return k[:4] + "****" + k[-4:]


def list_keys():
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, label, api_key, status, usage_count, last_used_at, last_error, created_at FROM gemini_keys ORDER BY id"
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        out.append({
            "id": r["id"],
            "label": r["label"],
            "masked": _mask_key(r["api_key"]),
            "status": r["status"],
            "usage_count": r["usage_count"],
            "last_used_at": r["last_used_at"],
            "last_error": r["last_error"],
            "created_at": r["created_at"],
        })
    return out


def add_key(api_key: str, label: str = "") -> dict:
    api_key = (api_key or "").strip()
    if not api_key:
        raise ValueError("API key is empty")
    # Basic sanity: Gemini keys are long alphanumeric with - _
    if len(api_key) < 20:
        raise ValueError("That doesn't look like a Gemini API key (too short)")
    conn = get_conn()
    # Avoid duplicates
    existing = conn.execute("SELECT id FROM gemini_keys WHERE api_key=?", (api_key,)).fetchone()
    if existing:
        conn.close()
        raise ValueError("This key is already added")
    cur = conn.execute(
        "INSERT INTO gemini_keys(label, api_key, status) VALUES(?, ?, 'active')",
        (label or f"Key {conn.execute('SELECT COUNT(*) c FROM gemini_keys').fetchone()['c'] + 1}", api_key),
    )
    conn.commit()
    kid = cur.lastrowid
    conn.close()
    return {"id": kid, "label": label, "masked": _mask_key(api_key), "status": "active"}


def delete_key(key_id: int):
    conn = get_conn()
    conn.execute("DELETE FROM gemini_keys WHERE id=?", (key_id,))
    conn.commit()
    conn.close()


def reset_key(key_id: int):
    conn = get_conn()
    conn.execute("UPDATE gemini_keys SET status='active', last_error='' WHERE id=?", (key_id,))
    conn.commit()
    conn.close()


def reset_all_exhausted():
    conn = get_conn()
    conn.execute("UPDATE gemini_keys SET status='active', last_error='' WHERE status='exhausted'")
    conn.commit()
    conn.close()


def _mark_key(key_id: int, status: str, error: str = ""):
    conn = get_conn()
    conn.execute(
        "UPDATE gemini_keys SET status=?, last_error=?, last_used_at=datetime('now') WHERE id=?",
        (status, error[:500], key_id),
    )
    conn.commit()
    conn.close()


def _bump_usage(key_id: int):
    conn = get_conn()
    conn.execute(
        "UPDATE gemini_keys SET usage_count=usage_count+1, last_used_at=datetime('now'), last_error='' WHERE id=?",
        (key_id,),
    )
    conn.commit()
    conn.close()


def _get_rotatable_keys():
    """Keys eligible for rotation, in order added. Active first, then exhausted (retry last)."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, api_key, status FROM gemini_keys WHERE status IN ('active','exhausted') ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END, id"
    ).fetchall()
    conn.close()
    return [{"id": r["id"], "api_key": r["api_key"], "status": r["status"]} for r in rows]


def _is_quota_error(status_code: int, body: str) -> bool:
    b = body.lower()
    return (
        status_code == 429
        or "resource_exhausted" in b
        or "quota" in b
        or "rate limit" in b
        or "too many requests" in b
        or "exhausted" in b
    )


def _is_invalid_key(status_code: int, body: str) -> bool:
    b = body.lower()
    return status_code in (400, 401, 403) and (
        "api key not valid" in b or "api_key_invalid" in b or "invalid api key" in b
        or "api key was not found" in b
    )


def generate_content(prompt: str, model: str | None = None) -> str:
    """Call Gemini with auto-rotation. Returns generated text.

    Raises RuntimeError with user-friendly message if all keys fail.
    """
    model = model or get_setting("model", "gemini-2.5-flash")
    auto_rotate = get_setting("auto_rotate", "true").lower() == "true"
    keys = _get_rotatable_keys()

    if not keys:
        raise RuntimeError("No Gemini API keys added. Add at least one key in Settings.")

    if not auto_rotate:
        keys = keys[:1]

    last_error = ""
    tried = 0
    for k in keys:
        tried += 1
        url = f"{GEMINI_BASE}/{model}:generateContent"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 8192},
        }
        try:
            with httpx.Client(timeout=90) as client:
                resp = client.post(url, headers={"x-goog-api-key": k["api_key"]}, json=payload)
        except httpx.TimeoutException:
            last_error = "Request timed out. Check your internet connection."
            continue
        except httpx.RequestError:
            last_error = "Network error connecting to Gemini. Check your connection."
            continue

        if resp.status_code == 200:
            _bump_usage(k["id"])
            # If it was exhausted but now works, reactivate
            if k["status"] == "exhausted":
                _mark_key(k["id"], "active", "")
            try:
                data = resp.json()
                candidates = data.get("candidates", [])
                if not candidates:
                    last_error = "Gemini returned no candidates (content may have been blocked)."
                    continue
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts).strip()
                if not text:
                    last_error = "Gemini returned empty text."
                    continue
                return text
            except Exception as e:
                last_error = f"Could not parse Gemini response: {e}"
                continue

        body = resp.text[:800]
        if _is_quota_error(resp.status_code, body):
            _mark_key(k["id"], "exhausted", f"Quota exhausted (HTTP {resp.status_code})")
            last_error = f"Key #{k['id']} quota exhausted — rotating to next key…"
            continue
        elif _is_invalid_key(resp.status_code, body):
            _mark_key(k["id"], "invalid", f"Invalid key (HTTP {resp.status_code})")
            last_error = f"Key #{k['id']} is invalid — skipping."
            continue
        else:
            last_error = f"Gemini error (HTTP {resp.status_code}): {body[:200]}"
            # For 5xx, try next key too
            if resp.status_code >= 500:
                continue
            # For other errors, still try next key if rotation on
            if auto_rotate:
                continue
            break

    if tried > 1 or "rotat" in last_error:
        raise RuntimeError(f"All Gemini keys failed. {last_error} Add a fresh key in Settings, or reset exhausted keys.")
    raise RuntimeError(last_error or "Gemini request failed.")


def test_key(key_id: int) -> dict:
    """Test a single key with a tiny prompt. Returns {ok, message}."""
    conn = get_conn()
    row = conn.execute("SELECT api_key FROM gemini_keys WHERE id=?", (key_id,)).fetchone()
    conn.close()
    if not row:
        return {"ok": False, "message": "Key not found"}
    model = get_setting("model", "gemini-2.5-flash")
    url = f"{GEMINI_BASE}/{model}:generateContent"
    try:
        with httpx.Client(timeout=30) as client:
            resp = client.post(url, headers={"x-goog-api-key": row["api_key"]}, json={
                "contents": [{"parts": [{"text": "Reply with exactly: OK"}]}],
                "generationConfig": {"maxOutputTokens": 10},
            })
        if resp.status_code == 200:
            _mark_key(key_id, "active", "")
            return {"ok": True, "message": "Key works! ✓"}
        body = resp.text[:300]
        if _is_quota_error(resp.status_code, body):
            _mark_key(key_id, "exhausted", "Quota exhausted")
            return {"ok": False, "message": "Quota exhausted for this key."}
        if _is_invalid_key(resp.status_code, body):
            _mark_key(key_id, "invalid", "Invalid key")
            return {"ok": False, "message": "Invalid key. Check you pasted it correctly."}
        return {"ok": False, "message": f"Error {resp.status_code}: {body[:150]}"}
    except httpx.RequestError:
        return {"ok": False, "message": "Network error connecting to Gemini."}
