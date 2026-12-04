"""AI logic: feed card generation, quiz generation, answer grading.

All prompts ask Gemini for strict JSON so we can parse reliably.
AI errors are surfaced; never replace PDF-based material with unrelated examples.
"""
import json
import re
from . import gemini

MAX_CHARS = 24000  # ~6000 tokens, safe for free tier
VISUAL_KINDS = {"abstract", "flow", "cycle", "compare", "orbit", "cell_division", "character", "graph"}


def normalize_visual(value) -> dict:
    """Treat AI visual suggestions as *data*, never executable markup/code."""
    if not isinstance(value, dict):
        return {"kind": "abstract", "labels": [], "caption": ""}
    kind = value.get("kind")
    if not isinstance(kind, str) or kind not in VISUAL_KINDS:
        kind = "abstract"
    labels = value.get("labels", [])
    if not isinstance(labels, list):
        labels = []
    labels = [v.strip()[:36] for v in labels if isinstance(v, str) and v.strip()][:4]
    caption = value.get("caption", "")
    caption = caption.strip()[:90] if isinstance(caption, str) else ""
    # Specific scenes require labels from the source. Never imply a process
    # or relationship when the model did not provide enough information.
    minimums = {"flow": 2, "cycle": 2, "compare": 2, "orbit": 2,
                "cell_division": 2, "character": 1, "graph": 2}
    if len(labels) < minimums.get(kind, 0):
        kind = "abstract"
        labels = []
        caption = ""
    return {"kind": kind, "labels": labels, "caption": caption}


