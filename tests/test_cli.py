import json
from uuid import uuid4

import httpx
import pytest

from app import cli

SID = str(uuid4())
JID = str(uuid4())


def run(args, handler):
    parsed = cli.parser().parse_args(args)
    with httpx.Client(base_url='http://test', transport=httpx.MockTransport(handler)) as client:
        return cli.execute(parsed, client)


def test_help_and_flags(capsys):
    for args in (['--help'], ['songs', '--help'], ['songs', 'create', '--help'], ['lyrics', 'set', '--help']):
        assert cli.main(args) == 0
    assert '--wait' in capsys.readouterr().out
    assert cli.parser().parse_args(['--json', 'songs', 'list']).json
    assert cli.parser().parse_args(['songs', 'list', '--json']).json
    assert cli.main(['songs', 'show', 'bad-id', '--json']) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'USAGE_ERROR'


def test_create_and_wait(tmp_path):
    audio = tmp_path / 'song.wav'
    audio.write_bytes(b'wav audio')
    statuses = iter(['queued', 'processing', 'completed'])

    def handler(request):
        if request.method == 'POST':
            assert request.url.path == '/api/songs'
            assert b'wav audio' in request.content and b'My Song' in request.content
            return httpx.Response(202, json={'song': {'id': SID}, 'job': {'id': JID}})
        assert request.url.path == f'/api/jobs/{JID}'
        return httpx.Response(200, json={'id': JID, 'status': next(statuses)})

    result = run(['songs', 'create', str(audio), '--title', 'My Song', '--wait', '--interval', '.001'], handler)
    assert result['status'] == 'completed'


def test_wait_failure_and_deadline():
    def failed(request):
        return httpx.Response(200, json={'id': JID, 'status': 'failed', 'error': {'code': 'PIPELINE_FAILED', 'message': 'Generation failed'}})
    with pytest.raises(cli.CliError, match='Generation failed'):
        run(['jobs', 'wait', JID], failed)
    with pytest.raises(cli.CliError, match='not cancelled'):
        run(['jobs', 'wait', JID, '--wait-timeout', '.001', '--interval', '.001'], lambda r: httpx.Response(200, json={'status': 'processing'}))


def test_lyrics_revision_and_conflict(tmp_path):
    document = {'revision': 7, 'segments': []}
    path = tmp_path / 'lyrics.json'
    path.write_text(json.dumps(document))
    def handler(request):
        assert json.loads(request.content) == document
        assert request.method == 'PUT'
        return httpx.Response(409, json={'error': {'code': 'REVISION_CONFLICT', 'message': 'Reload current lyrics', 'details': {'current_revision': 8}}})
    with pytest.raises(cli.CliError) as error:
        run(['lyrics', 'set', SID, str(path)], handler)
    assert error.value.error['details']['current_revision'] == 8


def test_download_no_overwrite_and_no_partial(tmp_path):
    path = tmp_path / 'track.wav'
    handler = lambda r: httpx.Response(200, content=b'generated audio')
    args = ['download', SID, 'instrumental', str(path)]
    run(args, handler)
    assert path.read_bytes() == b'generated audio'
    with pytest.raises(FileExistsError):
        run(args, handler)
    path.unlink()
    with pytest.raises(cli.CliError):
        run(args, lambda r: httpx.Response(409, json={'error': {'code': 'NOT_READY', 'message': 'Song is not ready'}}))
    assert not path.exists()


def test_health_and_pagination():
    with pytest.raises(cli.CliError) as error:
        run(['health'], lambda r: httpx.Response(503, json={'worker_online': False}))
    assert error.value.error['details'] == {'worker_online': False}
    def handler(request):
        assert dict(request.url.params) == {'limit': '10', 'offset': '20'}
        return httpx.Response(200, json={'items': [], 'total': 0})
    assert run(['songs', 'list', '--limit', '10', '--offset', '20'], handler)['total'] == 0


def test_json_connection_error(monkeypatch, capsys):
    def unavailable(*args, **kwargs):
        raise httpx.ConnectError('connection refused')
    monkeypatch.setattr(httpx.Client, 'request', unavailable)
    assert cli.main(['songs', 'list', '--json']) == 1
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'CONNECTION_ERROR'


def test_delete_requires_confirmation():
    with pytest.raises(SystemExit):
        cli.parser().parse_args(['songs', 'delete', SID])
