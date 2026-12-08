import os
import math
import platform
from pathlib import Path
from dataclasses import dataclass, field

ROOT = Path(__file__).resolve().parent.parent

def path(name, default):
    p = Path(os.getenv(name, default))
    return (ROOT / p).resolve() if not p.is_absolute() else p.resolve()

@dataclass
class Config:
    data: Path = field(default_factory=lambda: path('OPENMIC_DATA_DIR', 'data'))
    models: Path = field(default_factory=lambda: path('OPENMIC_MODEL_DIR', 'models'))
    db: Path | None = None
    dev: bool = field(default_factory=lambda: os.getenv('OPENMIC_DEV_ENABLED', 'true').lower() == 'true')
    host: str = field(default_factory=lambda: os.getenv('OPENMIC_HOST', '127.0.0.1'))
    port: int = field(default_factory=lambda: int(os.getenv('OPENMIC_PORT', '8000')))
    origins: list = field(default_factory=lambda: [x.strip() for x in os.getenv('OPENMIC_CORS_ORIGINS', '').split(',') if x.strip()])
    google_client_id: str = field(default_factory=lambda: os.getenv('OPENMIC_GOOGLE_CLIENT_ID', '').strip())
    auth_required: bool = field(default_factory=lambda: os.getenv('OPENMIC_AUTH_REQUIRED', 'false').lower() == 'true')
    secure_cookies: bool = field(default_factory=lambda: os.getenv('OPENMIC_SECURE_COOKIES', 'false').lower() == 'true')
    session_seconds: int = field(default_factory=lambda: int(os.getenv('OPENMIC_SESSION_SECONDS', '604800')))
    max_bytes: int = field(default_factory=lambda: int(os.getenv('OPENMIC_MAX_UPLOAD_BYTES', str(100*1024**2))))
    max_seconds: float = field(default_factory=lambda: float(os.getenv('OPENMIC_MAX_AUDIO_SECONDS', '900')))
    timeout: float = field(default_factory=lambda: float(os.getenv('OPENMIC_JOB_TIMEOUT_SECONDS', '7200' if platform.system() == 'Darwin' else '600')))
    poll: float = field(default_factory=lambda: float(os.getenv('OPENMIC_WORKER_POLL_SECONDS', '1')))
    lease: float = field(default_factory=lambda: float(os.getenv('OPENMIC_WORKER_LEASE_SECONDS', '30')))
    device: str = field(default_factory=lambda: os.getenv('OPENMIC_DEVICE', 'cpu' if platform.system() == 'Darwin' else 'cuda'))
    separation_device: str = field(default_factory=lambda: os.getenv('OPENMIC_SEPARATION_DEVICE', ''))
    transcription_device: str = field(default_factory=lambda: os.getenv('OPENMIC_TRANSCRIPTION_DEVICE', ''))
    transcription_compute_type: str = field(default_factory=lambda: os.getenv('OPENMIC_TRANSCRIPTION_COMPUTE_TYPE', ''))
    pipeline: str = field(default_factory=lambda: os.getenv('OPENMIC_PIPELINE', 'real'))

    deployment_mode: str = field(default_factory=lambda: os.getenv('OPENMIC_DEPLOYMENT_MODE','standalone'))
    city_hall_url: str = field(default_factory=lambda: os.getenv('OPENMIC_CITY_HALL_URL','unix://'+str(Path.home()/'.local/share/project-angel-city-hall/city-hall.sock')))
    city_service_id: str = field(default_factory=lambda: os.getenv('OPENMIC_CITY_SERVICE_ID','music-song-processing'))
    city_token_env: str = 'OPENMIC_CITY_HALL_TOKEN'
    service_token_env: str = 'OPENMIC_SERVICE_TOKEN'
    gpu_provider: str = field(default_factory=lambda: os.getenv('OPENMIC_GPU_PROVIDER', 'standalone'))
    gpu_wait_timeout: float = field(default_factory=lambda: float(os.getenv('OPENMIC_GPU_WAIT_TIMEOUT_SECONDS', '900')))

    def __post_init__(self):
        if self.deployment_mode not in ('standalone','project_angel'):
            raise ValueError('Invalid deployment mode')
        if self.deployment_mode=='project_angel' and not all(os.environ.get(k) for k in (self.city_token_env,self.service_token_env)):
            raise ValueError('Project Angel delegation credentials are required')
        self.data = self.data.resolve()
        self.models = self.models.resolve()
        self.db = self.db or path('OPENMIC_DB_PATH', str(self.data / 'openmic.sqlite3'))
        if not all(math.isfinite(x) and x > 0 for x in (self.max_bytes, self.max_seconds, self.timeout, self.poll, self.lease, self.gpu_wait_timeout)) or not 1 <= self.port <= 65535:
            raise ValueError('Configuration limits must be positive')
        if not 300 <= self.session_seconds <= 2592000:
            raise ValueError('Session lifetime must be between 300 seconds and 30 days')
        if self.auth_required and not self.google_client_id:
             raise ValueError('OPENMIC_GOOGLE_CLIENT_ID is required when authentication is enabled')
        if not self.gpu_provider.strip():
            raise ValueError('GPU provider must be standalone or an installed provider name')
        self.separation_device = self.separation_device or self.device
        self.transcription_device = self.transcription_device or ('cpu' if self.device == 'mps' else self.device)
        self.transcription_compute_type = self.transcription_compute_type or ('float16' if self.transcription_device == 'cuda' else 'int8')
        if self.separation_device not in ('cpu', 'cuda', 'mps') or self.transcription_device not in ('cpu', 'cuda'):
            raise ValueError('Unsupported separation/transcription device')
        if self.transcription_compute_type not in ('int8', 'float32', 'float16', 'int8_float32', 'int8_float16'):
            raise ValueError('Unsupported transcription compute type')
        if self.device not in ('cpu', 'cuda', 'mps') or self.pipeline not in ('real', 'fake') or '*' in self.origins:
            raise ValueError('Only cpu/cuda/mps and real/fake pipelines; explicit CORS origins required')
