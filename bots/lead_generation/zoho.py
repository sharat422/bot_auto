"""Zoho Mail for Bolcash. Read with IMAP EXAMINE and append unsent drafts only."""
import argparse
import base64
from datetime import date, datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, make_msgid
from getpass import getpass
from html import unescape
import imaplib
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys

from . import followups, gmail, mailbox, qualified as q

# Bind the operator's mailbox without putting the address or credentials in Git.
SENDER_KEY = "f80f580572b6256c6a8b4876a8a09b7863d401bd87ae122e2a5b6be2832ea26d"
SERVER = re.compile(r"imap(?:pro)?\.zoho\.(?:com|in|eu|com\.au|jp|ca|sa)")
LIMIT = 65536
CREDENTIALS = "zoho.dpapi"
ACTIVITY = "zoho-activity.json"


def check_sender(value):
    if not q.EMAIL.fullmatch(value) or q.fingerprint(value) != SENDER_KEY:
        raise q.Problem("Use the designated Bolcash Zoho mailbox. No other sender is enabled.")
    return value.lower()


def check_server(value):
    if not SERVER.fullmatch(value):
        raise q.Problem("Use the exact Zoho IMAP server name from Server Configuration Details, without a port.")
    return value


def settings(folder, setup):
    if sys.platform != "win32":
        raise q.Problem("Connect Zoho Mail from your Windows account.")
    import win32crypt
    if setup:
        account = check_sender(input("Bolcash Zoho email address: ").strip().lower())
        host = check_server(input("Zoho incoming IMAP server (hostname only): ").strip().lower())
        if not sys.stdin.isatty():
            raise q.Problem("Run setup in an interactive PowerShell window.")
        password = getpass("Zoho app password (hidden, then Enter): ").replace(" ","")
        if not password or not password.isascii() or not password.isalnum():
            raise q.Problem("Enter only your Zoho app password.")
        return account, host, password
    path = folder/CREDENTIALS
    if not path.is_file():
        raise q.Problem("Connect Zoho first with python -m bots zoho setup.")
    value = win32crypt.CryptUnprotectData(path.read_bytes(),None,None,None,1)[1]
    account, host, password = json.loads(value)
    return check_sender(account), check_server(host), password


def save_settings(folder, values):
    import win32crypt
    encrypted = win32crypt.CryptProtectData(json.dumps(values).encode(), "Bolcash Zoho",None,None,None,1)
    q.write(folder/CREDENTIALS, encrypted)


def checked(reply):
    status, data = reply
    if status != "OK":
        raise q.Problem("Zoho refused a mailbox operation. Check IMAP access and folder settings.")
    return data


def mailboxes(client):
    names = {}
    for line in checked(client.list()):
        if not isinstance(line,bytes):
            continue
        match = re.fullmatch(rb'\(([^)]*)\) (?:".*?"|NIL) (.+)',line)
        if not match:
            continue
        flags = match[1].lower().split()
        if b'\\noselect' in flags:
            continue
        raw = match[2].strip(b'"')
        if not re.fullmatch(rb"[\x20-\x7e]+",raw) or b'"' in raw or b'\\' in raw:
            continue
        name = raw.decode("ascii")
        for key, aliases in (("inbox",["inbox"]),("sent",["sent","sent mail","sent items"]),
                             ("drafts",["drafts","draft"]),("junk",["spam","junk"]),
                             ("trash",["trash","deleted items"]),("archive",["archive","archives"])):
            if ("\\"+key).encode() in flags or name.lower() in aliases:
                if key in names and names[key] != name:
                    raise q.Problem("Multiple Zoho system folders found. Check IMAP folder settings.")
                names[key] = name
                break
    if not {"inbox","sent","drafts"} <= names.keys() or len(set(names.values()))!=len(names):
        raise q.Problem("Make Inbox, Sent and Drafts visible in Zoho IMAP folder settings.")
    return names


