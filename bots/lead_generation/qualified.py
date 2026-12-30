"""Bolcash Hyderabad prospect review. Python 3.10+ on Windows with httpx and pywin32.
Run this file for one Brave search. --offline skips the API. --install backs up the
original daily runner and upgrades it in place. --restore reverses that change.
The browser page is served only on loopback. No search result archive, CRM update
or message sending. Only independently checked entries from the form are saved.
"""
import argparse
from datetime import date, datetime
from hashlib import sha256
from html import escape as esc, unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser

# Known standalone releases. Never overwrite an independently edited task.
PREVIOUS_REVIEW = "6324504ff295f624a7fbe7e28df867f931ff8fb2ecf698f9533758335ec595e4"
ORIGINAL = '7f8dc6d3314ec8a795c2a576ba3dd3e3b90cf9b52e29b1cf55fd2f4705618039'
API = "https://api.search.brave.com/res/v1/web/search"
THEMES = [
    ('Retail distribution', 'Hyderabad FMCG distributor "retailers" our distribution network'),
    ('Delivery rounds', 'Hyderabad grocery wholesale distributor kirana delivery fleet'),
    ('Territory sales', 'Hyderabad FMCG distribution company sales team retail outlets'),
    ('Food wholesalers', 'Hyderabad snacks beverages wholesale distributors retailers delivery'),
    ('Stockists', 'Secunderabad FMCG stockist distributors distribution warehouses retail stores'),
    ('Route sales', 'Hyderabad consumer goods distributor sales representatives retail delivery routes'),
    ('Kirana supply', 'Hyderabad kirana grocery suppliers wholesale daily delivery about us'),
]
OMIT = """justdial.com indiamart.com lotwaala.com yappe.in vanik.com getdistributors.com
tradeindia.com exportersindia.com indiabizlist.com sulekha.com dial4trade.com
yellowpages.in indiacom.com go4worldbusiness.com wholesalebox.in asklaila.com
indiainfo.net zaubacorp.com tofler.in thecompanycheck.com google.com facebook.com
linkedin.com instagram.com reddit.com quora.com youtube.com scribd.com medium.com
pinterest.com wikipedia.org amazon.in flipkart.com indeed.com naukri.com
glassdoor.co.in apna.co workindia.in urbanpro.com jobhai.com maps.app.goo.gl
classifiedsdekho.com bolcash.com x.com bold.pro thehindu.com thehindubusinessline.com
economictimes.com indiatimes.com metroindia.net moneycontrol.com thehansindia.com
livemint.com financialexpress.com indianexpress.com businesstoday.in business-standard.com
weekday.works iimjobs.com shine.com foundit.in rocketreach.co zoominfo.com crunchbase.com blogspot.com wordpress.com business.site
wa.me whatsapp.com bit.ly t.co salesforce.com""".split()
NOISE = re.compile(r"\b(?:jobs?|careers?|news|press release|industry report|recruitment|vacancies|hiring|vacanc(?:y|ies)|salary|directory|list of|top \d+|near me|"
                   r"franchise opportunities|distributorship opportunities|looking for distributors|"
                   r"become a distributor|distributors wanted|business listings?|classifieds|"
                   r"distributor management software|distribution software|best \d+|marketplace)\b", re.I)
