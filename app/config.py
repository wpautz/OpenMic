import os
import math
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
    max_bytes: int = field(default_factory=lambda: int(os.getenv('OPENMIC_MAX_UPLOAD_BYTES', str(100*1024**2))))
    max_seconds: float = field(default_factory=lambda: float(os.getenv('OPENMIC_MAX_AUDIO_SECONDS', '900')))
    timeout: float = field(default_factory=lambda: float(os.getenv('OPENMIC_JOB_TIMEOUT_SECONDS', '600')))
    poll: float = field(default_factory=lambda: float(os.getenv('OPENMIC_WORKER_POLL_SECONDS', '1')))
    lease: float = field(default_factory=lambda: float(os.getenv('OPENMIC_WORKER_LEASE_SECONDS', '30')))
    device: str = field(default_factory=lambda: os.getenv('OPENMIC_DEVICE', 'cuda'))
    pipeline: str = field(default_factory=lambda: os.getenv('OPENMIC_PIPELINE', 'real'))

    gpu_provider: str = field(default_factory=lambda: os.getenv('OPENMIC_GPU_PROVIDER', 'standalone'))
    gpu_wait_timeout: float = field(default_factory=lambda: float(os.getenv('OPENMIC_GPU_WAIT_TIMEOUT_SECONDS', '900')))

    def __post_init__(self):
        self.data = self.data.resolve()
        self.models = self.models.resolve()
        self.db = self.db or path('OPENMIC_DB_PATH', str(self.data / 'openmic.sqlite3'))
        if not all(math.isfinite(x) and x > 0 for x in (self.max_bytes, self.max_seconds, self.timeout, self.poll, self.lease, self.gpu_wait_timeout)) or not 1 <= self.port <= 65535:
            raise ValueError('Configuration limits must be positive')
        if self.auth_required and not self.google_client_id:
             raise ValueError('OPENMIC_GOOGLE_CLIENT_ID is required when authentication is enabled')
        if not self.gpu_provider.strip():
            raise ValueError('GPU provider must be standalone or an installed provider name')
        if self.device != 'cuda' or self.pipeline not in ('real', 'fake') or '*' in self.origins:
            raise ValueError('Only cuda and real/fake pipelines; explicit CORS origins required')
