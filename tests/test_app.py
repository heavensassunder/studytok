"""Offline API smoke tests (no real Gemini key or network traffic)."""
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from app import db, gemini, main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "studytok.db")
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(main, "UPLOAD_DIR", uploads)
    db.init_db()
    return TestClient(main.app)


def pdf_bytes():
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 50 750 Td (Mitosis creates two identical daughter cells.) Tj ET")
    page[NameObject('/Contents')] = writer._add_object(stream)
    font = DictionaryObject({NameObject('/F1'): writer._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica')}))})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): font})
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def make_unit(client):
    uid = client.post('/api/units', json={'name': 'Biology'}).json()['id']
    r = client.post(f'/api/units/{uid}/documents', files={'file': ('mitosis.pdf', pdf_bytes(), 'application/pdf')})
    assert r.status_code == 200, r.text
    return uid


def test_unit_upload_and_no_false_demo(client):
    assert client.get('/api/health').json()['ok']
    uid = client.post('/api/units', json={'name': 'Biology'}).json()['id']
    assert client.post(f'/api/units/{uid}/documents', files={'file': ('bad.txt', b'no', 'text/plain')}).status_code == 400
    res = client.post(f'/api/units/{uid}/documents', files={'file': ('mitosis.pdf', pdf_bytes(), 'application/pdf')})
    assert res.status_code == 200, res.text
    assert res.json()['pages'] == 1
    assert client.get(f'/api/units/{uid}/documents').json()[0]['char_count'] > 10
    failed = client.post(f'/api/units/{uid}/generate-feed')
    assert failed.status_code == 502
    assert 'Add at least one key' in failed.json()['detail']
    assert client.get(f'/api/units/{uid}/feed').json() == []
    assert client.delete(f'/api/units/{uid}').status_code == 200
    assert client.get('/api/units').json() == []


def test_feed_generation(client, monkeypatch):
    uid = make_unit(client)
    monkeypatch.setattr(main.ai, 'generate_feed_cards', lambda text, covered=None: [
        {'type': 'flashcard', 'front': 'What is mitosis?', 'back': 'Creates two daughter cells', 'extra': '',
         'hook': '', 'prediction': {'question':'What happens to the parent cell?',
             'options':['It splits into two','It becomes a larger cell'], 'correct_index':0},
         'visual': {'kind': 'cell_division', 'labels': ['Parent cell', 'Daughter cells'], 'caption': 'Concept sketch', 'icon': 'cell'},
         'scene': [{'action': a, 'text': t} for a,t in zip(
             ('enter','draw','point','caption'),
             ('Mitosis','Parent cell','Two daughter cells','Mitosis creates two identical daughter cells'))]}
    ])
    assert client.post(f'/api/units/{uid}/generate-feed').json()['count'] == 1
    card = client.get(f'/api/units/{uid}/feed').json()[0]
    assert card['front'] == 'What is mitosis?'
    assert card['visual'] == {'kind': 'cell_division', 'labels': ['Parent cell', 'Daughter cells'], 'caption': 'Concept sketch', 'icon': 'cell'}
    assert [beat['action'] for beat in card['scene']] == ['enter','draw','point','caption']
    assert card['prediction']['correct_index'] == 0
    saved = client.put(f'/api/cards/{card["id"]}/bookmark', json={'saved': True})
    assert saved.status_code == 200
    assert saved.json()['saved'] is True
    assert len(client.get('/api/bookmarks').json()) == 1
    assert client.get(f'/api/units/{uid}/feed').json()[0]['bookmark_id'] == saved.json()['bookmark_id']
    # Bookmark is a snapshot, not a pointer to a card that regeneration deletes.
    assert client.delete(f'/api/units/{uid}/feed').status_code == 200
    assert client.get(f'/api/units/{uid}/feed').json() == []
    assert client.get('/api/bookmarks').json()[0]['front'] == card['front']
    assert client.get('/api/bookmarks').json()[0]['scene'] == card['scene']
    assert client.get('/api/bookmarks').json()[0]['prediction'] == card['prediction']
    assert client.delete(f'/api/bookmarks/{saved.json()["bookmark_id"]}').status_code == 200
    assert client.get('/api/bookmarks').json() == []


def test_bookmark_idempotent_and_unit_delete(client, monkeypatch):
    uid = make_unit(client)
    monkeypatch.setattr(main.ai, 'generate_feed_cards', lambda text, covered=None: [
        {'type': 'key_point', 'front': 'Two cells', 'back': 'From one parent cell', 'extra': '',
         'hook': 'How can one cell become two?'}])
    client.post(f'/api/units/{uid}/generate-feed')
    card_id = client.get(f'/api/units/{uid}/feed').json()[0]['id']
    assert client.get(f'/api/units/{uid}/feed').json()[0]['hook'] == 'How can one cell become two?'
    path = f'/api/cards/{card_id}/bookmark'
    assert client.put(path, json={'saved': True}).json()['saved']
    assert client.put(path, json={'saved': True}).json()['saved']
    assert len(client.get('/api/bookmarks').json()) == 1
    generated = client.post(f'/api/units/{uid}/generate-feed').json()
    assert generated['count'] == 0 and generated['duplicates_skipped'] == 1
    assert len(client.get('/api/bookmarks').json()) == 1
    assert client.get(f'/api/units/{uid}/feed').json()[0]['bookmark_id']
    assert not client.put(path, json={'saved': False}).json()['saved']
    assert client.get('/api/bookmarks').json() == []
    client.put(path, json={'saved': True})
    assert client.delete(f'/api/units/{uid}').status_code == 200
    assert client.get('/api/bookmarks').json() == []


def test_quiz_grading_and_hidden_answers(client, monkeypatch):
    uid = make_unit(client)
    monkeypatch.setattr(main.ai, 'generate_quiz', lambda text: [
        {'type':'mcq', 'question':'Which process?', 'options':['Mitosis','Osmosis'],
         'correct_answer':'Mitosis', 'explanation':'In the PDF.'},
        {'type':'open','question':'What does it create?','options':[],
         'correct_answer':'Two identical daughter cells','explanation':'In the PDF.'}])
    qid = client.post(f'/api/units/{uid}/generate-quiz').json()['quiz_id']
    qs = client.get(f'/api/quizzes/{qid}').json()['questions']
    assert all(q['correct_answer'] == '' for q in qs)
    mcq = client.post(f'/api/quizzes/{qid}/questions/{qs[0]["id"]}/answer',json={'user_answer':'Mitosis'})
    assert mcq.json()['score'] == 100
    assert client.get(f'/api/quizzes/{qid}').json()['questions'][0]['correct_answer'] == 'Mitosis'
    # If AI fails, don't silently grade via keyword matching.
    fail = client.post(f'/api/quizzes/{qid}/questions/{qs[1]["id"]}/answer',json={'user_answer':'Two cells'})
    assert fail.status_code == 502
    assert client.get(f'/api/quizzes/{qid}').json()['questions'][1]['answer'] is None


def test_key_rotation(client, monkeypatch):
    gemini.add_key('A'*30, 'first')
    gemini.add_key('B'*30, 'second')
    responses = []
    class FakeResponse:
        def __init__(self, status, text, data=None):
            self.status_code, self.text, self._data = status, text, data
        def json(self): return self._data
    class FakeClient:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, url, headers, json):
            assert '?key=' not in url
            responses.append(headers['x-goog-api-key'])
            if headers['x-goog-api-key'].startswith('A'):
                return FakeResponse(429, 'RESOURCE_EXHAUSTED')
            return FakeResponse(200, '', {'candidates':[{'content':{'parts':[{'text':'Success'}]}}]})
    monkeypatch.setattr(gemini.httpx, 'Client', FakeClient)
    assert gemini.generate_content('hello') == 'Success'
    assert responses == ['A'*30, 'B'*30]
    assert [k['status'] for k in client.get('/api/keys').json()] == ['exhausted','active']
    assert client.get('/api/keys').json()[0]['masked'] != 'A'*30


def test_history_appends_unique_cards_and_resumes(client, monkeypatch):
    uid = make_unit(client)
    calls = []
    batches = [
        [dict(type='key_point', concept='mitosis daughter cells', front='How does mitosis make daughter cells?',
              back='It produces two identical daughter cells.', extra='')],
        [dict(type='key_point', concept='daughter cells mitosis', front='How are cells produced by mitosis?',
              back='Two identical daughter cells are formed.', extra=''),
         dict(type='definition', concept='cell division', front='Define cell division',
              back='A parent cell divides.', extra='')],
    ]
    def generate(text, covered=None):
        calls.append((text, covered))
        return batches[min(len(calls)-1, 1)]
    monkeypatch.setattr(main.ai, 'generate_feed_cards', generate)
    path = f'/api/units/{uid}/generate-feed'
    assert client.post(path).json()['count'] == 1
    first = client.get(f'/api/units/{uid}/feed').json()[0]
    assert client.put(f'/api/units/{uid}/history', json={'last_viewed_id':first['id']}).json()['next_index'] == 1
    second = client.post(path).json()
    assert second == {'count':1,'total':2,'duplicates_skipped':1}
    assert 'mitosis daughter cells' in calls[1][1]
    cards = client.get(f'/api/units/{uid}/feed').json()
    assert cards[0]['id'] == first['id']
    assert client.get(f'/api/units/{uid}/history').json()['next_index'] == 1
    assert client.put(f'/api/units/{uid}/history', json={'last_viewed_id':cards[-1]['id']}).json()['next_index'] == 2
    assert client.get('/api/history').json()[0]['next_index'] == 2
    # Invalid/stale IDs cannot move the pointer, nor can another unit's cards.
    other = client.post('/api/units', json={'name':'Another'}).json()['id']
    assert client.put(f'/api/units/{other}/history',json={'last_viewed_id':first['id']}).status_code == 400
    assert client.get(f'/api/units/{uid}/history').json()['next_index'] == 2
    assert client.put(f'/api/units/{uid}/history', json={'last_viewed_id':None}).json()['next_index'] == 0
    assert client.get(f'/api/units/{uid}/feed').json() == cards
    assert client.delete(f'/api/units/{uid}').status_code == 200
    assert client.get('/api/history').json()[0]['id'] == other


def test_generation_failure_does_not_erase_history_or_cursor(client, monkeypatch):
    uid = make_unit(client)
    monkeypatch.setattr(main.ai, 'generate_feed_cards', lambda text, covered=None: [
        dict(type='key_point', front='Mitosis', back='Two cells', extra='')])
    path = f'/api/units/{uid}/generate-feed'
    client.post(path)
    cards = client.get(f'/api/units/{uid}/feed').json()
    with main.get_conn() as conn:
        cursor = conn.execute('SELECT next_page FROM feed_generation WHERE unit_id=?',(uid,)).fetchone()[0]
    def fail(text, covered=None): raise RuntimeError('quota exhausted')
    monkeypatch.setattr(main.ai, 'generate_feed_cards', fail)
    assert client.post(path).status_code == 502
    assert client.get(f'/api/units/{uid}/feed').json() == cards
    with main.get_conn() as conn:
        assert conn.execute('SELECT next_page FROM feed_generation WHERE unit_id=?',(uid,)).fetchone()[0] == cursor


def test_rotating_page_windows_cover_later_pdf_sections(client, monkeypatch):
    from app import history
    uid = make_unit(client)
    # Existing single page was uploaded by make_unit; additional pages simulate a long document.
    with main.get_conn() as conn:
        did = conn.execute('SELECT id FROM documents WHERE unit_id=?',(uid,)).fetchone()[0]
        conn.executemany('INSERT INTO document_pages(document_id,page_number,text) VALUES(?,?,?)',
                         [(did,i, f'Unique topic on page {i}: '+str(i)*3950) for i in range(2,9)])
        conn.commit()
    first,next_cursor=history.page_window(uid,0,budget=4800)
    second,next_cursor2=history.page_window(uid,next_cursor,budget=4800)
    assert 'mitosis' in first.lower()
    assert 'Unique topic on page 2' in first
    assert 'Unique topic on page 3' in second
    assert next_cursor2 != next_cursor
    seen=set()
    cursor=0
    for _ in range(20):
        text,cursor=history.page_window(uid,cursor,budget=4800)
        for page in range(2,9):
            if f'Unique topic on page {page}' in text:
                seen.add(page)
    assert seen == set(range(2,9))


def test_older_cards_migrate_and_remain_in_history(tmp_path, monkeypatch):
    import sqlite3
    from app import db
    path=tmp_path/'old.db'
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE units (id INTEGER PRIMARY KEY, name TEXT, description TEXT)')
        conn.execute("INSERT INTO units VALUES(1,'Old unit','')")
        conn.execute('''CREATE TABLE cards(id INTEGER PRIMARY KEY,unit_id INTEGER,type TEXT,
            front TEXT,back TEXT,extra TEXT,order_index INTEGER)''')
        conn.execute("INSERT INTO cards VALUES(9,1,'key_point','Keep me','Old answer','',0)")
    monkeypatch.setattr(db,'DB_PATH',path)
    db.init_db()
    db.init_db()
    old = TestClient(main.app)
    assert old.get('/api/history').json()[0]['count'] == 1
    assert old.get('/api/units/1/feed').json()[0]['id'] == 9
    assert old.put('/api/units/1/history',json={'last_viewed_id':9}).json()['next_index'] == 1


def test_duplicate_filter_keeps_distinct_details_and_skips_rewordings():
    from app import history
    old = [{'concept':'mitosis daughter cells','front':'How does mitosis produce daughter cells?',
            'back':'It creates two identical cells.'}]
    reworded = {'concept':'daughter cells mitosis','front':'How are daughter cells created by mitosis?',
                'back':'Two identical daughter cells result.'}
    different = {'concept':'mitosis phases','front':'What are the phases of mitosis?',
                 'back':'Prophase, metaphase, anaphase, telophase.'}
    assert history.new_cards([reworded, different],old) == [different]
    # One-word, broad model concepts must not collapse unrelated cards.
    assert history.new_cards([{'concept':'mitosis','front':'What happens in anaphase?',
                               'back':'Chromatids separate.'}],
                             [{'concept':'mitosis','front':'What happens in prophase?',
                               'back':'Chromosomes condense.'}])


def test_empty_generation_keeps_history_and_pages_advance(client, monkeypatch):
    uid = make_unit(client)
    with main.get_conn() as conn:
        did=conn.execute('SELECT id FROM documents WHERE unit_id=?',(uid,)).fetchone()[0]
        conn.execute('INSERT INTO document_pages(document_id,page_number,text) VALUES(?,?,?)',
                     (did,2,'New material about osmosis. '*900))
        conn.commit()
    calls=[]
    def generate(text,covered=None):
        calls.append(text)
        if len(calls)==1:
            return [dict(type='key_point',front='Mitosis produces two cells',back='Cell division',extra='')]
        return []
    monkeypatch.setattr(main.ai,'generate_feed_cards',generate)
    path=f'/api/units/{uid}/generate-feed'
    assert client.post(path).json()['count']==1
    before=client.get(f'/api/units/{uid}/feed').json()
    with main.get_conn() as conn:
        previous=conn.execute('SELECT next_page FROM feed_generation WHERE unit_id=?',(uid,)).fetchone()[0]
    assert client.post(path).json()['count']==0
    with main.get_conn() as conn:
        current=conn.execute('SELECT next_page FROM feed_generation WHERE unit_id=?',(uid,)).fetchone()[0]
    assert current!=previous and calls[0]!=calls[1]
    assert client.get(f'/api/units/{uid}/feed').json()==before