RULES = [
    ("Hyderabad area",20,r"hyderabad|secunderabad|kukatpally|attapur|begumpet|medchal|uppal|madhapur|bala nagar|jeedimetla"),
    ("Distribution",20,r"distributors?|distributing|distribution|wholesal(?:e|ers?)|stockists?|super stockists?"),
    ("Consumer goods",15,r"fmcg|fast moving consumer goods|grocer(?:y|ies)|consumer goods|snacks?|staples|beverages?|confectionery|packaged foods?|dairy products|personal care|edible oils?"),
    ("Retail customers",15,r"retailers?|retail (?:outlets?|shops?|stores?|channels?|network)|kiranas?|supermarkets?|general trade"),
    ("Delivery rounds",10,r"fleet|delivery|deliveries|routes?|vans?|vehicles?|dispatch(?:es)?"),
    ("Field sales",10,r"field (?:team|sales|reps?)|sales (?:reps?|representatives?|team|force|people)|territor(?:y|ies|ial)|salesmen|beat plans?"),
    ("Dues or returns",10,r"payment collections?|cash collections?|dues collection|outstanding payments?|receivables?|credit sales?|retailer dues|payment reconciliation|sales returns?|damaged goods"),
]
PATTERNS = [re.compile(r"\b(?:"+pat+r")\b",re.I) for _,_,pat in RULES]
# Reviewed separately from the live feed. Claims are from these businesses' own pages.
PICKS = [
 ("JasKaur Enterprises", "https://jaskaurenterprises.com/",
  "Attapur wholesaler serving kiranas and supermarkets. It describes morning and evening deliveries in Hyderabad and GST invoicing.",
  "When a shop pays part of a morning bill by UPI, how does the evening team see the balance?",
  "If the two rounds share accounts, show one partial payment and the remaining retailer balance. Check whether they extend credit first."),
 ("Pushkal Marketing", "https://www.pushkalmarketing.com/about-us",
  "The company describes Hyderabad FMCG distribution, territory sales, two vehicles and an ordering system linked to stock. Confirm the current setup.",
  "After an order leaves the warehouse, where do drivers record short deliveries and the payment collected?",
  "Only explore a pilot if the current system leaves a gap. Test one partial delivery and the stock return on a single route."),
 ("10V Distributors", "https://10vdistributors.com/",
  "This Kukatpally FMCG distributor describes retailer supply, route planning and live tracking. Its collection process is unknown.",
  "Can you match cash and UPI receipts to individual retailer bills when the route closes?",
  "If tracking covers vehicles but leaves reconciliation manual, demonstrate one end-of-day settlement."),
 ("Ratan Impex", "https://ratanimpex.com/about-us/",
  "Hyderabad-based confectionery importer and distributor operating across India. It describes a retail network and a sales team. A national rollout may be too large.",
  "Does a local distribution partner control collections for a Hyderabad route and have authority to try a pilot?",
  "Look for a single branch or local partner. Defer if all purchasing is centralized."),
]
QUESTIONS = [
    ("Dues or returns","How do you link a partial payment or return to the original shop bill?"),
    ("Field sales","How does the owner check the total cash and UPI each salesperson brings back?"),
    ("Delivery rounds","If a shop accepts eight of ten boxes, where do the other two get recorded?"),
    ("Retail customers","When a retailer pays part of an invoice, how do you see what remains due?"),
]
NEEDS = ["Retailer dues", "Cash and UPI reconciliation", "Partial deliveries and returns", "Van stock", "Field sales closeout"]
STATUS = ("Qualified", "Fit verified", "Not a fit", "Do not contact")


class Problem(Exception):
    pass


def normalized_domain(host):
    host = host.lower().removeprefix("www.").rstrip(".")
    if len(host)>253 or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host):
        return ""
    if host.endswith((".local",".internal",".localhost",".onion",".invalid",".test",".example",".lan",".home",".arpa")):
        return ""
    if any(host==d or host.endswith("."+d) for d in OMIT):
        return ""
    return host


def website(url):
    if not isinstance(url,str) or not url.isascii() or len(url)>1800 or re.search(r'[\x00-\x20\x7f<>"\\]',url):
        return ""
    try:
        p = urlsplit(url)
        if p.scheme!="https" or p.netloc.lower() != p.hostname:
            return ""
        return normalized_domain(p.hostname)
    except (TypeError,ValueError):
        return ""


def plain(value):
    if not isinstance(value,str):
        return ""
    value = unescape(re.sub(r"<[^>]*>", " ", value[:1600]))
    return " ".join("".join(c if c.isprintable() else " " for c in value).split())


