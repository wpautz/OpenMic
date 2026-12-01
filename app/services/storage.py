import json
import shutil
import subprocess
from pathlib import Path
from uuid import UUID

class Problem(Exception):
    def __init__(self, status, code, message, details=None):
        self.status, self.code, self.message, self.details = status, code, message, details or {}

def identifier(value):
    try:
        return str(UUID(str(value)))
    except ValueError:
        raise Problem(422, 'INVALID_ID', 'Expected a UUID')

class Storage:
    def __init__(self, config):
        self.config = config
        self.root = config.data / 'songs'
        self.root.mkdir(parents=True, exist_ok=True)

    def song(self, sid):
        p = self.root / identifier(sid)
        if p.is_symlink() or p.resolve().parent != self.root.resolve():
            raise Problem(409, 'UNSAFE_STORAGE', 'Managed storage is unavailable')
        return p

    def artifact(self, song, name):
        p = self.song(song['id']) / song['generation'] / name
        if p.is_symlink() or not p.resolve().is_relative_to(self.song(song['id']).resolve()) or not p.is_file():
            raise Problem(409, 'ARTIFACT_UNAVAILABLE', 'Artifact unavailable; retry processing')
        return p

    def validate(self, source):
        try:
            r = subprocess.run(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(source)], capture_output=True, timeout=15, check=True)
            info = json.loads(r.stdout)
            streams = info['streams']
            audio = streams[0]
            duration = float(info['format']['duration'])
            if info['format']['format_name'] != 'wav' or len(streams) != 1 or audio['codec_type'] != 'audio':
                raise ValueError()
            if audio['channels'] not in (1, 2) or not 8000 <= int(audio['sample_rate']) <= 192000:
                raise ValueError()
            if not 0 < duration <= self.config.max_seconds:
                raise Problem(422, 'DURATION_LIMIT', 'Audio duration exceeds the configured limit or is empty')
            # Decode all frames, not merely a possibly forged WAV header.
            subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', str(source), '-f', 'null', '-'], capture_output=True, timeout=30, check=True)
            return duration
        except Problem:
            raise
        except (ValueError, KeyError, IndexError, subprocess.SubprocessError):
            raise Problem(415, 'INVALID_WAV', 'Provide a decodable mono/stereo WAV at 8–192 kHz')

    def remove(self, sid):
        p = self.song(sid)
        if p.exists():
            shutil.rmtree(p)
