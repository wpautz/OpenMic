import json
import secrets
from datetime import datetime, timezone
from uuid import UUID
from fastapi import FastAPI, Request, UploadFile, File, Form, Query, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.exceptions import HTTPException
from app.config import Config, ROOT
from app.auth import AuthenticatedUser, require_user
from app.db import DB
from app.schemas import Lyrics, SongResponse, JobResponse, EnqueuedResponse, LibraryResponse, HealthResponse
from app.services.songs import Songs
from app.services.storage import Problem


def create_app(config=None):
    config = config or Config()
    db = DB(config)
    songs = Songs(config,db)
    songs.reconcile()
    app = FastAPI(title='OpenMic API',version='1.0.0',description='Google-authenticated API with owner-scoped song access. Times are seconds.')
    app.state.songs, app.state.config = songs,config
    templates = Jinja2Templates(directory=ROOT/'app/templates')
    app.mount('/static',StaticFiles(directory=ROOT/'app/static'),name='static')
    app.add_middleware(CORSMiddleware,allow_origins=config.origins,allow_methods=['GET','POST','PUT','DELETE'],allow_headers=['Content-Type','Authorization'],allow_credentials=False)

    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','[::1]','testserver',config.host])

    @app.exception_handler(HTTPException)
    async def http_error(_,exc):
        return JSONResponse({'error':{'code':'NOT_FOUND' if exc.status_code==404 else 'HTTP_ERROR','message':str(exc.detail)}},status_code=exc.status_code)

    @app.exception_handler(Problem)
    async def problem(_,exc):
        return JSONResponse({'error':{'code':exc.code,'message':exc.message,'details':exc.details}},status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(_,exc):
        return JSONResponse({'error':{'code':'VALIDATION_ERROR','message':'Invalid request fields','details':{'fields':[{'location':list(e['loc']),'message':e['msg']} for e in exc.errors()]}}},status_code=422)

    @app.middleware('http')
    async def guard(request,call_next):
        if request.url.path.startswith('/dev') and not config.dev:
            return JSONResponse({'error':{'code':'NOT_FOUND','message':'Not found'}},404)
        if request.method in ('POST','PUT','DELETE','PATCH'):
            origin = request.headers.get('origin')
            own = str(request.base_url).rstrip('/')
            if (origin and origin not in [own,*config.origins]) or request.headers.get('sec-fetch-site') == 'cross-site' and not origin:
                return JSONResponse({'error':{'code':'ORIGIN_REJECTED','message':'Origin is not allowed'}},403)
            if request.url.path.startswith('/dev') and (not request.cookies.get('csrf') or not secrets.compare_digest(request.headers.get('x-csrf-token',''), request.cookies['csrf'])):
                return JSONResponse({'error':{'code':'CSRF_REJECTED','message':'Reload the console and try again'}},403)
        # Bound multipart parsing before spooling as well as service streaming limits.
        if request.url.path in ('/api/songs','/dev/upload') and request.method == 'POST':
            length = request.headers.get('content-length')
            if length and (not length.isdigit() or int(length)>config.max_bytes+65536):
                return JSONResponse({'error':{'code':'UPLOAD_TOO_LARGE','message':'Upload exceeds size limit'}},413)
            receive, count = request._receive, 0
            async def bounded():
                nonlocal count
                message = await receive()
                count += len(message.get('body',b''))
                if count > config.max_bytes+65536:
                    raise Problem(413,'UPLOAD_TOO_LARGE','Upload exceeds size limit')
                return message
            request._receive = bounded
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        if '/lyrics' in request.url.path:
            response.headers['Cache-Control']='no-store'
        return response

    def health_data():
        with db.connect() as c:
            w = c.execute('SELECT * FROM worker WHERE id=1').fetchone()
        alive = bool(w and (datetime.now(timezone.utc)-datetime.fromisoformat(w['heartbeat_at'].replace('Z','+00:00'))).total_seconds()<config.lease)
        runtime = json.loads(w['readiness']) if w else {'ready':False,'mode':config.pipeline,'gpu':None}
        return {'status':'ready' if alive and runtime['ready'] else 'unavailable','worker_online':alive,'runtime':runtime}

    @app.get('/api/health',response_model=HealthResponse)
    def health():
        d = health_data()
        return JSONResponse(d,200 if d['status']=='ready' else 503)

    @app.post('/api/songs',status_code=202,response_model=EnqueuedResponse)
    async def upload(file: UploadFile=File(...), title: str|None=Form(None),user: AuthenticatedUser=Depends(require_user)):
        result = await songs.upload(file,title,owner=user.subject)
        return JSONResponse(result,202,headers={'Location':f'/api/jobs/{result["job"]["id"]}'})

    @app.get('/api/songs',response_model=LibraryResponse)
    def listing(limit:int=Query(50,ge=1,le=200),offset:int=Query(0,ge=0),user: AuthenticatedUser=Depends(require_user)):
        return songs.listing(limit,offset,owner=user.subject)

    @app.get('/api/songs/{sid}',response_model=SongResponse)
    def detail(sid:UUID,user: AuthenticatedUser=Depends(require_user)):
        return songs.public(songs.get(str(sid),owner=user.subject))

    @app.get('/api/jobs/{jid}',response_model=JobResponse)
    def job(jid:UUID,user: AuthenticatedUser=Depends(require_user)):
        return songs.job(str(jid),owner=user.subject)

    @app.post('/api/songs/{sid}/retry',status_code=202,response_model=EnqueuedResponse)
    def retry(sid:UUID,user: AuthenticatedUser=Depends(require_user)):
        r = songs.retry(str(sid),owner=user.subject)
        return JSONResponse(r,202,headers={'Location':f'/api/jobs/{r["job"]["id"]}'})

    @app.delete('/api/songs/{sid}',status_code=204)
    def delete(sid:UUID,user: AuthenticatedUser=Depends(require_user)):
        songs.delete(str(sid),owner=user.subject)
        return Response(status_code=204)

    @app.get('/api/songs/{sid}/lyrics',response_model=Lyrics)
    def lyrics(sid:UUID,user: AuthenticatedUser=Depends(require_user)):
        return songs.lyrics(str(sid),owner=user.subject)

    @app.put('/api/songs/{sid}/lyrics',response_model=Lyrics)
    def edit(sid:UUID,document:Lyrics,user: AuthenticatedUser=Depends(require_user)):
        return songs.edit(str(sid),document,owner=user.subject)

    @app.get('/api/songs/{sid}/metadata')
    def metadata(sid:UUID,user: AuthenticatedUser=Depends(require_user)):
        return json.loads(songs.storage.artifact(songs.ready(str(sid),owner=user.subject),'metadata.json').read_text())

    @app.get('/api/songs/{sid}/instrumental',response_class=FileResponse)
    def instrumental(sid:UUID,user: AuthenticatedUser=Depends(require_user)):
        return audio(str(sid),'instrumental.wav',user.subject)

    @app.get('/api/songs/{sid}/vocals',response_class=FileResponse)
    def vocals(sid:UUID,user: AuthenticatedUser=Depends(require_user)):
        return audio(str(sid),'vocals.wav',user.subject)

    def audio(sid,name,owner):
        return FileResponse(songs.storage.artifact(songs.ready(sid,owner=owner),name),media_type='audio/wav',filename=name,content_disposition_type='inline')

    def render(request,name,**context):
        token = request.cookies.get('csrf') or secrets.token_urlsafe(32)
        r = templates.TemplateResponse(request=request,name=name,context=dict(csrf=token,health=health_data(),**context))
        r.set_cookie('csrf',token,httponly=True,samesite='strict')
        return r

    def library():
        d = songs.listing(200)
        for s in d['items']:
            s['job'] = songs.job(s['current_job_id'])
        d['active'] = sum(s['status'] in ('queued','processing') for s in d['items'])
        d['ready'] = sum(s['status']=='ready' for s in d['items'])
        return d

    @app.get('/',include_in_schema=False)
    def root():
        return RedirectResponse('/dev' if config.dev else '/docs')

    @app.get('/dev',include_in_schema=False)
    def dashboard(request:Request):
        return render(request,'dashboard.html',library=library())

    @app.get('/dev/library',include_in_schema=False)
    def partial(request:Request):
        return render(request,'partials/library.html',library=library())

    @app.post('/dev/upload',include_in_schema=False)
    async def dev_upload(request:Request,file:UploadFile=File(...),title:str|None=Form(None),rights:str=Form(...)):
        if rights != 'yes':
            raise Problem(422,'RIGHTS_REQUIRED','Acknowledge your rights to process this audio')
        await songs.upload(file,title)
        return render(request,'partials/library.html',library=library())

    @app.post('/dev/songs/{sid}/retry',include_in_schema=False)
    def dev_retry(request:Request,sid:UUID):
        songs.retry(str(sid))
        return render(request,'partials/library.html',library=library())

    @app.delete('/dev/songs/{sid}',include_in_schema=False)
    def dev_delete(request:Request,sid:UUID):
        songs.delete(str(sid))
        return render(request,'partials/library.html',library=library())

    @app.get('/dev/songs/{sid}',include_in_schema=False)
    def dev_song(request:Request,sid:UUID):
        s = songs.get(str(sid))
        return render(request,'song.html',song=songs.public(s),job=songs.job(s['current_job_id']),lyrics=songs.lyrics(str(sid)) if s['status']=='ready' else None,metadata=json.loads(songs.storage.artifact(songs.ready(str(sid),owner='local'),'metadata.json').read_text()) if s['status']=='ready' else None)

    return app

app = create_app()