def rank(rows):
    """Score one page at a time. An identical URL or extra pages never earn bonus points."""
    by_host = {}
    for row in rows:
        if not isinstance(row,dict):
            continue
        url = row.get("url","")
        host = website(url)
        if not host or host.endswith((".gov.in",".edu",".ac.in",".edu.in",".pk")):
            continue
        title = plain(row.get("title"))[:135]
        desc = plain(row.get("description"))[:460]
        if NOISE.search(title+" "+urlsplit(url).path.replace("-"," ")) or re.search(
            r"\b(?:looking for distributors|distributors wanted|job openings|list of distributors|become a distributor)\b", desc, re.I):
            continue
        text = (title+" "+desc).replace("-"," ")
        if re.search(r"\b(?:pakistan|sindh|hyderabad sind|case study|distributor management software|sales automation software)\b",text,re.I):
            continue
        if re.search(r"\b(?:no longer|do not|does not|not a)\s+(?:serve|deliver|supply|distribute|distributor|wholesaler)\b",text,re.I):
            continue
        hits = [bool(p.search(text)) for p in PATTERNS]
        if not all(hits[:3]):
            continue
        tags = [rule[0] for rule,hit in zip(RULES,hits) if hit]
        score = sum(rule[1] for rule,hit in zip(RULES,hits) if hit)
        # A high-priority candidate needs a retail channel AND an operating signal.
        priority = hits[3] and any(hits[4:])
        q = next((q for tag,q in QUESTIONS if tag in tags), "Do you supply shops directly, and how often do you deliver to them?")
        missing = []
        if not hits[3]:
            missing.append("Confirm they supply retailers directly.")
        if not any(hits[4:]):
            missing.append("Check for routes, collections or field sales.")
        item = dict(host=host, url=url, title=title or host, description=desc, tags=tags, score=score,
                    priority=priority, question=q, gap=" ".join(missing) or "Confirm the company owns this site and ask what still takes manual work.")
        if host not in by_host or (priority,score) > (by_host[host]["priority"],by_host[host]["score"]):
            by_host[host]=item
    return sorted(by_host.values(),key=lambda r:(not r["priority"],-r["score"],r["host"]))


def search(key, theme, client):
    r=client.get(API,headers={"X-Subscription-Token":key,"Accept":"application/json"},
        params={"q":theme+" NOT site:justdial.com NOT site:indiamart.com NOT site:vanik.com",
                "country":"IN","search_lang":"en","result_filter":"web","count":20,"text_decorations":"false"})
    if r.status_code!=200:
        hint={401:"Check the Brave key.",403:"Check the Brave key and Web Search plan.",422:"Check the key and query settings.",
              429:"Brave quota or rate limit reached. Wait before retrying."}
        raise Problem("Brave HTTP "+str(r.status_code)+". "+hint.get(r.status_code,"Retry later."))
    payload=r.json()
    if not isinstance(payload,dict) or payload.get("type")=="ErrorResponse":
        raise Problem("Unexpected Brave response.")
    web=payload.get("web") or {}
    rows=web.get("results",[]) if isinstance(web,dict) else None
    if not isinstance(rows,list):
        raise Problem("Unexpected Brave results.")
    return rank(rows),len(rows)


def live(folder,theme):
    import httpx
    cache = folder / "brave.dpapi"
    if os.name == "nt" and cache.is_file():
        import win32crypt
        key = win32crypt.CryptUnprotectData(cache.read_bytes(), None, None, None, 1)[1].decode()
    else:
        key = os.environ.get("BRAVE_API_KEY", "").strip()
    if not key:
        raise Problem("Configure BRAVE_API_KEY or run the Windows daily Leads setup first.")
    with httpx.Client(timeout=30,trust_env=False,follow_redirects=False) as client:
        return search(key,theme,client)