def inline_text(message):
    if message.get_content_disposition()=="attachment" and message.get_content_type()!="message/delivery-status":
        return
    if message.get_content_type()=="message/delivery-status":
        yield message.as_string()
    elif message.get_content_maintype()=="multipart":
        for child in message.iter_parts():
            yield from inline_text(child)
    elif message.get_content_type() in ("text/plain","text/html"):
        body = message.get_content()
        if message.get_content_type()=="text/html":
            body = unescape(re.sub("<[^>]+>", " ", re.split(r"<blockquote\b",body,flags=re.I)[0]))
        yield body


def parse_event(raw, timestamp, folder, account):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    headers = [{"name":k,"value":str(v)} for k,v in msg.items()]
    outgoing = folder in {"sent","drafts"}
    refs = re.findall(r"<[^<>\s]+>",str(msg.get("Message-ID") if outgoing else
                      msg.get("In-Reply-To") or msg.get("References","")))
    labels = {"sent":["SENT"], "drafts":["DRAFT"], "junk":["SPAM"]}.get(folder,[])
    body = "" if outgoing else "\n".join(inline_text(msg))
    event = mailbox.parse_message(dict(threadId=refs[0] if refs else "", internalDate=timestamp,
        labelIds=labels,payload=dict(mimeType="text/plain",headers=headers,
                                     body=dict(data=base64.urlsafe_b64encode(body.encode()).decode()))))
    if folder=="sent" and event["sender"]!={account}:
        # Other aliases count as prior outreach, never as this sender's introduction.
        event["subject"] = ""
    if not outgoing and len(raw)>=LIMIT and event["kind"]=="reply":
        event["kind"]="hold"
    event["stamp"] = timestamp
    parent = re.findall(r"<[^<>\s]+>",str(msg.get("In-Reply-To","")))
    event["parent"] = parent[0] if len(parent)==1 else ""
    if folder in {"trash","junk"} and event["kind"]=="reply":
        event["kind"]="hold"
    if not outgoing:
        followups.classify(event,msg)
    return event


def read_event(client, uid, kind, account):
    # A preview is sufficient for detecting responses. Never fetch the demo attachment from Sent.
    section = "BODY.PEEK[HEADER]" if kind in {"sent","drafts"} else f"BODY.PEEK[]<0.{LIMIT}>"
    result = checked(client.uid("FETCH",uid,f"(INTERNALDATE {section})"))
    parts = [r for r in result if isinstance(r,tuple)]
    if len(parts)!=1 or imaplib.Internaldate2tuple(parts[0][0]) is None:
        raise q.Problem("Incomplete Zoho message data. Repeat sync before drafting.")
    stamp = int(datetime(*imaplib.Internaldate2tuple(parts[0][0])[:6]).timestamp()*1000)
    return parse_event(parts[0][1],stamp,kind,account)


def search(client, terms):
    hits = set()
    for start in range(0,len(terms),8):
        batch = terms[start:start+8]
        # IMAP OR is binary. All addresses come from validated contact fields.
        expr = "OR "*(len(batch)-1)+" ".join(batch)
        data = checked(client.uid("SEARCH",None,expr))
        if len(data)!=1 or not isinstance(data[0],bytes):
            raise q.Problem("Incomplete Zoho search. No draft created.")
        hits.update(data[0].split())
    if any(not uid.isdigit() for uid in hits):
        raise q.Problem("Unexpected Zoho search result.")
    return hits


