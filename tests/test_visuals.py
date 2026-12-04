"""Card visual metadata is restricted, persistent and backwards compatible."""
import json
import sqlite3

from app import ai, db


def test_visual_schema_and_generation(monkeypatch):
    raw = json.dumps([{
        "type": "definition", "front": "Mitosis", "back": "Produces two daughter cells", "extra": "",
        "visual": {"kind": "cell_division", "labels": ["Original", "Two cells"], "caption": "Simplified concept sketch"},
    }])
    prompts = []
    def respond(prompt):
        prompts.append(prompt)
        return raw
    monkeypatch.setattr(ai.gemini, "generate_content", respond)
    cards = ai.generate_feed_cards("Mitosis produces two daughter cells")
    assert cards[0]["visual"]["kind"] == "cell_division"
    assert 'Do not return HTML' in prompts[0]


def test_bad_visual_metadata_is_downgraded():
    assert ai.normalize_visual({"kind": "<script>", "labels": ["a", "b"]})["kind"] == "abstract"
    assert ai.normalize_visual({"kind": ["flow"], "labels": ["a", "b"]})["kind"] == "abstract"
    assert ai.normalize_visual({"kind": "flow", "labels": ["only one"]})["kind"] == "abstract"
    assert ai.normalize_visual("evil") == {"kind": "abstract", "labels": [], "caption": ""}
    art = ai.normalize_visual({"kind": "flow", "labels": ["a"*100, 3, "B", "C", "D", "E"], "caption": "z"*200})
    assert art["kind"] == "flow"
    assert len(art["labels"]) == 4
    assert max(map(len, art["labels"])) <= 36
    assert len(art["caption"]) == 90


def test_upgrade_preserves_old_cards(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE cards (id INTEGER PRIMARY KEY, unit_id INTEGER, type TEXT, front TEXT, back TEXT, extra TEXT, order_index INTEGER)")
        conn.execute("INSERT INTO cards VALUES(1, 7, 'key_point', 'Keep me', 'Old answer', '', 0)")
    monkeypatch.setattr(db, "DB_PATH", path)
    db.init_db()
    db.init_db()  # migration is idempotent
    with db.get_conn() as conn:
        card = conn.execute("SELECT * FROM cards WHERE id=1").fetchone()
        assert card["front"] == "Keep me"
        assert card["visual"] == "{}"
