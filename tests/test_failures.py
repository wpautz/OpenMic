from conftest import upload
from app.services.failures import explain_failure


def test_known_errors_have_safe_actions():
    for diagnostic, code, action in [
        ('CUDA out of memory /private/song.wav', 'GPU_OUT_OF_MEMORY', 'retry'),
        ('OSError: No space left on device', 'STORAGE_FULL', 'Free space'),
        ('ModuleNotFoundError: private_module', 'INFERENCE_DEPENDENCY_MISSING', 'Repair'),
        ('ValueError: Invalid word ordering or containment', 'LYRIC_TIMING_INVALID', 'Retry'),
    ]:
        actual, message = explain_failure(diagnostic)
        assert actual == code
        assert action in message
        assert '/private' not in message and 'private_module' not in message


def test_existing_failure_and_ui(client, wav, config):
    result = upload(client, wav)
    sid, jid = result['song']['id'], result['job']['id']
    out = config.data/'songs'/sid/f'attempt-{jid}'
    out.mkdir()
    (out/'private.log').write_text('/secret/source.wav\nValidationError: Invalid word ordering or containment')
    db = client.app.state.songs.db
    with db.connect(True) as c:
        c.execute("UPDATE songs SET status='failed' WHERE id=?", (sid,))
        c.execute("UPDATE jobs SET status='failed',stage='failed',error_code='PIPELINE_FAILED',error_message='Processing failed; run setup --check and inspect the private attempt log' WHERE id=?", (jid,))
    error = client.get('/api/jobs/'+jid).json()['error']
    assert error['code'] == 'LYRIC_TIMING_INVALID'
    for url in ['/dev', '/dev/songs/'+sid]:
        page = client.get(url).text
        assert 'word timestamps' in page
        assert 'failed · failed' not in page.lower()
        assert 'setup --check' not in page
        assert '/secret' not in page
    assert 'Retry song' in client.get('/dev/songs/'+sid).text


def test_worker_persists_explanation(client, wav, worker):
    result = upload(client, wav)
    def fail(source, out, duration, stage, heartbeat):
        stage('transcribing')
        (out/'private.log').write_text('CUDA out of memory: /secret/audio.wav')
        raise RuntimeError('Inference child failed; inspect private attempt log')
    worker.pipeline.run = fail
    worker.once()
    error = client.get('/api/jobs/'+result['job']['id']).json()['error']
    assert error['code'] == 'GPU_OUT_OF_MEMORY'
    assert 'retry' in error['message']
    assert '/secret' not in error['message']
