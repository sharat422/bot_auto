"""Single-operator, loopback-only console. No remote deployment or public writes."""
import secrets
from pathlib import Path
from contextlib import closing
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware
from ..shared.store import Store


def make_app(path):
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost'])
    token=secrets.token_urlsafe(32)

    @app.middleware('http')
    async def protect(request: Request, call_next):
        if request.method!='GET' and request.headers.get('x-review')!=token:
            return Response(status_code=403)
        response=await call_next(request)
        response.headers['Cache-Control']='no-store'
        response.headers['Content-Security-Policy']="default-src 'self'; frame-ancestors 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'"
        return response

    @app.get('/',response_class=HTMLResponse)
    def home():
        return Path(__file__).with_name('index.html').read_text(encoding='utf8').replace('REVIEW_TOKEN',token)

    @app.get('/state')
    def state():
        db=Store(path)
        with closing(db.db):
            return {'report':db.latest(),'lessons':db.lessons()}

    @app.post('/review/{key}/{decision}')
    def review(key:int,decision:str):
        db=Store(path)
        with closing(db.db):
            try:
                db.decide(key,decision)
            except ValueError as exc:
                raise HTTPException(409,str(exc))
        return {'ok':True}

    return app
