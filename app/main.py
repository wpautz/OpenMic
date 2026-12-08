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
from app.auth import (AuthenticatedUser, require_user, require_account, require_console_user,
                      browser_user, session_record, check_csrf, verify_google, save_user,
                      start_session, token_hash, SESSION_COOKIE)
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
    app.state.songs, app.state.config, app.state.db = songs,config,db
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
        protected_page = request.url.path == '/account' or request.url.path.startswith('/app') or (config.auth_required and request.url.path.startswith('/dev'))
        if protected_page and not browser_user(request):
            if request.method == 'GET':
                return RedirectResponse('/', status_code=303, headers={'HX-Redirect':'/'})
            return JSONResponse({'error':{'code':'AUTH_REQUIRED','message':'Sign in with Google to continue'}},401)
        if request.method in ('POST','PUT','DELETE','PATCH'):
            origin = request.headers.get('origin')
            own = str(request.base_url).rstrip('/')
            if (origin and origin not in [own,*config.origins]) or request.headers.get('sec-fetch-site') == 'cross-site' and not origin:
                return JSONResponse({'error':{'code':'ORIGIN_REJECTED','message':'Origin is not allowed'}},403)
            session = session_record(request)
            needs_csrf = request.url.path.startswith(('/dev', '/app', '/auth/')) or bool(session)
            if needs_csrf:
                try:
                    check_csrf(request, session['csrf_token'] if session else None)
                except Problem as exc:
                    return JSONResponse({'error':{'code':exc.code,'message':exc.message}},exc.status)
        # Bound multipart parsing before spooling as well as service streaming limits.
        if request.url.path in ('/api/songs','/dev/upload','/app/upload') and request.method == 'POST':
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
        if '/lyrics' in request.url.path or request.url.path.startswith(('/dev', '/app', '/auth/', '/account', '/api/songs', '/api/jobs')) or request.url.path == '/':
            response.headers['Cache-Control']='no-store'
        return response

    def health_data():
        with db.connect() as c:
            w = c.execute('SELECT * FROM worker WHERE id=1').fetchone()
        alive = bool(w and (datetime.now(timezone.utc)-datetime.fromisoformat(w['heartbeat_at'].replace('Z','+00:00'))).total_seconds()<config.lease)
        runtime = json.loads(w['readiness']) if w else {'ready':False,'mode':config.pipeline,'gpu':None}
        return {'status':'ready' if alive and runtime['ready'] else 'unavailable','worker_online':alive,'runtime':runtime}

    if config.deployment_mode=='project_angel':
        from app.services.angel import Results
        results=Results(config,db,songs)
        @app.post('/api/angel/{operation}')
        async def angel_result(operation:str,request:Request):
            import os
            expected='Bearer '+os.environ[config.service_token_env]
            if not secrets.compare_digest(request.headers.get('authorization',''),expected):
                raise Problem(403,'FORBIDDEN','Service authentication required')
            raw=bytearray()
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw)>65536:raise Problem(413,'INPUT_LIMIT','Result message too large')
            try:body=json.loads(raw)
            except ValueError:raise Problem(422,'INVALID_REQUEST','Expected JSON result fields')
            if not isinstance(body,dict):raise Problem(422,'INVALID_REQUEST','Expected JSON result fields')
            return results.call(operation,body)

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
        session = session_record(request)
        token = session['csrf_token'] if session else request.cookies.get('csrf') or secrets.token_urlsafe(32)
        context.setdefault('user', browser_user(request))
        context.setdefault('console_path', '/app' if request.url.path.startswith(('/app', '/account')) else '/dev')
        r = templates.TemplateResponse(request=request,name=name,context=dict(csrf=token,health=health_data(),**context))
        r.set_cookie('csrf',token,httponly=True,samesite='lax',secure=config.secure_cookies)
        return r

    def library(owner='local'):
        d = songs.listing(200,owner=owner)
        for s in d['items']:
            s['job'] = songs.job(s['current_job_id'],owner=owner)
        d['active'] = sum(s['status'] in ('queued','processing') for s in d['items'])
        d['ready'] = sum(s['status']=='ready' for s in d['items'])
        return d

    @app.get('/',include_in_schema=False)
    def root(request:Request):
        if browser_user(request):
            return RedirectResponse('/app',status_code=303)
        nonce = secrets.token_urlsafe(32)
        response = render(request,'landing.html',google_client_id=config.google_client_id,login_nonce=nonce)
        response.set_cookie('login_nonce',nonce,httponly=True,secure=config.secure_cookies,samesite='lax',max_age=600)
        return response

    @app.post('/auth/google',include_in_schema=False)
    async def google_login(request:Request):
        from pydantic import BaseModel, Field
        class Credential(BaseModel):
            credential: str = Field(min_length=1,max_length=16384)
        try:
            payload = Credential.model_validate(await request.json())
        except (ValueError, TypeError):
            raise Problem(422,'INVALID_CREDENTIAL','Please try the Google sign-in button again')
        claims = await verify_google(config,payload.credential)
        nonce = request.cookies.get('login_nonce','')
        if not nonce or not secrets.compare_digest(str(claims.get('nonce','')).encode(),nonce.encode()):
            raise Problem(401,'INVALID_NONCE','Reload the sign-in page and try again')
        user = save_user(db,claims)
        response = JSONResponse({'redirect':'/app'})
        start_session(request,response,user)
        return response

    @app.post('/auth/logout',include_in_schema=False)
    def logout(request:Request):
        token = request.cookies.get(SESSION_COOKIE)
        if token:
            with db.connect(write=True) as c:
                c.execute('DELETE FROM sessions WHERE token_hash=?',(token_hash(token),))
        response = RedirectResponse('/',status_code=303)
        for cookie in (SESSION_COOKIE,'csrf','login_nonce'):
            response.delete_cookie(cookie,secure=config.secure_cookies,httponly=True,samesite='lax')
        return response

    @app.get('/account',include_in_schema=False)
    def account(request:Request,user:AuthenticatedUser=Depends(require_account)):
        with db.connect() as c:
            record = dict(c.execute('SELECT email,name,created_at,last_login_at FROM users WHERE id=?',(user.subject,)).fetchone())
        return render(request,'account.html',account=record)

    @app.get('/api/me')
    def me(user:AuthenticatedUser=Depends(require_account)):
        return JSONResponse({'id':user.subject,'email':user.email,'name':user.name},headers={'Cache-Control':'no-store'})

    @app.get('/app',include_in_schema=False)
    @app.get('/dev',include_in_schema=False)
    def dashboard(request:Request,user:AuthenticatedUser=Depends(require_console_user)):
        return render(request,'dashboard.html',library=library(user.subject))

    @app.get('/app/library',include_in_schema=False)
    @app.get('/dev/library',include_in_schema=False)
    def partial(request:Request,user:AuthenticatedUser=Depends(require_console_user)):
        return render(request,'partials/library.html',library=library(user.subject))

    @app.post('/app/upload',include_in_schema=False)
    @app.post('/dev/upload',include_in_schema=False)
    async def dev_upload(request:Request,file:UploadFile=File(...),title:str|None=Form(None),rights:str=Form(...),user:AuthenticatedUser=Depends(require_console_user)):
        if rights != 'yes':
            raise Problem(422,'RIGHTS_REQUIRED','Acknowledge your rights to process this audio')
        await songs.upload(file,title,owner=user.subject)
        return render(request,'partials/library.html',library=library(user.subject))

    @app.post('/app/songs/{sid}/retry',include_in_schema=False)
    @app.post('/dev/songs/{sid}/retry',include_in_schema=False)
    def dev_retry(request:Request,sid:UUID,user:AuthenticatedUser=Depends(require_console_user)):
        songs.retry(str(sid),owner=user.subject)
        return render(request,'partials/library.html',library=library(user.subject))

    @app.delete('/app/songs/{sid}',include_in_schema=False)
    @app.delete('/dev/songs/{sid}',include_in_schema=False)
    def dev_delete(request:Request,sid:UUID,user:AuthenticatedUser=Depends(require_console_user)):
        songs.delete(str(sid),owner=user.subject)
        return render(request,'partials/library.html',library=library(user.subject))

    @app.get('/app/songs/{sid}',include_in_schema=False)
    @app.get('/dev/songs/{sid}',include_in_schema=False)
    def dev_song(request:Request,sid:UUID,user:AuthenticatedUser=Depends(require_console_user)):
        s = songs.get(str(sid),owner=user.subject)
        return render(request,'song.html',song=songs.public(s),job=songs.job(s['current_job_id'],owner=user.subject),lyrics=songs.lyrics(str(sid),owner=user.subject) if s['status']=='ready' else None,metadata=json.loads(songs.storage.artifact(songs.ready(str(sid),owner=user.subject),'metadata.json').read_text()) if s['status']=='ready' else None)

    return app

app = create_app()