def collect(client, folders, account, book):
    hosts = mailbox.targets(book)
    addresses = {r["contact"].lower() for r in q.active(book).values() if q.EMAIL.fullmatch(r.get("contact",""))}
    events = []
    for kind in ("sent","drafts","inbox","junk","trash","archive"):
        if kind not in folders:
            continue
        checked(client.select('"'+folders[kind]+'"',readonly=True))
        terms = ['SUBJECT "'+mailbox.SUBJECT+'"','SUBJECT "Bolcash demo follow-up"']
        keys = ("TO","CC","BCC") if kind in {"sent","drafts"} else ("FROM",)
        if kind not in {"sent","drafts"}:
            terms += ['FROM "mailer-daemon"','FROM "postmaster@"','SUBJECT "Delivery Status Notification"']
        for key in keys:
            terms += [f'{key} "{addr}"' for addr in sorted({"@"+h for h in hosts} | addresses)]
        uids = search(client, terms)
        if len(events)+len(uids)>1000:
            raise q.Problem("Over 1,000 matching messages. Review your Zoho mailbox manually.")
        for uid in sorted(uids,key=int):
            event = read_event(client,uid,kind,account)
            if kind=="sent" and event["subject"]==mailbox.SUBJECT:
                addresses.update(event["recipients"])
            events.append(event)
    return events


def persist(folder, state):
    q.write(folder/ACTIVITY,json.dumps(state,indent=2).encode())


def sync(folder, client, folders, account, book):
    check_sender(account)
    prior = q.mail_state(folder)
    if (folder/CREDENTIALS).exists() and not (folder/ACTIVITY).exists():
        raise q.Problem("Missing Zoho activity file. Restore your contact history before syncing.")
    if (folder/ACTIVITY).exists() and (prior.get("provider")!="zoho" or prior.get("account")!=SENDER_KEY):
        raise q.Problem("Unexpected Zoho mailbox. Check the local history.")
    # Preserve historical suppressions and prevent a legacy Gmail contact from
    # authorizing a follow-up in a different mailbox.
    if prior and prior.get("provider")!="zoho":
        for row in prior["records"].values():
            if row.get("sent") or row.get("draft") or row.get("intro_reserved") or row.get("follow_reserved"):
                row.setdefault("hold",date.today().isoformat())
    events = collect(client,folders,account,book)
    state = mailbox.reduce_events(book,events,prior,account)
    state["provider"] = "zoho"
    followups.annotate(state,events,account)
    persist(folder,state)
    return state


def draft(folder, client, folders, account, book, state, args):
    account = check_sender(account)
    if state.get("provider")!="zoho" or state.get("account")!=SENDER_KEY:
        raise q.Problem("Run Zoho setup before preparing a draft.")
    domain = q.normalized_domain(args.domain)
    lead = q.eligible(domain,book,state,args.follow_up)
    if getattr(args,"queued_intro",None):
        if (args.follow_up or args.queued_intro != lead.get("intro_key")
                or args.queued_intro != q.intro_token(domain,lead,state)):
            raise q.Problem("Check the approved introduction.")
        msg = EmailMessage(policy=policy.SMTP)
        msg["To"] = lead["contact"]
        msg["Subject"] = mailbox.SUBJECT
        msg.set_content(q.email_text(lead,False,attach=False))
    else:
        msg = gmail.compose(lead,args.follow_up,args.video)
    if args.follow_up:
        step,_ = q.planned_step(state["records"][domain],lead)
        stats = q.template_stats(state,date.today().isoformat())
        variant = q.variant_for(domain,step,stats)
        msg.replace_header("Subject",q.SUBJECTS[step][variant])
        msg.set_content(q.follow_text(lead,step,variant))
    msg["From"] = account
    msg["Reply-To"] = account
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=account.split("@")[1])
    if not args.create:
        print("Local preview only.")
        for key in ("From","Reply-To","To","Subject"):
            print(key+":",msg[key])
        print(msg.get_body().get_content())
        if not args.follow_up:
            print("Video:",args.video)
        return
    if not args.confirm_permission:
        raise q.Problem("Confirm permission with --confirm-permission before creating a draft.")
    raw = msg.as_bytes()
    flag = "follow_reserved" if args.follow_up else "intro_reserved"
    record = state["records"].setdefault(domain,{})
    record[flag] = date.today().isoformat()
    if args.follow_up:
        record.setdefault("reservations",{})[str(step)] = dict(
            date=record[flag],to=q.fingerprint(lead["contact"]),variant=variant)
    persist(folder,state)
    try:
        checked(client.append('"'+folders["drafts"]+'"',r"(\Draft)",None,raw))
    except Exception:
        raise q.Problem("Draft save uncertain. Check Zoho Drafts. Duplicate protection remains on.") from None
    record["draft"] = record[flag]
    persist(folder,state)
    print("Saved one unsent Zoho draft. Check From and the recipient in Zoho Mail before sending.")


