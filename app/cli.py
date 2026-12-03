"""Public HTTP client for OpenMic; never imports the server or inference runtime."""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import time
from uuid import UUID

import httpx


class CliError(Exception):
    def __init__(self, code, message, details=None):
        self.error = dict(code=code, message=message)
        if details:
            self.error['details'] = details
        super().__init__(message)


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError('Enter a finite number greater than zero.')
    return number


def identifier(value):
    try:
        return str(UUID(value))
    except ValueError:
        raise argparse.ArgumentTypeError('Use the full song or job ID returned by OpenMic.')


def parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='Print machine-readable JSON, including errors.')
    common.add_argument('--url', default=argparse.SUPPRESS, help='API base URL (default: OPENMIC_URL or http://127.0.0.1:8000).')
    common.add_argument('--request-timeout', type=positive, default=argparse.SUPPRESS, help='HTTP timeout in seconds (default: 60).')
    root = argparse.ArgumentParser(prog='openmic', parents=[common], description='Create karaoke tracks and timed lyrics from existing WAV audio.', epilog='Start the service with: bash scripts/run-dev.sh start. Use COMMAND --help for details.')
    commands = root.add_subparsers(dest='group', required=True)
    commands.add_parser('health', parents=[common], help='Check API and worker readiness.')
    for group, help_text in [('songs', 'Create and manage karaoke songs.'), ('jobs', 'Inspect or wait for generation.'), ('lyrics', 'Read and update timed lyrics.')]:
        p = commands.add_parser(group, parents=[common], help=help_text)
        subs = p.add_subparsers(dest='action', required=True)
        actions = {'songs': [('create', 'Upload WAV audio and queue karaoke generation.'), ('list', 'List the song library.'), ('show', 'Show a song and its artifact links.'), ('retry', 'Retry a failed song.'), ('delete', 'Permanently remove a finished or failed song.')], 'jobs': [('show', 'Show job status and errors.'), ('wait', 'Wait for a job to finish.')], 'lyrics': [('get', 'Read the current timed lyrics JSON.'), ('set', 'Save an edited lyrics JSON document.')]}[group]
        for action, description in actions:
            q = subs.add_parser(action, parents=[common], help=description, description=description)
            if action == 'create':
                q.add_argument('file', type=Path, help='Existing WAV audio file.')
                q.add_argument('--title', help='Song title (default: filename).')
                q.add_argument('--wait', action='store_true', help='Wait for generation; prints the completed job.')
            elif action == 'list':
                q.add_argument('--limit', type=int, choices=range(1, 201), metavar='1..200', default=50)
                q.add_argument('--offset', type=int, default=0, help='Skip this many songs (default: 0).')
            else:
                q.add_argument('id', type=identifier, help='Full job ID.' if group == 'jobs' else 'Full song ID.')
            if action == 'wait' or action == 'create':
                q.add_argument('--wait-timeout', type=positive, default=900, help='Maximum wait in seconds (default: 900); timeout does not cancel generation.')
                q.add_argument('--interval', type=positive, default=2, help='Seconds between status checks (default: 2).')
            if group == 'lyrics' and action == 'set':
                q.add_argument('file', type=Path, help='Edited JSON from lyrics get; keep its revision for conflict detection.')
            if action == 'delete':
                q.add_argument('--yes', action='store_true', required=True, help='Confirm permanent deletion of this song and its files.')
    q = commands.add_parser('download', parents=[common], help='Save a generated artifact to a new local file.')
    q.add_argument('id', type=identifier, help='Full song ID.')
    q.add_argument('artifact', choices=['instrumental', 'vocals', 'lyrics', 'metadata'])
    q.add_argument('output', type=Path, help='Destination file; existing files are never overwritten.')
    return root


