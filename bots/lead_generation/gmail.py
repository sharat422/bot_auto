"""Optional Windows Gmail sync and one-at-a-time drafts. No send operation."""
import argparse
import base64
from datetime import date, datetime
from email.message import EmailMessage
from email.policy import SMTP
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import httpx
from . import qualified as q, mailbox

ROOT = "https://gmail.googleapis.com/gmail/v1/users/me/"
READ = "https://www.googleapis.com/auth/gmail.readonly"
COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
DEFAULT_VIDEO = Path.home()/"Downloads"/"Bolcash-Distributor-Demo.mp4"


class Gmail:
    def __init__(self, client):
        self.client = client

    def get(self, path, **params):
        response = self.client.get(ROOT+path, params=params)
        response.raise_for_status()
        return response.json()

    def owner(self):
        email = self.get("profile")["emailAddress"].lower()
        if not q.EMAIL.fullmatch(email):
            raise q.Problem("Unexpected Gmail profile.")
        return email

    def ids(self, query):
        params = dict(q=query, includeSpamTrash="true", maxResults=100)
        for _ in range(10):
            page = self.get("messages", **params)
            for msg in page.get("messages", []):
                yield msg["id"]
            if not page.get("nextPageToken"):
                return
            params["pageToken"] = page["nextPageToken"]
        raise q.Problem("Gmail returned too many pages. No draft created.")

    def message(self, mid):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", mid):
            raise q.Problem("Unexpected message ID.")
        return self.get("messages/"+mid, format="full")

    def create(self, message):
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
        response = self.client.post(ROOT+"drafts", json={"message":{"raw":raw}})
        response.raise_for_status()
        if not response.json().get("id"):
            raise q.Problem("Draft result unknown. Check Gmail Drafts.")


def credentials(folder, args):
    if os.name != "nt":
        raise q.Problem("Use your Windows account for Gmail setup and sync.")
    import win32crypt
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    token = folder/"gmail.dpapi"
    if args.action == "setup":
        client = args.client or folder.parent/"gmail_client.json"
        if not client.is_file():
            raise q.Problem("Save the Desktop OAuth JSON as %LOCALAPPDATA%\\Bolcash\\gmail_client.json.")
        scopes = [READ, COMPOSE] if args.compose else [READ]
        flow = InstalledAppFlow.from_client_secrets_file(
            str(client), scopes=scopes, autogenerate_code_verifier=True)
        cred = flow.run_local_server(host="127.0.0.1",port=0,timeout_seconds=180,
            prompt="consent select_account",access_type="offline",
            authorization_prompt_message="Choose the Gmail account used for distributor outreach.",
            success_message="Return to PowerShell to check the Bolcash setup.")
    else:
        if not token.is_file():
            raise q.Problem("Connect Gmail first with python -m bots gmail setup.")
        raw = win32crypt.CryptUnprotectData(token.read_bytes(),None,None,None,1)[1]
        cred = Credentials.from_authorized_user_info(json.loads(raw))
        if not cred.valid:
            cred.refresh(Request())
    if getattr(cred,"granted_scopes",None) and not set(cred.scopes).issubset(cred.granted_scopes):
        raise q.Problem("Requested Gmail permissions were not all granted. Reconnect or use read-only setup.")
    if not cred.refresh_token or not cred.has_scopes([READ]):
        raise q.Problem("Gmail read permission is required. Reconnect using setup.")
    if args.action=="draft" and args.create and not cred.has_scopes([COMPOSE]):
        raise q.Problem("Draft permission missing. Run python -m bots gmail setup --compose.")
    return cred


def save_token(folder, cred):
    import win32crypt
    protected = win32crypt.CryptProtectData(cred.to_json().encode(),"Bolcash Gmail",None,None,None,1)
    q.write(folder/"gmail.dpapi",protected)


def persist(folder, state):
    q.write(folder/"gmail-activity.json", json.dumps(state,indent=2).encode())


def sync(folder, api, book):
    prior = q.mail_state(folder)
    owner = api.owner()
    if prior and prior["account"] != q.fingerprint(owner):
        raise q.Problem("Different Gmail account. Reconnect the original outreach mailbox.")
    events = mailbox.collect(api,book)
    state = mailbox.reduce_events(book,events,prior,owner)
    persist(folder,state)
    return state


def compose(lead, follow, video):
    msg = EmailMessage(policy=SMTP)
    msg["To"] = lead["contact"]
    msg["Subject"] = "Bolcash demo follow-up" if follow else mailbox.SUBJECT
    msg.set_content(q.email_text(lead,follow))
    if not follow:
        if not video.is_file() or not 12 <= video.stat().st_size <= 16_000_000:
            raise q.Problem("Provide the five-minute demo MP4 (up to 16 MB) using --video.")
        data = video.read_bytes()
        if data[4:8]!=b"ftyp" or video.suffix.lower()!=".mp4":
            raise q.Problem("Choose an MP4 demo file.")
        msg.add_attachment(data,maintype="video",subtype="mp4",filename="Bolcash-Distributor-Demo.mp4")
    return msg


