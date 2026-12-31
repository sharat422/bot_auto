from contextlib import nullcontext
import argparse
import json
import sys
from pathlib import Path
import httpx
from pydantic import ValidationError
from bots.shared.store import Store
from bots.shared.models import Snapshot
from bots.engine import run
from bots.video_creation.render import render


def main():
    parser=argparse.ArgumentParser(description='Bolcash operations • private review')
    parser.add_argument('--db',type=Path,default=None)
    sub=parser.add_subparsers(dest='command',required=True)
    job=sub.add_parser('run')
    job.add_argument('snapshot',type=Path,nargs='?',default=Path('examples/sample.json'))
    for option in ('ai','health','gsc'):
        job.add_argument('--'+option,action='store_true')
    job.add_argument('--discover',metavar='CITY')
    job.add_argument('--only',help='Display one section of a full run')
    from .live import add_live, execute
    add_live(sub)
    from .lead_generation import qualified, gmail, zoho
    zoho.add_options(sub.add_parser("zoho", help="Sync Zoho Mail and prepare unsent distributor drafts"))
    gmail.add_options(sub.add_parser("gmail", help="Legacy Gmail history only"))
    qualified.add_options(sub.add_parser("qualify", help="Review distributor prospects locally"))
    correction=sub.add_parser('propose')
    correction.add_argument('agent',choices=['marketing','sales','seo','support','monitoring'])
    correction.add_argument('topic')
    correction.add_argument('body')
    correction.add_argument('evidence')
    decision=sub.add_parser('decide')
    decision.add_argument('id',type=int)
    decision.add_argument('state',choices=['approved','rejected','revoked'])
    movie=sub.add_parser('render')
    movie.add_argument('clip',type=Path)
    movie.add_argument('output',type=Path)
    sub.add_parser('lessons')
    sub.add_parser('show')
    sub.add_parser('serve')
    args=parser.parse_args()
    # Keep Brave research out of the dashboard database.
    if args.command == "zoho":
        sys.exit(zoho.main(args))
    if args.command == "gmail":
        sys.exit(gmail.main(args))
    if args.command == "qualify":
        sys.exit(qualified.main(args))
    if args.db is None:
        args.db = Path('data/live.db' if args.command == 'live' else 'data/demo.db')
    args.db.parent.mkdir(parents=True,exist_ok=True)
    db=Store(args.db)
    try:
        if args.command == 'live':
            result, failed = execute(args, db)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            if failed:
                sys.exit(1)
            return
        if args.command=='run':
            snap=Snapshot.model_validate_json(args.snapshot.read_text(encoding='utf-8-sig'))
            online=any((args.ai,args.discover,args.health,args.gsc))
            with (httpx.Client(timeout=40,follow_redirects=False) if online else nullcontext()) as client:
                result=run(snap,db,client,args.ai,args.discover,args.health,args.gsc)
            if args.only:
                result=result['bots'][args.only]
        elif args.command=='propose':
            result={'pending':db.propose(args.agent,args.topic,args.body,args.evidence)}
        elif args.command=='decide':
            db.decide(args.id,args.state)
            result={'decision':args.state}
        elif args.command=='lessons':
            result=db.lessons()
        elif args.command=='render':
            render(db.latest()['bots']['video'],args.clip,args.output)
            result={'file':str(args.output)}
        elif args.command=='serve':
            import uvicorn
            from bots.dashboard.web import make_app
            uvicorn.run(make_app(args.db),host='127.0.0.1',port=8787)
            return
        else:
            result=db.latest()
        print(json.dumps(result,indent=2,ensure_ascii=False))
    finally:
        db.db.close()


if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    try:
        main()
    except ValidationError as exc:
        sys.exit(str(exc.errors(include_input=False,include_url=False)))
    except (KeyError,ValueError,OSError) as exc:
        sys.exit(f'Check configuration or data: {exc}')
    except httpx.HTTPError as exc:
        sys.exit('Connection failed: '+type(exc).__name__)