def request(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    if response.is_error:
        try:
            error = response.json()['error']
        except (ValueError, KeyError, TypeError):
            error = {'code': 'HTTP_ERROR', 'message': f'Service returned HTTP {response.status_code}. Check the API URL and service logs.'}
        raise CliError(error['code'], error['message'], error.get('details'))
    return response


def wait(client, job_id, args):
    deadline = time.monotonic() + args.wait_timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise CliError('WAIT_TIMEOUT', f'Job {job_id} is still pending. Check it with openmic jobs show {job_id}; generation was not cancelled.')
        job = request(client, 'GET', f'/api/jobs/{job_id}', timeout=min(getattr(args, 'request_timeout', 60), remaining)).json()
        if job['status'] == 'failed':
            error = job.get('error') or {}
            raise CliError(error.get('code', 'JOB_FAILED'), error.get('message', 'Generation failed. Inspect the job and retry the song.'), {'job': job})
        if job['status'] == 'completed':
            return job
        time.sleep(min(args.interval, max(0, deadline - time.monotonic())))


def execute(args, client):
    group, action = args.group, getattr(args, 'action', None)
    if group == 'health':
        response = client.get('/api/health')
        if response.status_code == 503:
            raise CliError('NOT_READY', 'OpenMic is not ready. Check worker and runtime readiness.', response.json())
        response.raise_for_status()
        return response.json()
    if group == 'download':
        # Exclusive creation protects local edits; remove partial output on failure.
        with args.output.open('xb') as target:
            try:
                with client.stream('GET', f'/api/songs/{args.id}/{args.artifact}') as response:
                    if response.is_error:
                        response.read()
                        try:
                            error = response.json()['error']
                        except (ValueError, KeyError, TypeError):
                            error = {'code': 'HTTP_ERROR', 'message': f'Download failed: HTTP {response.status_code}.'}
                        raise CliError(error['code'], error['message'])
                    for chunk in response.iter_bytes():
                        target.write(chunk)
            except BaseException:
                args.output.unlink(missing_ok=True)
                raise
        return {'saved': str(args.output), 'artifact': args.artifact, 'song_id': args.id}
    if group == 'jobs':
        return wait(client, args.id, args) if action == 'wait' else request(client, 'GET', f'/api/jobs/{args.id}').json()
    if group == 'lyrics':
        path = f'/api/songs/{args.id}/lyrics'
        if action == 'get':
            return request(client, 'GET', path).json()
        document = json.loads(args.file.read_text())
        return request(client, 'PUT', path, json=document).json()
    if action == 'create':
        with args.file.open('rb') as source:
            result = request(client, 'POST', '/api/songs', files={'file': (args.file.name, source, 'audio/wav')}, data={'title': args.title} if args.title else {}).json()
        return wait(client, result['job']['id'], args) if args.wait else result
    if action == 'list':
        if args.offset < 0:
            raise CliError('INVALID_OFFSET', 'Offset must be zero or greater.')
        return request(client, 'GET', '/api/songs', params={'limit': args.limit, 'offset': args.offset}).json()
    path = f'/api/songs/{args.id}'
    if action == 'delete':
        request(client, 'DELETE', path)
        return {'deleted': args.id}
    return request(client, 'POST' if action == 'retry' else 'GET', path + ('/retry' if action == 'retry' else '')).json()


def readable(data):
    if 'items' in data:
        return '\n'.join([f"Songs: {data['total']} total", *[f"{s['id']}  {s['status']}  {s['title']}" for s in data['items']]])
    if 'song' in data and 'job' in data:
        return f"Queued: {data['song']['title']}\nSong ID: {data['song']['id']}\nJob ID: {data['job']['id']}\nTrack progress: openmic jobs wait {data['job']['id']}"
    if 'segments' in data:
        return json.dumps(data, indent=2, ensure_ascii=False)
    return '\n'.join(f"{key.replace('_', ' ').capitalize()}: {json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value}" for key, value in data.items())


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # Keep argparse usage errors structured for agents too.
    p = parser()
    try:
        args = p.parse_args(argv)
    except SystemExit as exc:
        if exc.code and '--json' in argv:
            print(json.dumps({'error': {'code': 'USAGE_ERROR', 'message': 'Invalid command or arguments. Use openmic --help or COMMAND --help.'}}))
        return exc.code
    try:
        with httpx.Client(base_url=getattr(args, 'url', os.getenv('OPENMIC_URL', 'http://127.0.0.1:8000')).rstrip('/'), timeout=getattr(args, 'request_timeout', 60), trust_env=False) as client:
            result = execute(args, client)
        print(json.dumps(result, ensure_ascii=False) if getattr(args, 'json', False) else readable(result))
        return 0
    except KeyboardInterrupt:
        error, code = CliError('INTERRUPTED', 'Stopped waiting. Any queued generation continues on the service.'), 130
    except CliError as exc:
        error, code = exc, 1
    except httpx.HTTPError:
        error, code = CliError('CONNECTION_ERROR', 'Could not reach OpenMic or the request timed out. Check --url and start the service with: bash scripts/run-dev.sh start.'), 1
    except (OSError, ValueError) as exc:
        error, code = CliError('INPUT_ERROR', str(exc)), 1
    print(json.dumps({'error': error.error}) if getattr(args, 'json', False) else f"Error [{error.error['code']}]: {error}", file=sys.stdout if getattr(args, 'json', False) else sys.stderr)
    return code


if __name__ == '__main__':
    sys.exit(main())