def draft(folder, api, book, state, args):
    domain = q.normalized_domain(args.domain)
    lead = q.eligible(domain,book,state,args.follow_up)
    msg = compose(lead,args.follow_up,args.video)
    if not args.create:
        print("Local preview only. Creation requires a fresh mailbox check.")
        print("To:",msg["To"],"\nSubject:",msg["Subject"],"\n",msg.get_body().get_content())
        if not args.follow_up:
            print("Video:",args.video)
        return
    if not args.confirm_permission:
        raise q.Problem("Confirm permission for this recipient with --confirm-permission.")
    record = state["records"].setdefault(domain,{})
    # Reserve before POST. In particular, do not retry a timeout automatically.
    flag = "follow_reserved" if args.follow_up else "intro_reserved"
    record[flag] = date.today().isoformat()
    persist(folder,state)
    try:
        api.create(msg)
    except Exception:
        raise q.Problem("Creation could not be confirmed. Check Gmail Drafts. Duplicate protection remains on.") from None
    record["draft"] = record[flag]
    persist(folder,state)
    print("Saved one unsent draft. Review it in Gmail before sending.")


def schedule(at):
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",at):
        raise q.Problem("Use a local 24-hour schedule such as 07:45.")
    script = Path(__file__).with_name("gmail_daily.py").resolve()
    command = subprocess.list2cmdline([sys.executable,"-E",str(script)])
    subprocess.run(["schtasks.exe","/Create","/TN","Bolcash Gmail review","/SC","DAILY",
                    "/ST",at,"/TR",command,"/IT","/F"],check=True)
    print("Gmail sync scheduled at",at,"while signed in.")


def add_options(parser):
    commands = parser.add_subparsers(dest="action", required=True)
    setup = commands.add_parser("setup",help="Authorize the outreach mailbox and sync")
    setup.add_argument("--client",type=Path)
    setup.add_argument("--compose",action="store_true",help="Disabled for distributor outreach")
    setup.add_argument("--daily-at",metavar="HH:MM")
    commands.add_parser("sync",help="Refresh local Gmail events")
    commands.add_parser("status",help="Show cached events without signing in")
    make = commands.add_parser("draft",help="Disabled. Use zoho draft")
    make.add_argument("domain")
    make.add_argument("--video",type=Path,default=DEFAULT_VIDEO)
    make.add_argument("--follow-up",action="store_true")
    make.add_argument("--create",action="store_true",help=argparse.SUPPRESS)
    make.add_argument("--confirm-permission",action="store_true")


def run(folder,args):
    if args.action=="draft" or getattr(args,"compose",False):
        raise q.Problem("Use python -m bots zoho draft for distributor outreach. Gmail drafting is disabled.")
    if (folder/"zoho-activity.json").exists():
        raise q.Problem("Zoho Mail is active. Use python -m bots zoho sync or status.")
    book = q.read_book(folder/"reviews.json")
    if args.action=="status":
        state = q.mail_state(folder)
    else:
        cred = credentials(folder,args)
        with httpx.Client(headers={"Authorization":"Bearer "+cred.token},
                          trust_env=False,follow_redirects=False,timeout=45) as client:
            api = Gmail(client)
            state = sync(folder,api,book)
            save_token(folder,cred)
        if args.action=="setup" and args.daily_at:
            schedule(args.daily_at)
    print("Last successful Gmail sync:",state.get("updated","not connected"))
    for host,entry in sorted(state.get("records",{}).items()):
        print(host,q.mail_label(entry))


def main(args=None):
    if args is None:
        parser = argparse.ArgumentParser(description=__doc__)
        add_options(parser)
        args = parser.parse_args()
    folder = Path(os.environ.get("LOCALAPPDATA",str(Path.home()/".local"/"share")))/"Bolcash"/"Leads"
    try:
        folder.mkdir(parents=True,exist_ok=True)
        with q.pipeline_lock(folder):
            run(folder,args)
        result = "OK"
    except q.Problem as e:
        result = str(e)
    except ImportError:
        result = "Install requirements-gmail.txt in this Python environment."
    except httpx.HTTPStatusError as e:
        result = f"Gmail HTTP {e.response.status_code}. Check Gmail API, OAuth scopes and quota."
    except subprocess.CalledProcessError:
        result = "Mailbox connected but Windows task registration failed. Run gmail sync manually."
    except Exception as e:
        result = "Gmail unavailable ("+type(e).__name__+"). Check setup and connection."
    if args.action in {"sync","setup"} and folder.is_dir():
        q.write(folder/"gmail-status.txt",(datetime.now().astimezone().isoformat()+" "+result+"\n").encode())
    if result!="OK":
        print(result)
        return 1
    return 0
