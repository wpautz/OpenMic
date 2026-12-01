from pydantic import BaseModel, Field, ConfigDict, model_validator
import math

class Word(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str = Field(max_length=2000)
    probability: float | None = Field(default=None, ge=0, le=1)

class Segment(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    id: int
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str = Field(max_length=10000)
    words: list[Word] = Field(default_factory=list, max_length=5000)

class Lyrics(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    duration: float = Field(gt=0)
    language: str = Field(max_length=32)
    revision: int = Field(ge=1)
    segments: list[Segment] = Field(max_length=10000)

    @model_validator(mode='after')
    def coherent(self):
        ids, last, last_end = set(), 0, 0
        total = 0
        for s in self.segments:
            if s.id in ids or s.start < last or s.end < s.start or s.end < last_end or s.end > self.duration + .05:
                raise ValueError('Invalid segment IDs, ordering or duration bounds')
            ids.add(s.id)
            last, last_end = s.start, s.end
            previous, previous_end = s.start, s.start
            for w in s.words:
                if w.start < previous or w.end < w.start or w.end < previous_end or w.end > s.end + .000001:
                    raise ValueError('Invalid word ordering or containment')
                previous, previous_end = w.start, w.end
            if s.words and ' '.join(s.text.split()) != ' '.join(''.join(w.text for w in s.words).split()):
                raise ValueError('Segment text must agree with words')
            total += len(s.text) + sum(len(w.text) for w in s.words)
        if total > 1_000_000:
            raise ValueError('Lyrics too large')
        return self

class Artifacts(BaseModel):
    instrumental: str
    vocals: str
    lyrics: str
    metadata: str

class SongResponse(BaseModel):
    id: str
    title: str
    original_filename: str
    status: str
    duration_seconds: float | None
    current_job_id: str
    created_at: str
    updated_at: str
    lyrics_revision: int
    artifacts: Artifacts | None

class SafeError(BaseModel):
    code: str
    message: str

class JobResponse(BaseModel):
    id: str
    song_id: str
    title: str
    original_filename: str
    status: str
    stage: str
    attempt: int
    created_at: str
    started_at: str | None
    finished_at: str | None
    heartbeat_at: str | None
    stage_timings: dict[str, float]
    error: SafeError | None

class EnqueuedResponse(BaseModel):
    song: SongResponse
    job: JobResponse

class LibraryResponse(BaseModel):
    items: list[SongResponse]
    total: int

class RuntimeResponse(BaseModel):
    ready: bool
    mode: str
    gpu: str | None
    checks: dict[str, bool] = Field(default_factory=dict)

class HealthResponse(BaseModel):
    status: str
    worker_online: bool
    runtime: RuntimeResponse