def write(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        name=Path(tmp.name)
    try:
        name.write_bytes(data)
        os.replace(name,path)
    finally:
        name.unlink(missing_ok=True)


def signature(data):
    return sha256(data.replace(b"\r\n", b"\n").strip()).hexdigest()


def change_runner(folder, restore=False):
    """Upgrade only a known daily helper, retaining the first, exact backup."""
    target = folder / "bolcash_daily_leads.py"
    backup = folder / "bolcash_daily_leads.before-qualification.py"
    if not target.is_file() or target.is_symlink() or backup.is_symlink():
        raise Problem("Expected the existing Windows Leads runner. No changes made.")
    new = Path(__file__).read_bytes()
    old = target.read_bytes()
    same = signature(old) == signature(new)
    previous = signature(old) == PREVIOUS_REVIEW
    if restore:
        if not (same or previous) or not backup.is_file() or signature(backup.read_bytes()) != ORIGINAL:
            raise Problem("Runner or backup differs from the expected version. Nothing changed.")
        write(target, backup.read_bytes())
        return "Restored the original Leads runner."
    if same:
        return "This upgrade is already installed."
    if previous:
        if not backup.is_file() or signature(backup.read_bytes()) != ORIGINAL:
            raise Problem("Cannot verify the previous release's backup. No changes made.")
    else:
        if signature(old) != ORIGINAL or (backup.exists() and backup.read_bytes() != old):
            raise Problem("Your runner or backup has changed. No changes made.")
        if not backup.exists():
            with backup.open("xb") as f:
                f.write(old)
    if signature(backup.read_bytes()) != ORIGINAL or target.read_bytes() != old:
        raise Problem("The files changed while preparing the backup. Stopped.")
    write(target, new)
    return "Upgraded the existing Leads runner. Schedule unchanged. Use --restore to undo."


def read_book(path):
    if not path.exists():
        return {}
    data=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or any(not isinstance(k,str) or not normalized_domain(k) or
            not isinstance(v,dict) or v.get("status") not in STATUS or
            not all(isinstance(v.get(i),str) for i in ("name","checked","need")) for k,v in data.items()):
        raise Problem("Review file format is unexpected. No overwrite.")
    return data


def decide(form,allowed,book):
    host=normalized_domain(form.get("domain","").strip())
    if not host or host not in allowed or host!=form.get("source"):
        raise Problem("Type the domain of the business you checked, without https:// or a path.")
    name=plain(form.get("name",""))
    if not 2<=len(name)<=100:
        raise Problem("Enter the business name from your independent check.")
    choice=form.get("decision")
    if choice not in ("fit","no","block"):
        raise Problem("Choose a review outcome.")
    if host in book and book[host]["status"]=="Do not contact" and choice!="block":
        raise Problem("This business is marked do not contact. It remains excluded.")
    need=""
    if choice=="fit":
        if not all(form.get(k)=="yes" for k in ("identity","trade","operations")):
            raise Problem("Confirm the business, retail channel and workflow before marking a fit.")
        need=form.get("need","")
        if need and need not in NEEDS:
            raise Problem("Choose a listed need.")
        status="Qualified" if need and form.get("pilot")=="yes" else "Fit verified"
    else:
        status="Do not contact" if choice=="block" else "Not a fit"
    return host,dict(name=name,status=status,need=need,checked=date.today().isoformat())

STYLE="""
*{box-sizing:border-box}body{margin:0;background:#f4f5f1;color:#132e32;font:16px/1.53 'Segoe UI',Arial,sans-serif}
main,header>div{width:min(920px,92%);margin:auto}header{background:#10393c;color:#fff;padding:26px 0 22px}
header strong{color:#ffd381;letter-spacing:2px;font-size:13px}h1{margin:8px 0;font-size:32px;line-height:1.15}
nav{display:flex;flex-wrap:wrap;gap:5px;margin:20px 0}nav a{background:white;color:#174a4d;border-radius:7px;padding:8px 16px;text-decoration:none}
h2{margin:28px 0 6px;font-size:22px}h3{margin:6px 0 0;font-size:21px;line-height:1.25}
article{background:white;padding:20px 24px;margin:15px 0;border-radius:12px;border:1px solid #dae1dc;overflow-wrap:anywhere}
p{margin:8px 0}small,.hint{color:#486467;font-size:14px}a,summary{color:#00605b;font-weight:600}summary{cursor:pointer}
.tag{display:inline-block;padding:3px 10px;background:#e4f4ed;border-radius:8px;color:#105348;font-size:13px;font-weight:600;margin:2px}
.amber{color:#744710;background:#fff0ce}.question{border-left:4px solid #ebb14d;padding:9px 14px;background:#fff9ee;margin:12px 0}
label,details{display:block;margin:12px 0}button,input,select{font:inherit;max-width:100%;padding:8px;border:1px solid #a1b6b4;border-radius:6px}
input[type=text],select{display:block;width:420px}button{cursor:pointer;background:#125556;color:white;padding:9px 15px}
.note{background:#e3ece8;padding:15px 20px;border-radius:10px;margin:12px 0}
footer{margin:30px 0;padding:25px 0;border-top:1px solid #bdcec9}
"""

def form_for(host,action):
    options="".join(f'<option>{esc(n)}</option>' for n in NEEDS)
    return f"""<details><summary>Record my independent check</summary>
    <form method="post" action="{action}" autocomplete="off">
    <p class="hint">Use the business's own site or your own conversation. Only your entries are saved on this PC.
    Do not enter personal contact details. Saving again updates the decision for this domain.</p>
    <input type="hidden" name="source" value="{esc(host)}">
    <label>Business name <input type="text" name="name" required maxlength="100"></label>
    <label>Website domain you verified <input type="text" name="domain" placeholder="company.in" required></label>
    <label>Review outcome<select name="decision" required>
    <option value="">Choose an outcome</option><option value="fit">Confirm fit using the checks below</option>
    <option value="no">Not a fit</option><option value="block">Do not contact (keeps this domain excluded)</option></select></label>
    <label><input type="checkbox" name="identity" value="yes"> I verified this company operates in the Hyderabad area.</label>
    <label><input type="checkbox" name="trade" value="yes"> It supplies consumer goods to retailers or kiranas.</label>
    <label><input type="checkbox" name="operations" value="yes"> I confirmed a recurring delivery, stock or collection workflow.</label>
    <label>Problem confirmed by the business<select name="need"><option value="">No problem confirmed yet</option>{options}</select></label>
    <label><input type="checkbox" name="pilot" value="yes"> A decision-maker agreed to discuss a pilot.</label>
    <p class="hint">Qualified requires all three checks, a confirmed problem and agreement to discuss a pilot. Each update requires fresh confirmation.</p>
    <button>Save my review</button></form></details>"""


def render(rows,count,theme,book,action,err="",offline=False):
    known={website(link) for _,link,*_ in PICKS}
    picks=[p for p in PICKS if website(p[1]) not in book]
    new=[r for r in rows if r['host'] not in book and r['host'] not in known]
    ready=sum(v['status']=="Qualified" for v in book.values())
    mode="Offline preview" if offline else ("Search unavailable" if err else f"{count} results checked")
    out=[f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Bolcash | Hyderabad prospect review</title><style>{STYLE}</style><body>
    <header><div><strong>BOLCASH &nbsp; / &nbsp; SALES RESEARCH</strong>
    <h1>Hyderabad prospect review</h1>{esc(theme)} &nbsp; · &nbsp; {date.today().isoformat()} &nbsp; · &nbsp; {mode}</div></header>
    <main><nav><a href="#start">Researched · {len(picks)}</a><a href="#live">New sites · {len(new)}</a>
    <a href="#saved">Reviewed · {len(book)}</a><a href="#qualified">Qualified · {ready}</a></nav>
    <p class="note">Verify the business and the workflow first. Use the question only in a permitted conversation.
    A company website cannot confirm buying intent. Nothing is sent to anyone.</p>"""]
    if err:
        out.append('<p class="note amber">'+esc(err)+'</p>')
    out.append('<h2 id="start">Start with these companies</h2><p class="hint">Selected from company websites on 30 December 2026. Check whether these details are still current. Separate from today’s search.</p>')
    for name,link,evidence,question,demo in picks:
        host=website(link)
        out.append(f"""<article><span class="tag">Company website</span><h3>{esc(name)}</h3>
        <a href="{esc(link)}" target="_blank" rel="noopener noreferrer">{esc(host)} ↗</a>
        <p>{esc(evidence)}</p><div class="question"><b>Ask</b> &nbsp; {esc(question)}</div>
        <p><b>Demo decision</b> &nbsp; {esc(demo)}</p>{form_for(host,action)}</article>""")
    if not picks:
        out.append("<p>All four initial companies have been reviewed.</p>")
    out.append("""<h2 id="live">New sites from Brave Search</h2>
    <p class="hint">One topic rotates daily. These are leads to check. The score measures text matches, not purchase probability.</p>
    <details><summary>How priority works</summary>One page must mention the Hyderabad area (20), distribution or wholesale (20)
    and consumer goods (15). Retail customers add 15. Delivery, field sales and collections or returns add 10 each.
    Priority also requires a retail channel and at least one of those three workflows.
    Only the strongest page per host is shown. Known directory domains and common recruiting pages are screened out.
    A match can still be wrong.</details>""")
    if not new:
        out.append("<p class='note'>"+("Live search skipped." if offline or err else "No new matching domains this run. Known companies and previously reviewed sites are omitted.")+"</p>")
    for r in new:
        tier="Check first" if r["priority"] else "Missing evidence"
        chips="".join(f'<span class="tag">{esc(tag)}</span>' for tag in r["tags"])
        out.append(f"""<article><span class="tag amber">{tier} · {r['score']}/100</span><h3>{esc(r['title'])}</h3>
        <a href="{esc(r['url'])}" target="_blank" rel="noopener noreferrer">{esc(r['host'])} ↗</a>
        <p>{esc(r['description'])}</p>{chips}<p class="hint">{esc(r['gap'])}</p>
        <div class="question"><b>Ask</b> &nbsp; {esc(r['question'])}</div>
        {form_for(r['host'],action)}</article>""")
    out.append('<h2 id="saved">My reviews</h2><p class="hint" id="qualified">Only your own decisions are kept here. They are separate from Google Sheets.</p>')
    if not book:
        out.append("<p>No reviews saved yet.</p>")
    for host,r in sorted(book.items(),key=lambda item:(STATUS.index(item[1]["status"]),item[0])):
        update="" if r['status']=="Do not contact" else form_for(host,action)
        out.append(f"""<article><span class="tag">{esc(r['status'])}</span> <small>{esc(r['checked'])}</small>
        <h3>{esc(r['name'])}</h3><p>{esc(host)}</p><p>{esc(r['need'])}</p>{update}</article>""")
    out.append(f"""<footer><form method="post" action="{action}close"><button>Finish review</button></form>
    <p class="hint">Finish to stop the local session and discard search results. The session also ends after four hours.
    Your own reviews remain saved. No auto-posting or outreach.</p></footer></main></body></html>""")
    return "".join(out)


def server_for(folder,rows,count,theme,err="",offline=False):
    path=folder/"reviews.json"
    lock=threading.Lock()
    book=read_book(path)
    allowed=set(book)|{r["host"] for r in rows}|{website(p[1]) for p in PICKS}
    route="/"+secrets.token_urlsafe(24)+"/"
    finished=threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def answer(self,code,page="",location=None):
            body=page.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Cache-Control","no-store, max-age=0")
            self.send_header("Referrer-Policy","same-origin")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Content-Type-Options","nosniff")
            if location:
                self.send_header("Location",location)
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def valid(self):
            return not finished.is_set() and self.headers.get("Host")==host
        def do_GET(self):
            if not self.valid() or self.path!=route:
                return self.answer(404)
            with lock:
                page=render(rows,count,theme,book,route,err,offline)
            self.answer(200,page)
        def do_POST(self):
            if not self.valid() or self.path not in (route,route+"close") or self.headers.get("Origin") != origin:
                return self.answer(403)
            if self.path==route+"close":
                self.answer(200,"<p>Review finished. You can close this tab.</p>")
                finished.set()
                return
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=4096 or self.headers.get_content_type()!="application/x-www-form-urlencoded":
                    return self.answer(400)
                form={k:v[0] for k,v in parse_qs(self.rfile.read(n).decode(),max_num_fields=14).items()}
                with lock:
                    if read_book(path)!=book:
                        raise Problem("Another review window changed the file. Reopen this review before saving.")
                    domain,decision=decide(form,allowed,book)
                    updated=dict(book)
                    updated[domain]=decision
                    write(path,json.dumps(updated,indent=2,ensure_ascii=False).encode("utf-8"))
                    book.update(updated)
                self.answer(303,location=route+"#saved")
            except Problem as e:
                self.answer(400,f"<p>{esc(str(e))}</p><p>Press Alt + Left to return to the review.</p>")
            except (ValueError,OSError):
                self.answer(400,"Review could not be saved. Check the local file and try again.")
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    host="127.0.0.1:"+str(server.server_port)
    origin="http://"+host
    server.timeout=0.5
    return server,origin+route,finished


def console(msg):
    if sys.stdout:
        print(msg,flush=True)


def add_options(parser):
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--offline",action="store_true",help="Review starting companies and past checks without a search")
    mode.add_argument("--install",action="store_true",help="After a successful search back up and replace the original runner")
    mode.add_argument("--restore",action="store_true",help="Restore the backed-up runner without using Brave")


def main(args=None):
    if args is None:
        parser = argparse.ArgumentParser(description=__doc__)
        add_options(parser)
        args = parser.parse_args()
    if (args.install or args.restore) and os.name != "nt":
        console("Installation and restore require the existing Windows Leads task.")
        return 1
    folder=Path(os.environ.get("LOCALAPPDATA",str(Path.home()/".local"/"share")))/"Bolcash"/"Leads"
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/"bolcash_daily_leads.py"
    def status(msg):
        console(msg)
        dest="status.txt" if Path(__file__).resolve()==target.resolve() or args.install else "qualification-status.txt"
        write(folder/dest,(datetime.now().astimezone().isoformat(timespec="seconds")+"  "+msg+"\n").encode())
    try:
        if args.restore:
            console(change_runner(folder,True))
            return 0
        if args.install and not (folder / "brave.dpapi").is_file():
            raise Problem("The daily task needs the Windows-protected Brave key. No changes made.")
        theme,query=THEMES[date.today().weekday()]
        rows,count,err=[],0,""
        if not args.offline:
            try:
                rows,count=live(folder,query)
            except Problem as error:
                err=str(error)
            except ImportError:
                err="Install httpx and pywin32 in the Python environment used by the original Leads task."
            except Exception as error:
                err="Check your Windows login, saved key and connection ("+type(error).__name__+")."
        server,url,finished=server_for(folder,rows,count,theme,err,args.offline)
        with server:
            console("Review on this PC only: "+url)
            if not webbrowser.open_new_tab(url):
                raise Problem("Cannot open the default browser. Check your browser and retry.")
            if args.install and not err:
                try:
                    console(change_runner(folder))
                except Problem as issue:
                    err = str(issue)
            if err:
                status("FIX - "+err+(" Upgrade skipped." if args.install else ""))
            else:
                status("OK - "+("Offline review" if args.offline else "Hyderabad qualification search")+" opened. Click Finish review to exit.")
            until=time.monotonic()+4*3600
            while not finished.is_set() and time.monotonic()<until:
                server.handle_request()
        return int(bool(err))
    except Problem as e:
        status("FIX - "+str(e))
    except KeyboardInterrupt:
        return 0
    except Exception as e:
        status("FIX - Local review error ("+type(e).__name__+"). Check the local folder and browser.")
    return 1


if __name__=="__main__":
    sys.exit(main())