def approved_introductions(folder, client, folders, account, book, state):
    """Revalidate public evidence and Zoho before each unsent introduction."""
    updates = []
    created = 0
    for host,lead in sorted(book.items()):
        token = lead.get("intro_key")
        if not token or state["records"].get(host):
            continue
        try:
            age = (date.today()-date.fromisoformat(lead.get("intro_date",""))).days
            if not 0 <= age < 2:
                raise q.Problem("Approval expired. Review again.")
            q.eligible(host,book,state)
            proof = lead.get("intro_proof","")
            if q.website(proof)!=host or token != q.intro_token(host,lead,state):
                raise q.Problem("Review the changed recipient or message.")
            evidence = q.inspect_site(proof,cities=q.MARKETS["both"])
            q.confirm_intro(host,book,state,evidence,token)
        except (q.Problem,ValueError) as exc:
            updates.append(host+" · Paused · "+(str(exc) if isinstance(exc,q.Problem) else "Check the approval date."))
            continue
        # Failed scans and uncertain writes abort the batch. Never retry a
        # reserved address, even when Drafts indexing is delayed.
        state = sync(folder,client,folders,account,book)
        try:
            q.confirm_intro(host,book,state,evidence,token)
        except q.Problem:
            updates.append(host+" · Check changed mailbox activity.")
            continue
        args = argparse.Namespace(domain=host,follow_up=False,create=True,confirm_permission=True,
                                  video=None,queued_intro=token)
        draft(folder,client,folders,account,book,state,args)
        updates.append(host+" · Saved in Zoho Drafts.")
        created += 1
        if created>=q.SHORTLIST:
            break
    text = [datetime.now().astimezone().isoformat(timespec="seconds"), *updates]
    q.write(folder/"introductions.txt", ("\n".join(text)+"\n").encode("utf-8-sig"))
    for line in updates:
        q.console(line)
    return state


def approved_drafts(folder, client, folders, account, book, state):
    # Called under pipeline_lock after a complete scan. Refresh between writes
    # so a reply arriving while another company is processed can stop a draft.
    queue = q.follow_queue(book,state,date.today().isoformat())
    created = 0
    for item in queue:
        host = item["host"]
        if "body" not in item or book[host].get("auto_to") != q.fingerprint(book[host]["contact"]):
            continue
        if created:
            state = sync(folder,client,folders,account,book)
            try:
                q.eligible(host,book,state,True)
            except q.Problem:
                continue
        args = argparse.Namespace(domain=host,follow_up=True,create=True,confirm_permission=True,video=None)
        draft(folder,client,folders,account,book,state,args)
        created += 1
    return state


def show_followups(book,state):
    today = date.today().isoformat()
    for item in q.follow_queue(book,state,today):
        print(item["host"],item["label"])
        if "body" in item:
            print(item["subject"],"("+item["variant"]+")")
            print(item["body"])
    for step,variants in q.template_stats(state,today).items():
        for key,(positive,n) in variants.items():
            print(f"Day {step} {key}: {positive}/{n} positive after seven days")


def schedule(at):
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",at):
        raise q.Problem("Use a local 24-hour time such as 07:05.")
    script = Path(__file__).with_name("zoho_daily.py").resolve()
    command = subprocess.list2cmdline([sys.executable,"-E",str(script)])
    subprocess.run(["schtasks.exe","/Create","/TN","Bolcash Zoho review","/SC","DAILY",
                    "/ST",at,"/TR",command,"/IT","/F"],check=True)
    print("Zoho sync scheduled at",at,"while signed in.")