def _clean_json(raw: str) -> str:
    raw = raw.strip()
    # Strip markdown code fences
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*```$", "", raw)
    # Find first [ or { and last matching
    start_arr = raw.find("[")
    start_obj = raw.find("{")
    starts = [s for s in (start_arr, start_obj) if s != -1]
    if not starts:
        return raw
    start = min(starts)
    end_arr = raw.rfind("]")
    end_obj = raw.rfind("}")
    end = max(end_arr, end_obj)
    if end > start:
        return raw[start:end + 1]
    return raw[start:]


def _parse_json(raw: str):
    cleaned = _clean_json(raw)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Try to fix trailing commas
        cleaned2 = re.sub(r",\s*([\]}])", r"\1", cleaned)
        return json.loads(cleaned2)


def _truncate(text: str) -> str:
    if len(text) <= MAX_CHARS:
        return text
    # Sample evenly across the document(s), instead of ignoring everything after page 1.
    sections = 6
    section_size = MAX_CHARS // sections
    step = (len(text) - section_size) / (sections - 1)
    return "\n\n[Excerpt from study material]\n".join(
        text[round(i * step):round(i * step) + section_size] for i in range(sections)
    )


# ---------- Real AI ----------

def generate_feed_cards(text: str) -> list[dict]:
    """Returns cards drawn from supplied PDF text."""
    if not text.strip():
        raise ValueError("No document text to generate cards from. Upload a PDF first.")
    prompt = f"""You are StudyTok, an AI that turns study PDFs into TikTok-style learning cards.

From the study text below, create 12-16 short, punchy cards for a vertical swipe feed.
Mix these types:
- "flashcard": front = question, back = answer (tap to flip)
- "key_point": front = the key idea (1-2 sentences), back = why it matters / example
- "definition": front = term, back = clear definition
- "did_you_know": front = "Did you know?" hook, back = surprising fact from the text

Rules:
- Each card must be SHORT (max ~40 words per side). TikTok-style, not an essay.
- Only use facts from the text. Do not invent.
- Return ONLY a JSON array, no other text. Each item: {{"type": "...", "front": "...", "back": "...", "extra": "", "visual": {{"kind": "flow", "labels": ["step 1", "step 2"], "caption": ""}}}}
- "extra" can be a short hint or empty string.
- Add a simple educational visual when useful, using one of these kinds: "flow" (2-4 ordered steps), "cycle" (2-4 repeating stages), "compare" (2 things contrasted), "orbit" (a central concept plus 1-3 related parts), "cell_division" (a cell splitting into two, only for that subject), "character" (a person demonstrating an action), "graph" (a trend with 2 labeled endpoints). Use "abstract" for anything that does not fit. Labels must be SHORT, taken from the source text, and in order. For character, label the action; for graph, only depict a rising trend if the text actually describes one; otherwise use abstract. No invented values or scientific claims. Caption is optional, max 10 words. The visuals are simplified concept sketches, not factual diagrams. Do not return HTML, SVG or JavaScript.

Study text:
---
{_truncate(text)}
---"""
    raw = gemini.generate_content(prompt)
    data = _parse_json(raw)
    if isinstance(data, dict):
        data = data.get("cards", [data])
    cards = []
    for item in data:
        if not isinstance(item, dict):
            continue
        t = str(item.get("type", "key_point")).lower()
        if t not in ("flashcard", "key_point", "definition", "did_you_know"):
            t = "key_point"
        front = str(item.get("front", "")).strip()
        back = str(item.get("back", "")).strip()
        if not front:
            continue
        cards.append({"type": t, "front": front, "back": back,
                      "extra": str(item.get("extra", "")).strip(),
                      "visual": normalize_visual(item.get("visual"))})
    if not cards:
        raise ValueError("AI returned no usable cards. Try again.")
    return cards


def generate_quiz(text: str) -> list[dict]:
    if not text.strip():
        raise ValueError("No document text to generate a quiz from. Upload a PDF first.")
    prompt = f"""You are StudyTok's quiz maker. From the study text below, create a quiz of 8 questions:
- 5 multiple-choice (type "mcq"): 4 options, correct_answer must exactly match one option.
- 3 open-ended (type "open"): no options, correct_answer = short model answer (1-2 sentences).

Rules:
- Questions must test understanding of THIS text only. Do not invent facts.
- Return ONLY a JSON array. Each item: {{"type": "mcq"|"open", "question": "...", "options": ["...", "...", "...", "..."], "correct_answer": "...", "explanation": "1 sentence why"}}
- For open questions, options = [].

Study text:
---
{_truncate(text)}
---"""
    raw = gemini.generate_content(prompt)
    data = _parse_json(raw)
    if isinstance(data, dict):
        data = data.get("questions", [data])
    qs = []
    for item in data:
        if not isinstance(item, dict):
            continue
        t = str(item.get("type", "mcq")).lower()
        q = str(item.get("question", "")).strip()
        if not q:
            continue
        if t == "mcq":
            opts = [str(o).strip() for o in item.get("options", []) if str(o).strip()]
            if len(opts) < 2:
                continue
            correct = str(item.get("correct_answer", "")).strip()
            if correct not in opts:
                match = next((o for o in opts if o.lower() == correct.lower()), None)
                if not match:
                    continue  # Never turn an arbitrary wrong option into the answer.
                correct = match
            qs.append({"type": "mcq", "question": q, "options": opts, "correct_answer": correct,
                       "explanation": str(item.get("explanation", "")).strip()})
        else:
            qs.append({"type": "open", "question": q, "options": [],
                       "correct_answer": str(item.get("correct_answer", "")).strip(),
                       "explanation": str(item.get("explanation", "")).strip()})
    if not qs:
        raise ValueError("AI returned no usable questions. Try again.")
    return qs


def grade_open_answer(question: str, model_answer: str, user_answer: str) -> tuple[int, str, bool]:
    """Returns (score 0-100, feedback, is_correct); fails visibly if AI unavailable."""
    user_answer = (user_answer or "").strip()
    if not user_answer:
        return 0, "No answer given.", False
    try:
        prompt = f"""You are a fair, encouraging teacher marking a student's answer.

Question: {question}
Model answer: {model_answer or "(no model answer provided — judge by general correctness)"}
Student answer: {user_answer}

Return ONLY JSON: {{"score": 0-100, "feedback": "2-3 sentences: what they got right, what to improve, and the key point they missed if any", "is_correct": true/false}}
is_correct = true if score >= 60."""
        raw = gemini.generate_content(prompt)
        data = _parse_json(raw)
        score = int(data.get("score", 0))
        score = max(0, min(100, score))
        feedback = str(data.get("feedback", "")).strip() or "Marked by AI."
        is_correct = score >= 60
        return score, feedback, is_correct
    except RuntimeError as e:
        raise RuntimeError("Could not mark this answer: " + str(e)) from e
