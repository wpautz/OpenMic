"""Application-owned municipal outbox and result publication; no inference imports."""
import json
import os
from pathlib import Path
import secrets
import time
from datetime import datetime,timezone,timedelta
from app.db import now
from app.services.storage import Problem
from app.services.lyric_timing import generated_lyrics


def migrate(db):
    with db.connect(True) as c:
        c.execute('CREATE TABLE IF NOT EXISTS angel_delegations(job_id TEXT PRIMARY KEY REFERENCES jobs(id), request_id TEXT UNIQUE, state TEXT NOT NULL, attempt_id TEXT, updated_at TEXT NOT NULL)')


class Delegator:
    def __init__(self,config,db,city=None):
        self.config,self.db=config,db
        if city is None:
            from angel_openmic.municipal import Municipality
            city = Municipality(config.city_hall_url,os.environ[config.city_token_env])
        self.city = city
        migrate(db)

    def once(self):
        with self.db.connect(True) as c:
            c.execute("INSERT OR IGNORE INTO angel_delegations(job_id,state,updated_at) SELECT id,'pending',? FROM jobs WHERE status='queued'",(now(),))
            rows=[dict(x) for x in c.execute("SELECT d.*,j.created_at AS job_created_at FROM angel_delegations d JOIN jobs j ON j.id=d.job_id WHERE d.state NOT IN ('completed','failed','expired','cancelled') ORDER BY d.updated_at,d.job_id")]
        for row in rows:
            if not row['request_id'] and datetime.now(timezone.utc)-datetime.fromisoformat(row['job_created_at'].replace('Z','+00:00'))>=timedelta(hours=24):
                self.end_unsubmitted(row['job_id'],'expired','Municipal service request deadline exceeded. The original upload is preserved.')
                continue
            if not row['request_id']:
                try:
                    value=self.city.call('request',service_id=self.config.city_service_id,idempotency_key=row['job_id'],job_ref=row['job_id'])
                except ValueError as error:
                    if getattr(error,'status',0) in (400,401,403,404,409):
                        self.end_unsubmitted(row['job_id'],'failed','City Hall refused this service request. Ask an administrator to check the application grant.')
                        continue
                    raise
                with self.db.connect(True) as c:
                    c.execute('UPDATE angel_delegations SET request_id=?,state=?,updated_at=? WHERE job_id=?',(value['id'],value['state'],now(),row['job_id']))
                row['request_id']=value['id']
            value=self.city.call('status',request_id=row['request_id'])
            with self.db.connect(True) as c:
                c.execute('UPDATE angel_delegations SET state=?,updated_at=? WHERE job_id=?',(value['state'],now(),row['job_id']))
                c.execute("UPDATE jobs SET stage=?,heartbeat_at=? WHERE id=? AND status='queued'",({'pending':'Awaiting Music Hall Director','queued':'Queued for Director','processing':'Processing at Music Hall'}.get(value['state'],value['state']),now(),row['job_id']))
                if value['state'] in ('expired','failed','cancelled','recovery_required'):
                    c.execute("UPDATE jobs SET status='failed',stage='failed',finished_at=?,error_code='MUNICIPAL_REQUEST_ENDED',error_message=? WHERE id=? AND status!='completed'",(now(),'Municipal processing ended: '+value['state'],row['job_id']))
                    c.execute("UPDATE songs SET status='failed',updated_at=? WHERE current_job_id=? AND status!='ready'",(now(),row['job_id']))
        return bool(rows)

    def end_unsubmitted(self,job,state,message):
        with self.db.connect(True) as c:
            c.execute('UPDATE angel_delegations SET state=?,updated_at=? WHERE job_id=?',(state,now(),job))
            c.execute("UPDATE jobs SET status='failed',stage='failed',finished_at=?,error_code='MUNICIPAL_REQUEST_ENDED',error_message=? WHERE id=? AND status='queued'",(now(),message,job))
            c.execute("UPDATE songs SET status='failed',updated_at=? WHERE current_job_id=? AND status='queued'",(now(),job))


