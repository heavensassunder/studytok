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
    monkeypatch.setattr(main.ai, 'generate_feed_cards', lambda text: [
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
    monkeypatch.setattr(main.ai, 'generate_feed_cards', lambda text: [
        {'type': 'key_point', 'front': 'Two cells', 'back': 'From one parent cell', 'extra': '',
         'hook': 'How can one cell become two?'}])
    client.post(f'/api/units/{uid}/generate-feed')
    card_id = client.get(f'/api/units/{uid}/feed').json()[0]['id']
    assert client.get(f'/api/units/{uid}/feed').json()[0]['hook'] == 'How can one cell become two?'
    path = f'/api/cards/{card_id}/bookmark'
    assert client.put(path, json={'saved': True}).json()['saved']
    assert client.put(path, json={'saved': True}).json()['saved']
    assert len(client.get('/api/bookmarks').json()) == 1
    client.post(f'/api/units/{uid}/generate-feed')
    assert len(client.get('/api/bookmarks').json()) == 1
    assert client.get(f'/api/units/{uid}/feed').json()[0]['bookmark_id']
    assert client.put(path, json={'saved': False}).status_code == 404  # old card was replaced
    new_id = client.get(f'/api/units/{uid}/feed').json()[0]['id']
    assert not client.put(f'/api/cards/{new_id}/bookmark', json={'saved': False}).json()['saved']
    assert client.get('/api/bookmarks').json() == []
    client.put(f'/api/cards/{new_id}/bookmark', json={'saved': True})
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
