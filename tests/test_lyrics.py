import copy
import json
import pytest
from pydantic import ValidationError
from app.schemas import Lyrics
from conftest import upload

def document():
    return {'duration':1,'language':'en','revision':1,'segments':[{'id':1,'start':0,'end':1,'text':'Hello','words':[{'start':0,'end':1,'text':'Hello','probability':.9}]}]}

@pytest.mark.parametrize('mutate',[lambda d:d.update(duration=float('nan')),lambda d:d['segments'][0].update(end=2),lambda d:d['segments'][0]['words'][0].update(start=-1),lambda d:d['segments'].append(copy.deepcopy(d['segments'][0])),lambda d:d['segments'][0].update(text='different')])
def test_invalid(mutate):
    d=document();mutate(d)
    with pytest.raises(ValidationError): Lyrics.model_validate(d)

def test_edit_persistence(client,wav,worker,config):
    a=upload(client,wav);worker.once();sid=a['song']['id'];url='/api/songs/'+sid+'/lyrics'
    d=document();d['segments'][0]['text']='<script>alert(1)</script>';d['segments'][0]['words']=[]
    r=client.put(url,json=d)
    assert r.status_code==200 and r.json()['revision']==2
    assert client.get(url).json()==r.json()
    assert client.put(url,json=d).status_code==409
    html=client.get('/dev/songs/'+sid).text
    assert '<script>alert(1)</script>' not in html
    assert list((config.data/'songs'/sid).glob('attempt-*/lyrics.raw.json'))
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app(config)) as again:
        assert again.get(url).json()['revision']==2

def test_empty():
    assert Lyrics(duration=1,language='en',revision=1,segments=[]).segments==[]

def test_corrected_word_preserves_phrase_timing(client, wav, worker):
    result = upload(client, wav)
    worker.once()
    url = '/api/songs/' + result['song']['id'] + '/lyrics'
    current = client.get(url).json()
    current['segments'] = [{'id': 1, 'start': 0, 'end': 1,
                            'text': 'Hello wrong world', 'words': [
        {'text': 'Hello ', 'start': 0, 'end': .2, 'probability': .9},
        {'text': 'wrong ', 'start': .3, 'end': .6, 'probability': .8},
        {'text': 'world', 'start': .7, 'end': 1, 'probability': .9}]}]
    saved = client.put(url, json=current)
    assert saved.status_code == 200
    edited = saved.json()
    edited['segments'][0]['text'] = 'Hello right world'
    edited['segments'][0]['words'][1]['text'] = 'right '
    edited['segments'][0]['words'][1]['end'] = .65
    response = client.put(url, json=edited)
    assert response.status_code == 200
    reloaded = client.get(url).json()
    words = reloaded['segments'][0]['words']
    assert [(w['start'], w['end']) for w in words] == [(0, .2), (.3, .65), (.7, 1)]
    assert words[1]['text'] == 'right '
    assert words[1]['probability'] is None

def test_structural_edits_preserve_confidence_and_revision(client, wav, worker):
    result = upload(client, wav)
    worker.once()
    url = '/api/songs/' + result['song']['id'] + '/lyrics'
    original = client.get(url).json()
    original['segments'] = [{'id': 7, 'start': 0, 'end': 1,
        'text': 'one two three', 'words': [
            {'text': 'one ', 'start': 0, 'end': .2, 'probability': None},
            {'text': 'two ', 'start': .3, 'end': .5, 'probability': None},
            {'text': 'three', 'start': .7, 'end': 1, 'probability': None}]}]
    seeded = client.put(url, json=original).json()
    # Seed actual recognizer confidence to distinguish preservation from null.
    seeded['segments'][0]['words'][1]['probability'] = .87
    seeded['segments'][0]['words'][2]['probability'] = .91
    with worker.db.connect(True) as connection:
        connection.execute('UPDATE songs SET lyrics=? WHERE id=?', (json.dumps(seeded), result['song']['id']))
    edited = copy.deepcopy(seeded)
    edited['segments'] = [
        {'id': 7, 'start': .3, 'end': .5, 'text': 'two', 'words': [
            {**seeded['segments'][0]['words'][1], 'text': 'two'}]},
        {'id': 8, 'start': .7, 'end': 1, 'text': 'three', 'words': [seeded['segments'][0]['words'][2]]}]
    response = client.put(url, json=edited)
    assert response.status_code == 200
    saved = response.json()
    assert [s['words'][0]['probability'] for s in saved['segments']] == [.87, .91]
    assert client.get(url).json() == saved
    assert client.put(url, json=edited).status_code == 409
    saved['segments'][1]['words'][0]['text'] = 'changed'
    saved['segments'][1]['text'] = 'changed'
    assert client.put(url, json=saved).json()['segments'][1]['words'][0]['probability'] is None