class Results:
    def __init__(self,config,db,songs,city=None):
        self.config,self.db,self.songs=config,db,songs
        self.city=city or Delegator(config,db).city
        migrate(db)

    def verify(self,body):
        job=str(body.get('job_id',''));request=str(body.get('request_id',''));attempt=str(body.get('attempt_id',''))
        with self.db.connect() as c:
            row=c.execute('SELECT j.*,s.owner FROM jobs j JOIN songs s ON s.id=j.song_id JOIN angel_delegations d ON d.job_id=j.id WHERE j.id=? AND d.request_id=?',(job,request)).fetchone()
        if not row:raise Problem(404,'NOT_FOUND','Delegated job not found')
        value=self.city.call('status',request_id=request)
        if value['job_ref']!=job or value['attempt_id']!=attempt or value['state'] not in ('processing','completed'):
            raise Problem(403,'SERVICE_AUTHORIZATION_REQUIRED','Municipal attempt does not authorize this job')
        return dict(row),value

    def call(self,operation,body):
        job,authority=self.verify(body)
        attempt=body['attempt_id'];request=body['request_id']
        if job['status']=='completed':return {'completed':True,'job_id':job['id'],'song_id':job['song_id']}
        directory=self.songs.storage.song(job['song_id']);out=directory/('attempt-'+job['id'])
        if operation=='claim':
            with self.db.connect(True) as c:
                result=c.execute("UPDATE angel_delegations SET attempt_id=?,updated_at=? WHERE job_id=? AND attempt_id IS NULL",(attempt,now(),job['id']))
                fresh=result.rowcount==1
                if fresh:
                    out.mkdir(mode=0o700)
                    c.execute("UPDATE jobs SET status='running',stage='separating',started_at=?,heartbeat_at=? WHERE id=? AND status='queued'",(now(),now(),job['id']))
                    c.execute("UPDATE songs SET status='processing',updated_at=? WHERE id=?",(now(),job['song_id']))
            return {'new_attempt':fresh,'job_id':job['id'],'source':str(directory/'source.wav'),'output_directory':str(out)}
        with self.db.connect() as c:
            r=c.execute('SELECT attempt_id FROM angel_delegations WHERE job_id=?',(job['id'],)).fetchone()
        if not r or r[0]!=attempt:raise Problem(409,'ATTEMPT_CONFLICT','Processing attempt changed')
        if operation=='progress':
            if body.get('stage') not in ('separate','transcribe'):raise Problem(422,'INVALID_STAGE','Unknown processing stage')
            with self.db.connect(True) as c:c.execute('UPDATE jobs SET stage=?,heartbeat_at=? WHERE id=?',({'separate':'separating','transcribe':'transcribing'}[body['stage']],now(),job['id']))
            return {'ok':True}
        if operation=='fail':
            with self.db.connect(True) as c:
                c.execute("UPDATE jobs SET status='failed',stage='failed',finished_at=?,error_code='AUDIO_PROCESSING_FAILED',error_message='Audio processing ended; the original upload is preserved.' WHERE id=? AND status!='completed'",(now(),job['id']))
                c.execute("UPDATE songs SET status='failed',updated_at=? WHERE id=? AND status!='ready'",(now(),job['song_id']))
            return {'ok':True}
        if operation!='complete':raise Problem(422,'INVALID_OPERATION','Unknown result operation')
        transcript=Path(body['transcript'])
        if transcript!=out/'transcript.json' or any(p.is_symlink() for p in (transcript,*transcript.parents)) or transcript.stat().st_size>32*2**20:
            raise Problem(422,'INVALID_ARTIFACT','Invalid transcript artifact')
        raw=json.loads(transcript.read_text());song=self.songs.get(job['song_id'],job['owner']);duration=song['duration_seconds']
        for name in ('vocals.wav','instrumental.wav'):
            path=out/name
            if path.is_symlink() or abs(self.songs.storage.validate(path)-duration)>.25:raise Problem(422,'INVALID_ARTIFACT','Stem duration mismatch')
        lyrics,warnings=generated_lyrics(raw,duration)
        (out/'lyrics.raw.json').write_text(json.dumps(raw));(out/'lyrics.json').write_text(lyrics.model_dump_json())
        metadata=dict(demucs_model='htdemucs',whisper_model='large-v3',mode='project_angel',source_duration=duration,warnings=warnings)
        (out/'metadata.json').write_text(json.dumps(metadata))
        for name in ('vocals.wav','instrumental.wav','lyrics.raw.json','lyrics.json','metadata.json'):
            with (out/name).open('rb') as f:os.fsync(f.fileno())
        fd=os.open(out,os.O_DIRECTORY);os.fsync(fd);os.close(fd)
        with self.db.connect(True) as c:
            c.execute("UPDATE songs SET status='ready',generation=?,lyrics=?,lyrics_revision=1,updated_at=? WHERE id=? AND current_job_id=?",(out.name,lyrics.model_dump_json(),now(),job['song_id'],job['id']))
            c.execute("UPDATE jobs SET status='completed',stage='completed',finished_at=? WHERE id=?",(now(),job['id']))
        return {'completed':True,'job_id':job['id'],'song_id':job['song_id']}
