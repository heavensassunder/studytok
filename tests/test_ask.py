"""Ask-card answers must use actual PDF pages from the card's unit."""
import json
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from app import db, main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'test.db')
    uploads = tmp_path / 'uploads'
    uploads.mkdir()
    monkeypatch.setattr(main, 'UPLOAD_DIR', uploads)
    db.init_db()
    return TestClient(main.app)


def make_pdf(texts):
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=612, height=792)
        stream = DecodedStreamObject()
        stream.set_data(b'BT /F1 12 Tf 50 750 Td (' + text.encode() + b') Tj ET')
        page[NameObject('/Contents')] = writer._add_object(stream)
        font = writer._add_object(DictionaryObject({NameObject('/Type'): NameObject('/Font'),
            NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')}))
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def setup_card(client, monkeypatch):
    uid = client.post('/api/units', json={'name': 'Science'}).json()['id']
    pdf = make_pdf(['Mitosis produces two identical daughter cells.',
                    'Chlorophyll absorbs light energy for photosynthesis.'])
    assert client.post(f'/api/units/{uid}/documents', files={'file': ('science.pdf', pdf, 'application/pdf')}).status_code == 200
    monkeypatch.setattr(main.ai, 'generate_feed_cards', lambda _, covered=None: [
        {'type':'key_point', 'front':'Plants and light', 'back':'Chlorophyll absorbs light', 'extra':''}])
    client.post(f'/api/units/{uid}/generate-feed')
    return uid, client.get(f'/api/units/{uid}/feed').json()[0]['id']


def test_ask_cites_real_page_and_lazily_reindexes_old_pdf(client, monkeypatch):
    uid, card_id = setup_card(client, monkeypatch)
    # Simulate a PDF uploaded before document_pages existed.
    with db.get_conn() as conn:
        conn.execute('DELETE FROM document_pages')
        conn.commit()
    prompts = []
    def fake(prompt):
        prompts.append(prompt)
        return json.dumps({'found':True, 'answer':'It absorbs light energy.', 'source_ids':['S1']})
    monkeypatch.setattr(main.ai.gemini, 'generate_content', fake)
    res = client.post('/api/ask', json={'source':'feed','card_id':card_id,
        'question':'What does chlorophyll absorb?', 'difficulty':'eli5'})
    assert res.status_code == 200, res.text
    source = res.json()['sources'][0]
    assert source['filename'] == 'science.pdf' and source['page'] == 2
    file_res = client.get(f"/api/documents/{source['document_id']}/file")
    assert file_res.status_code == 200
    assert file_res.headers['content-type'] == 'application/pdf'
    assert 'Chlorophyll absorbs light energy' in prompts[0]
    assert 'Mitosis produces' not in prompts[0]
    with db.get_conn() as conn:
        assert conn.execute('SELECT COUNT(*) FROM document_pages').fetchone()[0] == 2
    bookmark = client.put(f'/api/cards/{card_id}/bookmark', json={'saved':True}).json()['bookmark_id']
    client.delete(f'/api/units/{uid}/feed')
    saved = client.post('/api/ask', json={'source':'saved','card_id':bookmark,
        'question':'What does chlorophyll absorb?', 'difficulty':'exam'})
    assert saved.status_code == 200
    assert saved.json()['sources'][0]['page'] == 2


def test_no_match_or_fake_citation_does_not_get_presented_as_grounded(client, monkeypatch):
    uid, card_id = setup_card(client, monkeypatch)
    def fail(_):
        raise AssertionError('Gemini should not be called without a matching PDF page')
    monkeypatch.setattr(main.ai.gemini, 'generate_content', fail)
    res = client.post('/api/ask', json={'source':'feed','card_id':card_id,
        'question':'Where are the platypuses?', 'difficulty':'normal'})
    assert res.json()['found'] is False
    assert res.json()['sources'] == []
    monkeypatch.setattr(main.ai.gemini, 'generate_content', lambda _: '{"found":true,"answer":"Invented","source_ids":["S99"]}')
    res = client.post('/api/ask', json={'source':'feed','card_id':card_id,
        'question':'What does chlorophyll absorb?', 'difficulty':'normal'})
    assert res.json()['found'] is False
    assert res.json()['sources'] == []
    assert client.post('/api/ask', json={'source':'feed','card_id':card_id,
        'question':'hi','difficulty':'made-up'}).status_code == 422
    assert client.post('/api/ask', json={'source':'feed','card_id':99999,
        'question':'hi','difficulty':'normal'}).status_code == 404