def add_options(parser):
    commands = parser.add_subparsers(dest="action",required=True)
    setup = commands.add_parser("setup",help="Connect the designated Zoho mailbox using an app password")
    setup.add_argument("--daily-at",metavar="HH:MM")
    refresh = commands.add_parser("sync",help="Refresh activity and prepare explicitly enabled Zoho drafts")
    refresh.add_argument("--read-only",action="store_true",help="Skip automatic Zoho drafts on this run")
    commands.add_parser("followups",help="View local reply priorities, draft previews and template results")
    commands.add_parser("status",help="Read cached activity offline")
    make = commands.add_parser("draft",help="Preview locally or create one unsent Zoho draft")
    make.add_argument("domain")
    make.add_argument("--video",type=Path,default=gmail.DEFAULT_VIDEO)
    make.add_argument("--follow-up",action="store_true")
    make.add_argument("--create",action="store_true")
    make.add_argument("--confirm-permission",action="store_true")


def run(folder,args):
    book = q.read_book(folder/"reviews.json")
    if args.action in {"status","followups"} or (args.action=="draft" and not args.create):
        state = q.mail_state(folder)
        if state.get("provider")!="zoho" or state.get("account")!=SENDER_KEY:
            raise q.Problem("Zoho is not connected. Run python -m bots zoho setup.")
        if args.action=="draft":
            return draft(folder,None,None,settings(folder,False)[0],book,state,args)
    else:
        if args.action=="draft" and not args.confirm_permission:
            raise q.Problem("Preview first. Creation requires --confirm-permission.")
        account,host,password = settings(folder,args.action=="setup")
        with imaplib.IMAP4_SSL(check_server(host),993,ssl_context=ssl.create_default_context(),timeout=45) as client:
            checked(client.login(check_sender(account),password))
            folders = mailboxes(client)
            state = sync(folder,client,folders,account,book)
            if args.action=="sync" and not getattr(args,"read_only",False):
                state = approved_drafts(folder,client,folders,account,book,state)
                state = approved_introductions(folder,client,folders,account,book,state)
            if args.action=="setup":
                save_settings(folder,(account,host,password))
            if args.action=="draft":
                return draft(folder,client,folders,account,book,state,args)
        if args.action=="setup" and args.daily_at:
            schedule(args.daily_at)
    print("Last successful Zoho Mail sync:",state["updated"])
    if args.action=="followups":
        return show_followups(book,state)
    for host,row in sorted(state["records"].items()):
        print(host,q.mail_label(row))


def main(args=None):
    # The CLI passes a Namespace, while zoho_daily.py passes ["sync"].
    if args is None or isinstance(args, (list, tuple)):
        parser = argparse.ArgumentParser(description=__doc__)
        add_options(parser)
        args = parser.parse_args(args)
    folder = Path(os.environ.get("LOCALAPPDATA",Path.home()/".local"/"share"))/"Bolcash"/"Leads"
    try:
        folder.mkdir(parents=True,exist_ok=True)
        with q.pipeline_lock(folder):
            run(folder,args)
        result="OK"
    except q.Problem as exc:
        result=str(exc)
    except ImportError:
        result="Install pywin32 in the Windows Python environment used by the Leads task."
    except imaplib.IMAP4.error:
        result="Zoho IMAP failed. Check the server, enabled folders, IMAP access and app password."
    except subprocess.CalledProcessError:
        result="Sync succeeded but task registration failed. Run python -m bots zoho sync manually."
    except Exception as exc:
        result="Zoho unavailable ("+type(exc).__name__+"). Check setup and connectivity."
    if args.action in {"setup","sync"} and folder.is_dir():
        q.write(folder/"zoho-status.txt",(datetime.now().astimezone().isoformat()+" "+result+"\n").encode())
    if result!="OK":
        print(result)
        return 1
    return 0
