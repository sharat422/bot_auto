"""Bolcash regional prospect review. Python 3.10+ on Windows with httpx and pywin32.
Use --queries to set a bounded search budget. --offline skips the API. --install backs up the
original daily runner and upgrades it in place. --restore reverses that change.
The browser page is served only on loopback. No search result archive, CRM update
or message sending. Local reports use first-party evidence, reviewed records and cached mail activity.
"""
import argparse
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.client import HTTPConnection
import ipaddress
import socket
import ssl
from urllib.robotparser import RobotFileParser
from datetime import date, datetime, timedelta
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
from urllib.parse import parse_qs, urlsplit, urljoin, unquote
import webbrowser

# Known standalone releases. Never overwrite an independently edited task.
ACQUISITION_V6 = "cd8b7b6aa5785b2143f0f981daa7247d853bec30dc94755a7895ea457da2ad0f"
ACQUISITION_V5 = "38bff78dbc5080146539b6f463860a8d9a188cf099f67de101115bd9afc900ae"
ACQUISITION_V4 = "d767ea9254b14a476f4a14e56141060749bda219880508fb0f16c1086453e81b"
ACQUISITION_V3 = "997ab3d3e30950c4df5de751ef4ca4aeaf2d538c7bda541d5b469622bda140e5"
ACQUISITION_V2 = "160d52d4e865bb53351382d668c37010816d22af0721aae86625fbdd21e0068a"
PREVIOUS_REVIEW = "6324504ff295f624a7fbe7e28df867f931ff8fb2ecf698f9533758335ec595e4"
ACQUISITION_V1 = "b92566a1653463cf027c51c04e8d6919be30f7d470d6d679a9fcfd79da3b3ba3"
REPO_V1 = "0851fa18063100289d3548d0189b73aeb125c4c41eaecc6eeecf00f6f1a9e904"
ORIGINAL = '7f8dc6d3314ec8a795c2a576ba3dd3e3b90cf9b52e29b1cf55fd2f4705618039'
API = "https://api.search.brave.com/res/v1/web/search"
THEMES = [
    ('Retail distribution', 'Hyderabad FMCG "we distribute" retailers delivery about us'),
    ('Delivery rounds', 'Hyderabad "we supply" kirana grocery wholesale delivery'),
    ('Territory sales', '"Hyderabad" "our sales team" FMCG retail outlets distributor'),
    ('Food wholesalers', 'Hyderabad "we supply" snacks wholesale retailers delivery'),
    ('Stockists', 'Secunderabad "our warehouse" FMCG distributor retail stores'),
    ('Route sales', 'Hyderabad FMCG "our fleet" delivery retailers distributor'),
    ('Kirana supply', '"Hyderabad" "kirana stores" "daily delivery" wholesale groceries'),
    ('Local suppliers', 'Hyderabad "we supply" kirana stores wholesale daily groceries'),
    ('Spice distribution', 'Hyderabad wholesale spices distributor kirana stores delivery'),
    ('Beverage routes', 'Hyderabad beverage wholesale "retailers" our fleet delivery'),
    ('Grocery runs', 'Secunderabad grocery wholesale "we deliver" kirana shops'),
    ('Retail supply', 'Hyderabad FMCG "our distribution" retail network about us'),
]
# Split the existing quota across cities instead of multiplying it by area.
TELANGANA = ("Warangal", "Karimnagar", "Nizamabad", "Khammam", "Nalgonda", "Hanamkonda")
ANDHRA = ("Vijayawada", "Visakhapatnam", "Guntur", "Tirupati", "Kurnool", "Rajahmundry", "Nellore", "Kakinada")
MARKETS = {"hyderabad": ("Hyderabad",), "telangana": ("Hyderabad", *TELANGANA),
           "andhra": ANDHRA, "both": ("Hyderabad", *TELANGANA, *ANDHRA)}


def topics_for(region, budget, day):
    cities = MARKETS[region]
    if region == "both":
        cities = tuple(c for pair in zip(MARKETS["telangana"], ANDHRA) for c in pair) + (ANDHRA[-1],)
    topics = []
    for offset in range(budget):
        cycle, i = divmod(day.toordinal() * budget + offset, len(cities))
        title, query = THEMES[(cycle+i) % len(THEMES)]
        city = cities[i]
        # For pairs, rotate each state independently to avoid a pair of AP cities.
        if region=="both" and budget==2:
            pool = ANDHRA if offset else MARKETS["telangana"]
            city = pool[day.toordinal()%len(pool)]
        if city != "Hyderabad":
            query = re.sub("Hyderabad|Secunderabad", city, query)
        topics.append((city+" / "+title, query))
    return topics


# Keep exclusions separate from domain validation so earlier reviews still load.
EXCLUDE = """spirestock.com okcredit.in beatroute.io saleson.co.in vyaparapp.in
khatabook.com margcompusoft.com fieldassist.com bizom.com tradeindia.in
exportersindia.in clutch.co glassdoor.com in.indeed.com melvillereview.com magicpin.in
businessoptions.in brandstory.in supergatilogistics.com""".split()
EDITORIAL = re.compile(
    r"\b(?:complete list|top (?:ten|best)|list of|best distributors|how to|what is|"
    r"sales analysis|sales analytics|industry insights?|case stud(?:y|ies)|"
    r"software for|distribution platform|crm software|erp software|sales automation|"
    r"management software|free trial|book a demo|sponsored post|rankings?)\b", re.I)
ARTICLE_PATH = re.compile(r"/(?:blogs?|articles?|news|guides?|resources|insights|jobs|careers|directory|listings|features|category|tag|[12]\d{3})(?:/|$)",re.I)
EXPORT = re.compile(r"\b(?:exporters?|imports? and exports?|international trade|global distribution)\b", re.I)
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
    ("Distribution",20,r"distributors?|distributing|distribution|wholesal(?:e|ers?)|bulk suppl(?:y|iers?)|stockists?|super stockists?"),
    ("Consumer goods",15,r"fmcg|fast moving consumer goods|grocer(?:y|ies)|consumer goods|snacks?|staples|beverages?|confectionery|packaged foods?|dairy products|personal care|edible oils?|spices|cardamom|biscuits|grocery products|rice bags|pulses|flour"),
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
 ("Rozbasket", "https://rozbasket.com/bulk",
  "Describes recurring wholesale grocery orders, Hyderabad kirana delivery and consolidated GST invoicing.",
  "When a shop receives several deliveries, how do you match each shortage to the consolidated invoice?",
  "Check whether a single route needs help with partial deliveries before offering a demo."),
 ("Nandanaaya Spices", "https://nandanaayaspices.com/",
  "Describes a Hyderabad wholesale spice business supplying kiranas and supermarkets.",
  "Are orders delivered on regular local routes or only dispatched in bulk against advance payment?",
  "Check the route and payment process before suggesting a pilot."),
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


# Search results can describe a third party. A high score alone never unlocks a contact.
CLOSED_BUSINESS = re.compile(
    r"\b(?:shut down permanently|(?:permanently|temporarily) closed|closed (?:down|permanently|for good)|"
    r"(?:outlet|store|shop|business) (?:has |is )?shut\s*down|out of business|ceased (?:trading|operations)|no longer (?:open|operating))\b", re.I)
RECRUIT = re.compile(
    r"\b(?:distributorships?|dealerships?|(?:dealer|distributor|franchise) (?:opportunities|opportunity|enquiry|application)|"
    r"(?:onboarding|appointing|seeking|looking for|recruiting|join as|become) "
    r"(?:(?:a|an|new|our|local|exclusive|authorized|authorised|regional) ){0,3}(?:distributors?|dealers?|stockists?)|"
    r"(?:business|company|franchise) (?:available )?for sale)\b", re.I)
INTERMEDIARY = re.compile(
    r"\b(?:reviews?|reviewed by|ratings? (?:and|&) reviews|business listings?|local listings?|"
    r"creator partnerships?|influencer marketing|marketing agency|branding agency|advertising agency|"
    r"freight (?:forwarding|services?)|part (?:truck )?load|distribution transport|transport services?|"
    r"logistics (?:company|services?|provider)|courier services?|3pl provider|haulage|"
    r"find (?:local |the )?(?:distributors|suppliers|dealers)|business opportunities)\b", re.I)
OFFER = re.compile(
    r"\b(?:(?:we|our (?:team|company)) (?:also )?(?:deliver|supply|distribute|serve)|"
    r"(?:wholesalers?|distributors?|stockists?) (?:of|for|serving|supplying|with|delivering|based)|"
    r"(?:deliver(?:s|ing)?|suppl(?:y|ies|ying)|distribut(?:e|es|ing)) [^.!?]{0,85}\bto (?:local )?"
    r"(?:kiranas?|retailers?|retail (?:shops|stores|outlets)|supermarkets?)|"
    r"our (?:fleet|delivery routes|distribution network|retail network|sales team)|wholesale (?:and|&) retail distribution partner)\b", re.I)
MULTICITY = re.compile(
    r"\b(?:cities (?:including|like|such as)|across (?:major )?indian cities|pan india|lanes connect)\b", re.I)
LOCAL = re.compile(
    r"\b(?:(?:across|in|based in|serving|throughout|to) (?:greater )?(?:hyderabad|secunderabad)|"
    r"(?:hyderabad|secunderabad) (?:based|delivery|retailers?|market|distribution|kirana|office|warehouse)|"
    r"500\d{3})\b", re.I)


def unsuitable(title, description="", path=""):
    label = " ".join((title, unquote(path))).replace("-", " ").replace("_", " ")
    text = label+" "+description.replace("-", " ")
    return (CLOSED_BUSINESS.search(text) or RECRUIT.search(text) or INTERMEDIARY.search(label)
            or re.search(r"\b(?:business|company) available for sale\b", text, re.I))


AREA = {city: re.compile(r"\b"+city+r"\b", re.I) for city in TELANGANA+ANDHRA}
AREA["Hyderabad"] = PATTERNS[0]
AREA["Visakhapatnam"] = re.compile(r"\b(?:visakhapatnam|vizag|vishakhapatnam)\b",re.I)
AREA["Rajahmundry"] = re.compile(r"\b(?:rajahmundry|rajamahendravaram)\b",re.I)


def local_hits(text, cities):
    return [c for c in cities if AREA[c].search(text)]


def site_evidence(page, host, heading, cities=MARKETS["hyderabad"]):
    """All signals must belong to one page bearing this business's identity."""
    text = " ".join(page.parts).replace("-", " ")
    hits = [bool(pattern.search(text)) for pattern in PATTERNS]
    places = local_hits(text, cities)
    hits[0] = bool(places)
    tags = [city+" area" for city in places]+[rule[0] for rule, hit in zip(RULES[1:], hits[1:]) if hit]
    brand = re.sub("[^a-z0-9]", "", host.split(".")[0])
    identity = re.sub("[^a-z0-9]", "", (heading+" "+text[:120]).lower())
    # Keep short, ambiguous brands for a human check.
    branded = len(brand) >= 4 and brand in identity
    local = hits[0] and (not MULTICITY.search(text) or any(
        LOCAL.search(text) if city == "Hyderabad" else re.search(
            r"\b(?:based in |serving |warehouse in |office in )"+city+r"\b|\b"+city+r" (?:warehouse|office|based)\b",text,re.I)
        for city in places))
    match = bool(branded and local and all(hits[1:4]) and any(hits[4:]) and OFFER.search(text))
    return match, tags


def strip_contacts(text):
    # A snippet can contain contact information for a listing platform.
    return PHONE.sub("[phone omitted]", EMAIL.sub("[email omitted]", text))


def rank(rows, cities=MARKETS["hyderabad"], *, research=False):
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
        path = unquote(urlsplit(url).path)
        if (any(host == d or host.endswith("."+d) for d in EXCLUDE)
                or host.split(".")[0] in {"blog", "news", "jobs", "careers"}
                or unsuitable(title, desc, path)
                or ARTICLE_PATH.search(path) or EDITORIAL.search(title+" "+desc)
                or NOISE.search(unquote(path).replace("-", " "))):
            continue
        if NOISE.search(title+" "+urlsplit(url).path.replace("-"," ")) or re.search(
            r"\b(?:looking for distributors|distributors wanted|job openings|list of distributors|become a distributor)\b", desc, re.I):
            continue
        text = (title+" "+desc).replace("-"," ")
        if re.search(r"\b(?:pakistan|sindh|hyderabad sind|case study|distributor management software|sales automation software)\b",text,re.I):
            continue
        if re.search(r"\b(?:no longer|do not|does not|not a)\s+(?:serve|deliver|supply|distribute|distributor|wholesaler)\b",text,re.I):
            continue
        hits = [bool(p.search(text)) for p in PATTERNS]
        places = local_hits(text, cities)
        hits[0] = bool(places)
        # Short snippets can earn a site visit. Only first-party proof earns a recommendation.
        if not all(hits[:3]):
            if not research or not hits[1] or not (hits[0] or hits[2]) or not hits[3]:
                continue
        tags = [c+" area" for c in places]+[rule[0] for rule,hit in zip(RULES[1:],hits[1:]) if hit]
        score = sum(rule[1] for rule,hit in zip(RULES,hits) if hit)
        # A high-priority candidate needs a retail channel AND an operating signal.
        priority = all(hits[:4]) and any(hits[4:])
        if EXPORT.search(text) and not priority:
            continue
        q = next((q for tag,q in QUESTIONS if tag in tags), "Do you supply shops directly, and how often do you deliver to them?")
        missing = []
        if not hits[3]:
            missing.append("Confirm they supply retailers directly.")
        if not any(hits[4:]):
            missing.append("Check for routes, collections or field sales.")
        item = dict(host=host, cities=places or list(cities), url=url, title=strip_contacts(title) or host, description=strip_contacts(desc), tags=tags, score=score,
                    priority=priority, question=q, gap=" ".join(missing) or "Confirm the company owns this site and ask what still takes manual work.")
        if host not in by_host or (priority,score) > (by_host[host]["priority"],by_host[host]["score"]):
            by_host[host]=item
    return sorted(by_host.values(),key=lambda r:(not r["priority"],-r["score"],r["host"]))


def search(key, theme, client):
    r=client.get(API,headers={"X-Subscription-Token":key,"Accept":"application/json"},
        params={"q":theme+" -site:justdial.com -site:indiamart.com -site:okcredit.in -jobs -software -blog -distributorship -franchise",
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
    rows = rows[:20]
    return rank(rows, local_hits(theme, MARKETS["both"]) or MARKETS["hyderabad"], research=True),len(rows)


def discover(key, themes, client, pause=time.sleep):
    best, count = {}, 0
    for i, topic in enumerate(themes):
        if i:
            pause(1.1)
        try:
            rows, n = search(key, topic, client)
        except Exception as exc:
            if not i:
                raise
            reason = str(exc) if isinstance(exc, Problem) else "Connection failed."
            return list(best.values()), count, f"{i} searches completed. {reason}"
        count += n
        for row in rows:
            host = row["host"]
            if host in best:
                places = list(dict.fromkeys(best[host]["cities"]+row["cities"]))
                best[host] = min(best[host],row,key=order)
                best[host]["cities"] = places
            else:
                best[host] = row
    return list(best.values()), count, ""


def live(folder, themes):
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
        return discover(key,themes,client)


# Network checks run without search credentials, proxies, cookies or browser scripts.
AGENT = "BolcashResearch"
LIMIT = 450_000


class PublicHTTPS(HTTPConnection):
    def connect(self):
        addresses = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        public = []
        for *_, address in addresses:
            ip = ipaddress.ip_address(address[0])
            if (not ip.is_global or ip.is_multicast or ip.is_reserved or
                    (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo
                                          or ip in ipaddress.ip_network("64:ff9b::/96")))):
                raise Problem("Non-public destination.")
            public.append(str(ip))
        if not public:
            raise Problem("Name unavailable.")
        # Connect to the checked address. The original hostname is used for TLS.
        addr = min(public, key=lambda x: ":" in x)
        with socket.create_connection((addr, 443), timeout=self.timeout) as raw:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)


def fetch_page(url, timeout):
    parsed = urlsplit(url)
    if not website(url) or parsed.path.startswith("//"):
        raise Problem("Unsupported website.")
    conn = PublicHTTPS(parsed.hostname, 443, timeout=timeout)
    try:
        conn.request("GET", parsed.path or "/", headers={
            "Host":parsed.hostname, "User-Agent":AGENT+"/1.0",
            "Accept":"text/html,text/plain", "Accept-Encoding":"identity",
        })
        response = conn.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            return response.status, response.getheader("Location","")
        if response.status != 200:
            return response.status, ""
        if response.getheader("Content-Encoding","identity") != "identity":
            raise Problem("Unsupported encoding.")
        if response.headers.get_content_type() not in ("text/plain","text/html","application/xhtml+xml"):
            raise Problem("Unsupported content.")
        deadline = time.monotonic()+timeout
        data = bytearray()
        while len(data) <= LIMIT:
            if time.monotonic() > deadline:
                raise Problem("Page timeout.")
            chunk = response.read1(min(32768, LIMIT+1-len(data)))
            if not chunk:
                break
            data.extend(chunk)
        if len(data) > LIMIT and parsed.path == "/robots.txt":
            raise Problem("Check robots manually.")
        return 200, data[:LIMIT].decode("utf-8", "replace")
    finally:
        conn.close()


class CompanyHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.parts, self.title, self.labels = [], [], [], []
        self.hidden = None
        self.heading = False

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            return
        if tag in {"script","style","template","svg","noscript","iframe","form"}:
            self.hidden = tag
        elif tag in ("title","h1"):
            self.heading = True
        elif tag == "a":
            href = dict(attrs).get("href") or ""
            if href.lower().startswith(("tel:","mailto:")):
                self.labels.append(unquote(href.split("?",1)[0]))
            elif href:
                self.links.append(href)

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        if tag in ("title","h1"):
            self.heading = False

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())
            if self.heading:
                self.title.append(data.strip())


EMAIL = re.compile(r"(?<![\w.+-])([a-z0-9][a-z0-9._+-]{0,63})@([a-z0-9.-]{1,120}\.[a-z]{2,20})\b", re.I)
PHONE = re.compile(r"(?<!\d)(?:(?:\+?91|0)[ .()-]*)?((?:[6-9]|40)(?:[ .()-]*\d){8,9})(?!\d)")
ROLES = {"info","sales","contact","office","orders","hello","enquiry","enquiries","inquiry",
         "support","business","customercare","care","wholesale","marketing","distribution"}


def business_channels(page, host):
    """Only advertised role or brand mailboxes and labelled Indian phone lines."""
    brand = host.split(".")[0]
    text = " ".join(page.parts + page.labels)
    for local, domain in EMAIL.findall(text.lower()):
        if ((domain == host and local in ROLES)
                or (domain in {host, "gmail.com","outlook.com","yahoo.com"}
                    and len(brand) >= 5 and re.fullmatch(re.escape(brand)+r"[0-9]{0,4}", local.replace(".","")))):
            yield local+"@"+domain
    for match in PHONE.finditer(text):
        digits = re.sub(r"\D","",match.group(1))
        before = text[max(0,match.start()-40):match.start()]
        if (len(digits) == 10 and len(set(digits)) >= 3 and digits != "9876543210"
                and re.search(r"(?:\b(?:tel|call|contact|phone|mobile|whatsapp|office|sales)\b|📞|☎)[\s:|.()-]*(?:us\s+)?(?:on\s+)?$", before, re.I)):
            yield "+91"+digits


# The scheduled review is a standalone copy. Keep verification local to this file.
# These are entry points only. Never treat an old address as current evidence.
CONTACT_PAGES = {
    "pushkalmarketing.com": "https://www.pushkalmarketing.com/feedback-and-contact-us",
    "rozbasket.com": "https://rozbasket.com/contact",
    "nandanaayaspices.com": "https://nandanaayaspices.com/terms-and-conditions",
}


def company_name(page, host):
    """Prefer a short branded title over a search result or inferred legal name."""
    brand = re.sub("[^a-z0-9]","",host.split(".")[0])
    for title in page.title:
        for part in re.split(r"\s*[|–—:]\s*|\s+-\s+",plain(title)):
            if (len(brand)>=4 and len(part)<=100 and
                    re.sub("[^a-z0-9]","",part.lower())==brand):
                return part
    return ""


def prior_recipient(mail, host):
    row = mail.get("records",{}).get(host,{})
    if (mail.get("provider")=="zoho" and row.get("campaign") and row.get("confirmed")
            and row.get("count")==1 and row.get("sent") and not mail_hold(row)
            and not any(row.get(k) for k in ("draft","reply","follow_reserved","reservations"))
            and row.get("recipient") not in mail.get("blocked",[])):
        return row.get("recipient")


def match_published(page, host, key):
    # Only the original recipient can unlock a named company mailbox. Never
    # collect a directory of staff, or send a Zoho address to an external site.
    allowed = set(business_channels(page,host))
    for local,domain in EMAIL.findall(" ".join(page.parts+page.labels).lower()):
        address = local+"@"+domain
        if (domain==host or address in allowed) and fingerprint(address)==key:
            yield address


def verification_sites(book, mail):
    links = {website(p[1]):p[1] for p in PICKS}
    for host in sorted(set(active(book)) | previous_prospects(mail)):
        links.setdefault(host,"https://"+host+"/")
    sites = {}
    records = mail.get("records",{})
    suppressed = {h for h,r in book.items() if r["status"] in STATUS[2:]}
    suppressed.update(h for h,r in records.items() if mail_hold(r))
    for host,url in links.items():
        lead = book.get(host,{})
        row = records.get(host,{})
        if (not host or website(url)!=host or any(related(host,h) for h in suppressed)
                or any(related(host,h) for h in EXCLUDE)
                or lead.get("stage","Research") not in STAGES[:2]
                or EMAIL.fullmatch(lead.get("contact",""))
                or any(row.get(k) for k in ("draft","reply","follow_reserved","reservations"))
                or row.get("count",0)>1):
            continue
        sites[host]=url
    return sites


def verify_customers(book, mail, inspect=None):
    """Check six prospects in parallel, giving existing Zoho introductions priority."""
    sites = verification_sites(book,mail)
    hosts = sorted(sites,key=lambda h:(not prior_recipient(mail,h), h not in book, h))
    if len(hosts)>6:
        # Rotate across large backlogs, even if the first sites never respond.
        start = (date.today().toordinal()*6) % len(hosts)
        hosts = hosts[start:]+hosts[:start]
    def check(host):
        try:
            return (inspect or inspect_site)(sites[host],cities=MARKETS["both"],
                                            recipient=prior_recipient(mail,host))
        except (OSError,ValueError,Problem):
            return dict(contacts={},pages=[],tags=[],state="Manual check needed")
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(zip(hosts[:6],pool.map(check,hosts[:6])))


def proposed_contact(host, evidence, book, mail):
    """Re-evaluate eligibility against current local history on display and save."""
    lead = book.get(host,{})
    records = mail.get("records",{})
    row = records.get(host,{})
    if (not evidence or evidence.get("state")=="Excluded" or lead.get("status") in STATUS[2:]
            or lead.get("stage","Research") not in STAGES[:2]
            or EMAIL.fullmatch(lead.get("contact","")) or mail_hold(row)
            or any(row.get(k) for k in ("draft","reply","follow_reserved","reservations"))
            or any(related(host,h) for h in EXCLUDE)):
        return None
    key = prior_recipient(mail,host)
    if row and not key:
        return None
    if key:
        matches = evidence.get("matched",{})
    elif evidence.get("proof"):
        matches = evidence.get("contacts",{})
    else:
        return None
    choices = [(addr,url) for addr,url in matches.items() if EMAIL.fullmatch(addr)
               and website(url)==host and url in evidence.get("pages",[])
               and (not key or fingerprint(addr)==key)]
    if len(choices)!=1:
        return None
    addr,url = choices[0]
    digest = fingerprint(addr)
    if digest in mail.get("blocked",[]):
        return None
    for other,item in book.items():
        contact = item.get("contact","")
        if other!=host and (related(host,other) or item.get("blocked_email")==digest
                or (EMAIL.fullmatch(contact) and fingerprint(contact)==digest)):
            return None
    if any(h!=host and (related(host,h) or r.get("recipient")==digest) for h,r in records.items()):
        return None
    # Bind the checkbox to the evidence actually displayed. A changed match
    # must never silently replace a choice from a previously opened tab.
    token = sha256(json.dumps([host,addr,url,row,mail.get("account")],sort_keys=True).encode()).hexdigest()
    return addr,url,token


def proposal_field(host, evidence, book, mail):
    offer = proposed_contact(host,evidence,book,mail)
    row = mail.get("records",{}).get(host,{})
    if not offer:
        if (row.get("sent") and evidence and not EMAIL.fullmatch(book.get(host,{}).get("contact",""))
                and not mail_hold(row)):
            return '<p class="hint">No unique eligible match with Zoho Sent. Check the original recipient and the company page manually.</p>'
        return ""
    addr,url,token = offer
    reason = "Matches the original Zoho recipient" if row.get("sent") else "One public business email found"
    if not evidence.get("proof"):
        reason += " · Business fit requires your independent check"
    replace = " This replaces the saved phone number." if book.get(host,{}).get("contact") else ""
    return (f'<div class="note"><b>{reason}</b><p>{esc(addr)} · {anchor(url,"Open source page")}</p>'
            f'<label><input type="checkbox" name="accept_contact" value="{token}"> '
            f'I checked this email on the source page. Save it with its source.{replace}</label></div>')


def verification_panel(evidence,book,mail,explicit=False):
    if not evidence and not explicit:
        return ""
    names = {website(p[1]):p[0] for p in PICKS}
    rows = []
    for host,ev in evidence.items():
        offer = proposed_contact(host,ev,book,mail)
        if not offer:
            continue
        address,url,_ = offer
        history = mail.get("records",{}).get(host,{})
        name = book.get(host,{}).get("name") or names.get(host) or ev.get("company") or host
        reason = "Zoho Sent match" if history.get("sent") else "Public email"
        rows.append((not history.get("sent"),host,
                     f'<article><span class="tag">{reason}</span><h3>{esc(name)}</h3>'
                     f'<p>{esc(address)} · {anchor(url,"Source page")}</p>'
                     f'<p class="hint">{esc(mail_label(history) or "No matching sent history")}</p>'
                     f'<a href="#site-{esc(host)}">Review company and approve details</a></article>'))
    if not rows and not explicit:
        return ""
    description = ("Open the source, then review the company and select the email checkbox. "
                   "Nothing is saved until you approve it." if rows else
                   "No new email suggestions. Check the company cards below for missing evidence, saved details or prior outreach.")
    return (f'<h2 id="verify">Customer verification · {len(rows)} to review</h2>'
            f'<p class="hint">{description}</p><div class="grid">'+
            "".join(row[2] for row in sorted(rows))+'</div>')


def accept_contact(host, decision, form, evidence, book, mail):
    if decision["status"] not in STATUS[:2] or not form.get("accept_contact"):
        return save_channel(host,decision,form,evidence)
    if form.get("remove_contact") or form.get("manual","").strip() or form.get("channel"):
        raise Problem("Choose either the proposed email or a manual contact change.")
    offer = proposed_contact(host,evidence,book,mail)
    if not offer or form["accept_contact"]!=offer[2]:
        raise Problem("The proposed contact or Zoho history changed. Reload the review and check the source.")
    address,url,_ = offer
    decision.update(contact=address,source_url=url,contact_date=date.today().isoformat())
    if prior_recipient(mail,host):
        decision["public_recipient"]=fingerprint(address)


UNAVAILABLE = re.compile(
    r"\b(?:domain (?:is )?(?:parked|for sale|expired)|buy this domain|account suspended|"
    r"under construction|website coming soon|site (?:is )?unavailable|page not found|"
    r"service unavailable|temporarily unavailable|verify you are human)\b", re.I)
NON_DISTRIBUTOR = re.compile(
    r"\b(?:we (?:are (?:an? )?)?(?:marketing agency|software (?:provider|company)|logistics company)|"
    r"we (?:do not|don't) (?:supply|deliver|serve|sell to) (?:shops|kiranas?|retailers?)|"
    r"hyderabad sindh|pakistan|sell only to consumers)\b", re.I)


def inspect_site(link, fetch=fetch_page, cities=MARKETS["hyderabad"], recipient=None):
    host = website(link)
    result = dict(contacts={}, pages=[], tags=[], state="Manual check needed")
    if not host or any(host == d or host.endswith("."+d) for d in EXCLUDE):
        result["state"] = "Excluded"
        return result
    until = time.monotonic()+10
    policy = {}

    def request(url):
        left = until-time.monotonic()
        if left <= 0:
            raise Problem("Time limit.")
        return fetch(url, min(left, 3))

    def read(url):
        for _ in range(3):
            if website(url) != host:
                break
            parts = urlsplit(url)
            origin = "https://"+parts.hostname
            url = origin+(parts.path or "/")
            if origin not in policy:
                code, content = request(origin+"/robots.txt")
                if code not in (200, 404, 410) or (code == 200 and "<html" in content.lower()):
                    break
                robot = RobotFileParser()
                robot.parse(content.splitlines())
                policy[origin] = robot
            robot = policy[origin]
            if not robot.can_fetch(AGENT,url) or robot.crawl_delay(AGENT) or robot.request_rate(AGENT):
                break
            code, content = request(url)
            if code == 200:
                return url, content
            if code not in (301,302,303,307,308) or not content:
                break
            url = urljoin(url, content)
        raise Problem("Page unavailable.")

    try:
        parsed = urlsplit(link)
        root = "https://"+parsed.netloc+"/"
        pending = [link]
        if recipient and host in CONTACT_PAGES and link!=CONTACT_PAGES[host]:
            pending.append(CONTACT_PAGES[host])
        matched = {}
        if parsed.path not in ("", "/"):
            pending.append(root)
        contacts = {}
        for _ in range(3):
            if not pending:
                break
            target = pending.pop(0)
            try:
                url, content = read(target)
            except (OSError, Problem, ValueError):
                continue
            if url in result["pages"]:
                continue
            page = CompanyHTML()
            page.feed(content)
            heading = " ".join(page.title)
            text = " ".join(page.parts)
            if (unsuitable(heading, path=urlsplit(url).path)
                    or CLOSED_BUSINESS.search(text[:1800]) or RECRUIT.search(text[:800])
                    or EDITORIAL.search(heading) or NOISE.search(heading)
                    or re.search(r"\b(?:erp|crm|saas|software|sales automation)\b",heading,re.I)
                    or ARTICLE_PATH.search(urlsplit(url).path)):
                return dict(contacts={}, pages=[], tags=[], state="Excluded")
            if not text or UNAVAILABLE.search(text[:600]):
                continue
            if NON_DISTRIBUTOR.search(text[:1200]):
                return dict(contacts={}, pages=[], tags=[], state="Excluded")
            name = company_name(page,host)
            if name:
                result.setdefault("company",name)
            if recipient:
                for address in match_published(page,host,recipient):
                    matched.setdefault(address,url)
            match, tags = site_evidence(page, host, heading, cities)
            if match:
                if not result.get("proof") or len(tags)>len(result["tags"]):
                    result.update(state="Company site match", tags=tags, proof=url)
            elif "proof" not in result:
                result["state"] = "Partial match"
                if len(tags) > len(result["tags"]):
                    result["tags"] = tags
            result["pages"].append(url)
            for channel in business_channels(page, host):
                if len(contacts) < 6:
                    contacts.setdefault(channel, url)
            for href in page.links[:150]:
                nxt = urljoin(url, href)
                path = urlsplit(nxt).path
                if (website(nxt) == host and re.fullmatch(
                        r"/(?:pages/)?(?:feedback-and-contact|contact|reach|about)(?:[-_]?us)?(?:\.html?|\.php)?/?", path, re.I)):
                    nxt = "https://"+urlsplit(nxt).netloc+path
                    if nxt not in pending and nxt not in result["pages"]:
                        pending.insert(0 if "contact" in path.lower() else len(pending), nxt)
        if result.get("proof"):
            result["contacts"] = contacts
        # Matching Sent establishes only the contact, never distributor fit.
        if matched and (result.get("company") or result.get("proof") or
                        host in {website(p[1]) for p in PICKS}):
            result["matched"] = matched
    except Exception:
        # An unavailable third-party site must never cancel the daily review.
        pass
    return result


def order(row):
    return (not row["priority"], -row["score"], row["host"])


def related(a, b):
    return a == b or a.endswith("."+b) or b.endswith("."+a)


def inspect_row(row):
    return inspect_site(row["url"], cities=row["cities"]) if row.get("cities") != ["Hyderabad"] and row.get("cities") else inspect_site(row["url"])


def research_queue(rows, book, inspect=None, *, limit=5):
    seen = set(book) | {website(p[1]) for p in PICKS}
    fresh = []
    for row in sorted(rows, key=order):
        if not any(related(row["host"], domain) for domain in seen):
            fresh.append(row)
            seen.add(row["host"])
    batch = fresh[:limit]
    check = (lambda row: inspect(row["url"])) if inspect else inspect_row
    with ThreadPoolExecutor(max_workers=5) as pool:
        for row, evidence in zip(batch, pool.map(check, batch)):
            row["evidence"] = evidence
    return [r for r in fresh if r.get("evidence",{}).get("state") != "Excluded"]


# This code is also used by the standalone Windows Leads runner.
SITE_LIMIT = 60
TARGET = 10
SHORTLIST = 20


def contact_keys(channels):
    for value in channels:
        if EMAIL.fullmatch(value):
            yield fingerprint(value)
        elif PHONE.fullmatch(value):
            yield sha256(("phone:"+re.sub(r"\D","",value)[-10:]).encode()).hexdigest()


def known_contacts(book, mail):
    keys = set(mail.get("blocked", []))
    for lead in book.values():
        keys.update(contact_keys([lead.get("contact","")]))
        keys.add(lead.get("blocked_email"))
    for row in mail.get("records",{}).values():
        keys.add(row.get("recipient"))
    return keys - {None,""}


def live_fit(row):
    """Only successfully fetched HTTPS pages can supply the facts used to rank a site."""
    ev = row.get("evidence",{})
    host = row["host"]
    proof = ev.get("proof")
    pages = {url for url in ev.get("pages",[]) if website(url)==host}
    if ev.get("state")!="Company site match" or not proof or proof not in pages:
        return None
    contacts = {c:u for c,u in ev.get("contacts",{}).items()
                if u in pages and (EMAIL.fullmatch(c) or PHONE.fullmatch(c))}
    tags = ev["tags"]
    cities = [c for c in row["cities"] if c+" area" in tags]
    if not contacts or not cities or not all(rule[0] in tags for rule in RULES[1:4]) or not any(
            rule[0] in tags for rule in RULES[4:]):
        return None
    email = any(EMAIL.fullmatch(c) for c in contacts)
    phone = any(PHONE.fullmatch(c) for c in contacts)
    score = (50 + 15*("Dues or returns" in tags) + 10*("Delivery rounds" in tags)
             + 10*("Field sales" in tags) + 10*email + 5*phone)
    question = next(q for tag,q in QUESTIONS if tag in tags)
    return dict(host=host, url=proof, title=ev.get("company") or host, cities=cities,
                evidence=dict(ev, contacts=contacts), priority=True, tags=tags, score=score,
                question=question, description=" · ".join(cities)+" · "+segment(tags),
                fit=True, email=email, phone=phone)


def domain_key(host):
    return sha256(("domain:"+host).encode()).hexdigest()


def recent_history(folder, day):
    path = folder/"discovery-history.json"
    if not path.exists():
        return {}
    saved = json.loads(path.read_text("utf-8"))
    return {key:stamp for key,stamp in saved.items()
            if (day-date.fromisoformat(stamp)).days < 30}


def shortlist(rows, book, mail, history, day, inspect=None):
    """Inspect unique candidates, then rank only independently sourced matches."""
    known = set(book) | set(mail.get("records",{})) | {website(p[1]) for p in PICKS}
    previous = {k for k,v in history.items() if v != day.isoformat()}
    fresh = []
    for row in sorted(rows, key=order):
        host = row["host"]
        if (not host or website(row["url"])!=host or any(related(host,h) for h in known)
                or any(domain_key(".".join(host.split(".")[i:])) in previous
                       for i in range(len(host.split("."))-1))):
            continue
        known.add(host)
        fresh.append(row)
    checked = min(len(fresh),SITE_LIMIT)
    batch = research_queue(fresh[:checked], {}, inspect, limit=SITE_LIMIT)
    stats = outcomes(book)
    matches = [r for item in batch if (r:=live_fit(item))]
    matches.sort(key=lambda r: priority(r,r["evidence"],stats))
    channels = known_contacts(book,mail) | previous
    selected = []
    duplicates = 0
    for row in matches:
        keys = set(contact_keys(row["evidence"]["contacts"]))
        if keys & channels:
            duplicates += 1
            continue
        channels.update(keys)
        selected.append(row)
        if len(selected)==SHORTLIST:
            break
    return selected, dict(checked=checked, skipped=len(rows)-len(fresh),
                          over=len(fresh)-checked, failed=checked-len(matches),
                          duplicate_contacts=duplicates)


def daily_report(rows, book, mail, totals, count, theme, err, now):
    today = now.date().isoformat()
    yesterday = (now.date()-timedelta(days=1)).isoformat()
    records = mail.get("records",{})
    replies, earlier, demos = [], [], {}
    for host in sorted(set(book) | set(records)):
        lead = book.get(host,{})
        event = records.get(host,{})
        paused = mail_hold(event) or lead.get("status") in STATUS[2:]
        if event.get("reply") in (today,yesterday):
            label = "Paused" if paused else event.get("interest","Review in Zoho")
            target = replies if event["reply"]==today else earlier
            target.append(f"{host} · {label}")
        if paused or lead.get("stage") in STAGES[4:]:
            continue
        if lead.get("stage")=="Demo booked":
            demos[host] = "Booked"+(" · next follow-up "+lead["follow"] if lead.get("follow") else "")
        elif event.get("interest")=="Demo requested" and event.get("reply"):
            demos[host] = "Requested · confirm in Zoho"
    lines = ["Bolcash daily sales review · "+now.isoformat(timespec="seconds"), theme,
             f"{count} search results · {totals['checked']} sites checked · "
             f"{totals['skipped']} known or repeated · {totals['over']} beyond website budget",
             f"{totals['failed']} without usable proof and contact · "
             f"{totals['duplicate_contacts']} repeated or suppressed contacts",
             f"New prospects · {len(rows)} / target {TARGET}–{SHORTLIST}"]
    if err:
        lines.append("Search incomplete · "+err)
    if len(rows)<TARGET:
        lines.append("Below target. Only reachable companies with local retail supply evidence and a public contact are counted.")
    for i,row in enumerate(rows,1):
        kinds = " + ".join(k for k in ("email","phone") if row[k])
        lines.append(f"{i}. {row['title']} · {row['host']} · {row['score']}/100 · {kinds}")
        lines.append("   "+" · ".join(row["tags"])+" · "+row["url"])
    stamp = mail.get("updated","")
    lines += ["", "Mail snapshot · "+(stamp or "not connected")]
    if mail.get("provider")!="zoho" or stamp[:10]!=today:
        lines.append("Zoho history missing or from another day. Counts may be incomplete. Refresh before outreach.")
    lines.extend([f"Replies today · {len(replies)}",*replies,
                  f"Latest reply yesterday · {len(earlier)}",*earlier,
                  f"Pending demonstrations · {len(demos)}"])
    lines.extend(f"{host} · {label}" for host,label in demos.items())
    queued = [host for host,lead in book.items() if lead.get("intro_key")
              and not records.get(host) and lead.get("stage")=="Research"]
    lines.extend([f"Introductions awaiting sync or review · {len(queued)}",*sorted(queued)])
    lines.extend(["", "Check sources and Zoho Sent before approving outreach. No email sent by this review."])
    return "\n".join(lines)+"\n"


def discovery_run(folder, rows, count, theme, err, inspect=None):
    """Network work outside the pipeline lock. Recheck history before recording results."""
    day = date.today()
    book = read_book(folder/"reviews.json")
    mail = mail_state(folder)
    history = recent_history(folder,day)
    selected, totals = shortlist(rows,book,mail,history,day,inspect)
    with pipeline_lock(folder):
        book = read_book(folder/"reviews.json")
        mail = mail_state(folder)
        history = recent_history(folder,day)
        forbidden = set(book) | set(mail.get("records",{}))
        keys = known_contacts(book,mail)
        selected = [r for r in selected if not any(related(r["host"],h) for h in forbidden)
                    and not keys.intersection(contact_keys(r["evidence"]["contacts"]))]
        for row in selected:
            history[domain_key(row["host"])] = day.isoformat()
            for key in contact_keys(row["evidence"]["contacts"]):
                history[key] = day.isoformat()
        report = daily_report(selected,book,mail,totals,count,theme,err,datetime.now().astimezone())
        write(folder/"discovery-history.json", json.dumps(history,sort_keys=True).encode())
        write(folder/"daily-report.txt",report.encode("utf-8-sig"))
    return selected,report


def write(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        name=Path(tmp.name)
    try:
        name.write_bytes(data)
        os.replace(name,path)
    finally:
        name.unlink(missing_ok=True)


@contextmanager
def pipeline_lock(folder):
    # OS locks release on process exit, including an interrupted scheduled run.
    with (folder/"pipeline.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Problem("A mailbox or review update is running. Try again shortly.") from None
        yield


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
    previous = signature(old) in (PREVIOUS_REVIEW, REPO_V1, ACQUISITION_V1, ACQUISITION_V2, ACQUISITION_V3, ACQUISITION_V4, ACQUISITION_V5, ACQUISITION_V6)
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
    for domain, item in data.items():
        if normalized_domain(domain) != domain or not valid_record(item, domain):
            raise Problem("Invalid pipeline data. No changes made.")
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
    result = dict(name=name, status=status, need=need, checked=date.today().isoformat())
    return host, advance(form, book.get(host, {}), result)

STAGES = ("Research", "Contacted", "Replied", "Demo booked", "Demo completed",
          "Installed", "Pilot active", "Won", "Lost")
CLOSED = {"Won","Lost"}
SEGMENTS = ("Unassigned", "Retailer collections", "Route delivery", "Field sales", "Wholesale")


def segment(tags):
    for signal, group in zip(("Dues or returns","Delivery rounds","Field sales"),SEGMENTS[1:]):
        if signal in tags:
            return group
    return "Wholesale"


def valid_record(item, domain):
    try:
        date.fromisoformat(item["checked"])
        if item.get("follow") and "stage" not in item:
            return False
        if item.get("follow"):
            date.fromisoformat(item["follow"])
        if item.get("contact"):
            date.fromisoformat(item["contact_date"])
            if website(item["source_url"]) != domain or not isinstance(item["contact"],str):
                return False
        if item.get("segment","Unassigned") not in SEGMENTS or item.get("stage","Research") not in STAGES:
            return False
        if item.get("approved") and ("stage" not in item or "segment" not in item):
            return False
        if not isinstance(item.get("history",[]),list):
            return False
        for event in item.get("history",[]):
            day, stage = event
            if stage not in STAGES:
                return False
            date.fromisoformat(day)
        return True
    except (ValueError, KeyError, TypeError):
        return False


def advance(form, old, result):
    if result["status"] in STATUS[2:]:
        if result["status"]=="Do not contact" and EMAIL.fullmatch(old.get("contact","")):
            result["blocked_email"] = fingerprint(old["contact"])
        elif old.get("blocked_email"):
            result["blocked_email"] = old["blocked_email"]
        return result  # Also discard contacts, reminders and export approval.
    stage = form.get("stage",old.get("stage","Research"))
    group = form.get("segment",old.get("segment","Unassigned"))
    if stage not in STAGES or group not in SEGMENTS:
        raise Problem("Select a valid stage and customer group.")
    if stage in STAGES[3:-1] and result["status"] != "Qualified":
        raise Problem("Confirm the problem and pilot agreement before recording a demo, installation, pilot or win.")
    if stage == "Lost":
        result["status"] = "Fit verified"
    due = "" if stage in CLOSED else form.get("follow","")
    if due:
        try:
            due = date.fromisoformat(due).isoformat()
        except ValueError:
            raise Problem("Choose a valid follow-up date.") from None
    if "stage" not in form and "stage" not in old:
        return result
    history = list(old.get("history",[]))
    if stage != old.get("stage"):
        history.append([result["checked"], stage])
    result.update(stage=stage, segment=group, follow=due, history=history,
                  approved=form.get("approved")=="yes")
    if old.get("contact"):
        for field in ("contact","source_url","contact_date","public_recipient"):
            if field in old:
                result[field] = old[field]
    return result


def active(book):
    return {d:r for d,r in book.items() if r["status"] in STATUS[:2]}


def due_list(book, today):
    return sorted((r["follow"], d) for d,r in active(book).items()
                  if r.get("follow") and r["follow"] <= today and r.get("stage") not in CLOSED)


def outcomes(book):
    """Use resolved results only. Apply learning within the same evidence tier."""
    stats = {s:[0,0] for s in SEGMENTS}
    for r in active(book).values():
        if r.get("stage") in CLOSED:
            pair = stats[r.get("segment","Unassigned")]
            pair[0] += int(r["stage"] == "Won")
            pair[1] += 1
    return stats


def priority(row, evidence, stats):
    tier = {"Company site match":0, "Partial match":1}.get(evidence.get("state"),2)
    wins, n = stats[segment(evidence.get("tags") or row["tags"])]
    feedback = (wins+1)/(n+2) if n >= 5 else 0.5
    if row.get("fit"):
        return (tier, False, -row["score"], -feedback, row["host"])
    return (tier, not row["priority"], -feedback, -row["score"], row["host"])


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

STYLE += """
main{padding-bottom:3rem}nav a:hover,summary:hover{color:#ac5900}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(105px,1fr));gap:8px;margin:16px 0}
.metrics div{background:#10393c;color:white;border-radius:10px;padding:14px 12px;font-size:14px}
.metrics b{display:block;font-size:26px;color:#ffd381}
article:target{border-color:#156c66}button:hover{background:#073839}
address{font-style:normal;padding:10px 0}summary{padding:5px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(270px,100%),1fr));gap:0 15px}
.grid input,.grid select{width:100%}td,th{text-align:left;padding:7px 10px}
table{border-collapse:collapse;width:100%;background:#fff}tr{border-bottom:1px solid #ddd}
"""


def anchor(url, text):
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(text)} ↗</a>'


def site_panel(host, evidence, action, offline):
    if not evidence:
        if offline:
            return '<p class="hint">Live mode can check the company website for public business contacts.</p>'
        return f"""<form method="post" action="{action}">
        <input type="hidden" name="source" value="{esc(host)}">
        <button name="operation" value="research">Check company site &amp; contacts</button></form>"""
    if evidence["state"] == "Excluded":
        return '<p class="note amber">This page does not establish an active distributor. Skip this result.</p>'
    links = " · ".join(anchor(url, urlsplit(url).path or "Home") for url in evidence["pages"])
    if not evidence.get("proof"):
        return f"""<div class="note amber"><b>Manual check needed</b> {links}
        <p>We could not link local retail supply and recurring operations to this business on one page.
        Verify the business directly. A matching Zoho address alone cannot establish fit.</p></div>"""
    links = anchor(evidence["proof"], "Review business evidence")
    contacts = "".join(f'<div>{esc(value)} · {anchor(url,"Check source")}</div>'
                       for value,url in evidence["contacts"].items())
    tags = " · ".join(evidence["tags"])
    return f"""<div class="note"><b>{esc(evidence["state"])}</b> {links}
    <p class="hint">{esc(tags)}</p><b>Public business contacts</b>
    <address>{contacts or "No supported contact found. Check the website manually."}</address>
    <small>Verify the business and channel before saving. A listing does not grant permission to message.</small></div>"""


def choices(values, current):
    return "".join(f'<option{" selected" if v == current else ""}>{esc(v)}</option>' for v in values)


def form_for(host, action, evidence, saved=None, group="Unassigned", *, book=None, mail=None):
    old = saved or {}
    book,mail = book or {},mail or {}
    event = mail.get("records",{}).get(host,{})
    initial = "Replied" if event.get("reply") else "Contacted" if event.get("sent") else "Research"
    name = old.get("name") or next((p[0] for p in PICKS if website(p[1])==host),evidence.get("company",""))
    if group=="Unassigned" and evidence.get("proof"):
        group = segment(evidence.get("tags",[]))
    fit = old.get("status") in STATUS[:2]
    selected = " selected" if fit else ""
    check = " checked" if fit else ""
    pilot = " checked" if old.get("status") == "Qualified" else ""
    approved = " checked" if old.get("approved") else ""
    auto = " checked" if old.get("auto_to") and EMAIL.fullmatch(old.get("contact","")) and old["auto_to"]==fingerprint(old["contact"]) else ""
    channels = choices(evidence.get("contacts",{}),"")
    clear = '<label><input type="checkbox" name="remove_contact" value="yes"> Remove saved contact</label>' if old.get("contact") else ""
    expanded = " open" if proposed_contact(host,evidence,book,mail) else ""
    return f"""<details{expanded}><summary>{"Update review and follow-up" if saved else "Record my independent check"}</summary>
    <form method="post" action="{action}" autocomplete="off">
    <input type="hidden" name="source" value="{esc(host)}">
    <div class="grid">
    <label>Business name <input type="text" name="name" value="{esc(name)}" required maxlength="100"></label>
    <label>Website domain you verified <input type="text" name="domain" value="{esc(host)}" required></label>
    <label>Review outcome<select name="decision" required>
    <option value="">Choose an outcome</option><option value="fit"{selected}>Confirm fit using the checks below</option>
    <option value="no"{" selected" if old.get("status")=="Not a fit" else ""}>Not a fit</option>
    <option value="block">Do not contact (permanent)</option></select></label>
    <label>Customer group<select name="segment">{choices(SEGMENTS,old.get("segment",group))}</select></label></div>
    <p class="hint">Confirm the checks are current. A rejection clears contacts, reminders and tracking for this company.</p>
    <label><input type="checkbox" name="identity" value="yes"{check}> I verified this company operates in the target area in Telangana or Andhra Pradesh.</label>
    <label><input type="checkbox" name="trade" value="yes"{check}> It supplies consumer goods to retailers or kiranas.</label>
    <label><input type="checkbox" name="operations" value="yes"{check}> I confirmed a recurring delivery, stock or collection workflow.</label>
    <label>Problem confirmed by the business<select name="need"><option value="">No problem confirmed yet</option>{choices(NEEDS,old.get('need'))}</select></label>
    <label><input type="checkbox" name="pilot" value="yes"{pilot}> A decision-maker agreed to discuss a pilot.</label>
    <p class="hint">Qualified requires all three checks, a confirmed problem and agreement to discuss a pilot.</p>
    <div class="grid"><label>Sales stage<select name="stage">{choices(STAGES,old.get("stage",initial))}</select></label>
    <label>Next follow-up <input type="date" name="follow" value="{esc(old.get('follow',''))}"></label></div>
    {proposal_field(host,evidence,book,mail)}
    <label>Public contact I checked on the source page<select name="channel">
    <option value="">Keep current contact, if any</option>{channels}</select></label>
    <details><summary>Add a business contact manually</summary>
    <p class="hint">Use only the public business number or role email listed on this website. No private details.</p>
    <div class="grid"><label>Published Indian phone or business email<input type="text" name="manual" maxlength="160"></label>
    <label>Source page on this domain<input type="url" name="manual_url" placeholder="https://company.in/contact" maxlength="500"></label></div></details>{clear}
    <label><input type="checkbox" name="auto_drafts" value="yes"{auto}> I have permission to follow up. Prepare unsent day 3 and 7 drafts in Zoho for this saved business email during sync.</label>
    <p class="hint">Leave unchecked for local previews only. A later date postpones a draft. Mark Do not contact to stop outreach and discard any existing drafts in Zoho.</p>
    <label><input type="checkbox" name="approved" value="yes"{approved}> Include business and progress in the optional Sheets export. Contact details stay local.</label>
    <button>Save my review</button></form></details>"""


def drafts(name, need):
    topics = {
        "Retailer dues": ("outstanding retailer bills","షాపుల బకాయిలు"),
        "Cash and UPI reconciliation": ("cash and UPI matching","నగదు, యూపీఐ లెక్కలు"),
        "Partial deliveries and returns": ("partial deliveries and returns","పాక్షిక డెలివరీలు, రిటర్నులు"),
        "Van stock": ("van stock","వాహనంలోని స్టాక్"),
        "Field sales closeout": ("end-of-day sales totals","రోజు చివరి అమ్మకాల లెక్కలు")
    }
    english, telugu = topics.get(need,("delivery records","డెలివరీ లెక్కలు"))
    brand = esc(name)
    return f"""<details><summary>English and Telugu demo drafts</summary>
    <small>Use only in a permitted conversation. Nothing is sent.</small>
    <p>Hello {brand} team, this is Sharat from Bolcash. Would you like a five-minute walkthrough of {english} using a sample shop?</p>
    <p lang="te">నమస్కారం {brand} టీమ్, నేను బోల్‌క్యాష్ నుంచి శరత్‌ని. ఒక షాపు ఉదాహరణతో {telugu} బోల్‌క్యాష్‌లో ఎలా చూసుకోవచ్చో ఐదు నిమిషాల్లో చూపించనా?</p></details>"""


def fingerprint(address):
    local, domain = address.lower().split("@")
    if domain in {"gmail.com", "googlemail.com"}:
        domain = "gmail.com"
        local = local.split("+")[0].replace(".", "")
    return sha256((local+"@"+domain).encode()).hexdigest()


def checked_prospect(domain, book, state):
    lead = active(book).get(domain)
    if any(related(domain,h) for h in EXCLUDE) or not lead or lead.get("stage","Research") not in {"Research","Contacted"}:
        raise Problem("Select a verified, open prospect in Research or Contacted.")
    email = lead.get("contact","").lower()
    if not EMAIL.fullmatch(email) or website(lead.get("source_url","")) != domain:
        raise Problem("Save a checked business email and its source in the review first.")
    page = CompanyHTML()
    page.parts = [email]
    key = fingerprint(email)
    record = state.get("records",{}).get(domain,{})
    prior_public = (state.get("provider")=="zoho" and email.split("@")[1]==domain
                    and record.get("campaign") and record.get("sent")
                    and lead.get("public_recipient")==record.get("recipient")==key)
    if email not in business_channels(page,domain) and not prior_public:
        raise Problem("A supported company mailbox is required.")
    if key in state.get("blocked",[]):
        raise Problem("Suppressed mailbox.")
    for h, row in book.items():
        if h == domain:
            continue
        other = row.get("contact","")
        if row.get("blocked_email")==key or related(h,domain) or (EMAIL.fullmatch(other) and fingerprint(other)==key):
            raise Problem("Duplicate or suppressed company or email. Review manually.")
    records = state.get("records",{})
    for h, row in records.items():
        if h!=domain and (related(h,domain) or row.get("recipient")==key):
            raise Problem("Related email activity found. Review manually.")
    if any(record.get(k) for k in ("stop","bounce","reply","hold","draft")):
        raise Problem("Existing draft, response, delivery issue or opt-out. Review the mailbox.")
    if state.get("provider")=="zoho" and record.get("sent"):
        if record.get("recipient") != key or any(s not in STAGES[:2] for _,s in lead.get("history",[])):
            raise Problem("Recipient or sales history changed. Check manually.")
    return lead


def eligible(domain, book, state, follow=False):
    lead = checked_prospect(domain,book,state)
    record = state.get("records",{}).get(domain,{})
    key = fingerprint(lead["contact"])
    if not follow and lead.get("public_recipient"):
        raise Problem("This address was confirmed from previous outreach. No repeat introduction.")
    history = [stage for day,stage in lead.get("history",[])]
    if follow and state.get("provider")=="zoho":
        _,due = planned_step(record,lead)
        if due > date.today().isoformat():
            raise Problem("Follow-up due on "+due+".")
    elif follow:
        if (record.get("count")!=1 or not record.get("campaign") or not record.get("confirmed") or record.get("recipient")!=key
                or record.get("follow_reserved") or any(s not in STAGES[:2] for s in history)
                or not lead.get("follow") or not record["last"] < lead["follow"] <= date.today().isoformat()):
            raise Problem("Follow-up needs one matching sent introduction, a due date and no later activity.")
    elif (record.get("sent") or record.get("intro_reserved") or
          lead.get("stage","Research")!="Research" or any(s!="Research" for s in history)):
        raise Problem("Already contacted or reserved. No repeat introduction.")
    return lead


def email_text(lead, follow, *, attach=True):
    # This module also runs as a standalone copy in Windows Task Scheduler.
    PLAY = "https://play.google.com/store/apps/details?id=com.syntaro.aismartcashbook"
    topic = lead.get("need") or {
        "Retailer collections":"retailer balances and cash or UPI payments",
        "Route delivery":"short deliveries and damaged stock",
        "Field sales":"sales visits and end-of-day collections",
    }.get(lead.get("segment"), "orders, stock and retailer dues")
    if follow:
        body = (f"Did you get a chance to watch the five-minute Bolcash video? "
                f"I can show how to track {topic.lower().replace('upi','UPI')} on one route.")
    elif not attach:
        question = {
            "Retailer collections":"When a retailer pays part of a bill by UPI, how do you check the balance?",
            "Route delivery":"If a shop accepts eight of ten boxes, how does the office see the two that came back?",
            "Field sales":"How do you reconcile each salesperson’s cash and UPI collections at day end?",
            "Wholesale":"How do you match repeat orders to each shop’s outstanding bills?",
        }.get(lead.get("segment"),"How does your team track a shop’s balance after a part payment?")
        body = (f"I’m Sharat from Bolcash. {question}\n\n"
                f"Bolcash is a mobile app for distributors. I can show how to manage "
                f"{topic.lower().replace('upi','UPI')} using one sample retailer.")
    else:
        body = (f"I’m Sharat from Bolcash. We built a mobile app for distributors to manage "
                f"{topic.lower().replace('upi','UPI')}.\n\n"
                "A shop orders 10 boxes at ₹100 each, returns two damaged boxes and pays ₹500. "
                "How does your team track the remaining ₹300?\n\n"
                "I’ve attached a five-minute video in Telugu with English instructions showing "
                "how Bolcash records the return, payment and balance.")
    return (f"Hello {plain(lead['name'])} team,\n\n{body}\n\n"
                    f"Download Bolcash on Google Play\n{PLAY}\n\n"
                    "If you’d like a full app demo, please reply with a convenient time. "
                    "If you’d prefer no further emails, just let me know.\n\n"
                    "Best regards,\nSharat\nBolcash\nhttps://www.bolcash.com")


# This code is shared with the standalone Windows Leads runner.
SUBJECTS = {
    3: {"A": "Bolcash demo follow-up | One retailer example",
        "B": "Bolcash demo follow-up | Your team's workflow"},
    7: {"A": "Bolcash demo follow-up | A short walkthrough",
        "B": "Bolcash demo follow-up | Should I close the loop?"},
}


def next_date(sequence):
    first = datetime.fromisoformat(sequence[0]).date()
    if len(sequence) == 1:
        return first + timedelta(days=3)
    return max(first + timedelta(days=7), datetime.fromisoformat(sequence[1]).date()+timedelta(days=4))


def planned_step(row, lead):
    sequence = row.get("sequence", [])
    if len(sequence) == 3:
        raise Problem("Both follow-ups were sent. Sequence complete.")
    if (not row.get("campaign") or len(sequence) not in (1,2) or len(sequence) != row.get("count")
            or sequence[0] != row.get("sent") or sequence[-1] != row.get("last")):
        raise Problem("Check Sent. A single confirmed introduction and matching history are required.")
    step = 3 if len(sequence)==1 else 7
    if str(step) in row.get("reservations",{}) or (step==3 and row.get("follow_reserved")):
        raise Problem("Draft reserved. Check Zoho Drafts and Sent before continuing.")
    due = max(next_date(sequence).isoformat(), lead.get("follow") or "")
    return step, due


def template_stats(state, today):
    # Use seven full local calendar dates for both arms, even for early replies.
    through = min(today, state.get("updated",today)[:10])
    totals = {step:{v:[0,0] for v in SUBJECTS[step]} for step in SUBJECTS}
    for row in state.get("records",{}).values():
        for key, sample in row.get("samples",{}).items():
            if key not in ("3","7") or sample.get("variant") not in ("A","B"):
                continue
            mature = datetime.fromisoformat(sample["day"]).date()+timedelta(days=7)
            if mature.isoformat() <= through:
                pair = totals[int(key)][sample["variant"]]
                pair[1] += 1
                pair[0] += int(sample["positive"] and not any(row.get(k) for k in ("stop","bounce","hold")))
    return totals


def variant_for(domain, step, stats):
    # A stable split, then 80/20 exploration once both variants have evidence.
    bucket = int(sha256(f"{domain}/{step}".encode()).hexdigest()[:8],16) % 100
    a,b = stats[step]["A"],stats[step]["B"]
    rate = lambda pair: (pair[0]+1)/(pair[1]+2)
    cutoff = 50
    if min(a[1],b[1]) >= 5 and rate(a)!=rate(b):
        cutoff = 80 if rate(a)>rate(b) else 20
    return "A" if bucket < cutoff else "B"


def follow_text(lead, step, variant):
    topic = lead.get("need") or {
        "Retailer collections":"retailer dues and cash or UPI payments",
        "Route delivery":"partial deliveries and stock returns",
        "Field sales":"each salesperson’s collections at day end",
    }.get(lead.get("segment"), "orders, stock and retailer dues")
    topic = topic.lower().replace("upi","UPI")
    copy = {
        (3,"A"): f"I can show how Bolcash handles {topic} using one sample shop on a delivery route. Would a short demo with that example help?",
        (3,"B"): f"How does your team handle {topic} today? If there’s a step that takes extra time, I can focus a Bolcash demo on that step.",
        (7,"A"): f"Would you like a short Bolcash walkthrough focused on {topic}? If so, please suggest a time that works for your team.",
        (7,"B"): f"Is improving how you track {topic} a priority right now? If so, I can walk you through Bolcash. Otherwise I’ll close the loop here.",
    }
    end = "This is my last follow-up." if step==7 else "If you’d prefer no more emails, just let me know."
    return (f"Hello {plain(lead['name'])} team,\n\n{copy[step,variant]}\n\n{end}\n\n"
            "Best regards,\nSharat\nBolcash\nhttps://www.bolcash.com")


def follow_queue(book, state, today):
    """Local previews only. Zoho rechecks the live mailbox before any append."""
    stats = template_stats(state,today)
    result = []
    names = {website(p[1]):p[0] for p in PICKS}
    for host,row in state.get("records",{}).items():
        lead = book.get(host,{})
        item = dict(host=host,name=lead.get("name",names.get(host,host)),due="",priority=5)
        if row.get("stop") or lead.get("status")=="Do not contact":
            label = "Do not contact · discard pending drafts"
        elif lead.get("status")=="Not a fit" or lead.get("stage") in CLOSED:
            label = "Closed"
        elif row.get("bounce") or row.get("hold"):
            label = "Check mailbox · sequence paused"
        elif lead.get("stage") in STAGES[3:]:
            label = lead["stage"]+" · sequence paused"
        elif row.get("reply") or lead.get("stage")=="Replied":
            label = row.get("interest","Reply received") + " · review in Zoho"
            item["priority"] = 0 if row.get("interest") else 1
        elif row.get("draft"):
            label = "Existing Zoho draft · check before sending"
            item["priority"] = 3
        elif not row.get("sent"):
            continue
        elif not row.get("sequence") and row.get("count",0)>1:
            label = "Multiple prior emails · check Sent before contacting again"
        elif not lead:
            label = "No reply · verify this business and save its email in the review"
        else:
            try:
                lead = checked_prospect(host,book,state)
                step,due = planned_step(row,lead)
                item.update(step=step,due=due,priority=4)
                label = f"No reply · Day {step} · {due}"
                if lead.get("auto_to")==row.get("recipient"):
                    label += " · Zoho drafts enabled"
                if due <= today:
                    variant = variant_for(host,step,stats)
                    item.update(priority=2,variant=variant,body=follow_text(lead,step,variant),
                                subject=SUBJECTS[step][variant])
            except Problem as exc:
                label = "No reply · "+str(exc)
        item["label"] = label
        result.append(item)
    return sorted(result,key=lambda r:(r["priority"],r["due"],r["host"]))


def previous_prospects(state):
    """Unreviewed campaign domains can be checked manually, never fetched on sync."""
    if state.get("provider")!="zoho":
        return set()
    return {host for host,row in state.get("records",{}).items()
            if row.get("sent") and row.get("campaign") and normalized_domain(host)==host
            and not mail_hold(row) and not any(related(host,h) for h in EXCLUDE)}


def follow_panel(book,state):
    if state.get("provider")!="zoho":
        return ""
    today = date.today().isoformat()
    queue = follow_queue(book,state,today)
    due = sum("body" in item for item in queue)
    interested = sum(item["priority"]==0 for item in queue)
    out = [f'<h2 id="sales">Zoho follow-ups</h2><p><b>{interested} interested · {due} ready for review</b></p>',
           '<p class="hint">Last sync '+esc(state["updated"])+'. Interest is an estimate. Check replies and permission before sending. Only you can send in Zoho.</p>']
    linked = set(book) | previous_prospects(state) | {website(p[1]) for p in PICKS
              if not mail_hold(state["records"].get(website(p[1]),{}))}
    if not queue:
        out.append("<p>No matching conversations yet.</p>")
    for item in queue:
        host = esc(item["host"])
        name = esc(item["name"])
        if item["host"] in linked:
            name = f'<a href="#site-{host}">{name}</a>'
        out.append(f'<div class="note"><b>{name}</b> · {esc(item["label"])}')
        if "body" in item:
            out.append(f'<details><summary>Review day {item["step"]} draft · Template {item["variant"]}</summary>'
                       f'<strong>{esc(item["subject"])}</strong><p style="white-space:pre-wrap">{esc(item["body"])}</p>'
                       f'<code>python -m bots zoho draft {host} --follow-up --create --confirm-permission</code></details>')
        out.append('</div>')
    out.append('<details><summary>Which follow-ups get positive replies?</summary>'
               '<table><tr><th>Template</th><th>Positive</th><th>Sent</th><th>Rate</th></tr>')
    for step,variants in template_stats(state,today).items():
        for key,(positive,n) in variants.items():
            rate = f"{positive/n:.0%}" if n else "—"
            out.append(f'<tr><td>Day {step} · {key}</td><td>{positive}</td><td>{n}</td><td>{rate}</td></tr>')
    out.append('</table><p class="hint">Confirmed sends with a full seven-day observation window. '
               'After five sends per variant, favor the stronger one while continuing to test both.</p></details>')
    return "".join(out)


def mail_state(folder):
    path = folder/"zoho-activity.json"
    if not path.exists():
        path = folder/"gmail-activity.json"
    if not path.exists():
        return {}
    state = json.loads(path.read_text("utf-8"))
    if (not isinstance(state,dict) or not state.get("account") or
            not isinstance(state.get("records"),dict) or not isinstance(state.get("blocked"),list)
            or any(normalized_domain(h)!=h or not h or not isinstance(row,dict)
                   for h,row in state["records"].items())):
        raise Problem("Invalid mail activity. Check the local file before continuing.")
    return state


def mail_label(row):
    labels = {"sent":"First sent","last":"Last sent","reply":"Replied","bounce":"Delivery issue",
              "hold":"Check inbox","stop":"Do not contact","draft":"Existing draft"}
    parts = [label+" "+str(row[k]) for k,label in labels.items()
             if row.get(k) and not (k=="last" and row["last"]==row.get("sent"))]
    if (not row.get("draft") and ((row.get("intro_reserved") and not row.get("sent"))
                                  or (row.get("follow_reserved") and row.get("count",0)<2))):
        parts.append("Draft reserved. Check drafts before proceeding.")
    return " / ".join(parts)


def mail_hold(row):
    return any(row.get(k) for k in ("stop","bounce","hold"))


def mail_view(book, state):
    # Overlay activity without silently changing qualification, history or Sheets approvals.
    result = {}
    for domain, original in book.items():
        item = result[domain] = dict(original)
        row = state.get("records",{}).get(domain,{})
        if not row or item["status"] not in STATUS[:2]:
            continue
        if row.get("stop"):
            item.update(status="Do not contact",follow="",approved=False)
            continue
        if item.get("stage","Research") in STAGES[:2]:
            if row.get("reply"):
                item.update(stage="Replied",follow="")
            elif row.get("sent"):
                item["stage"] = "Contacted"
        if mail_hold(row) or row.get("draft") or (row.get("follow_reserved") and
                (len(row.get("sequence",[]))!=2 or "7" in row.get("reservations",{}))):
            item["follow"] = ""
    return result


def mail_panel(state):
    if not state:
        return ""
    names = {website(p[1]):p[0] for p in PICKS}
    rows = state["records"]
    provider = "Zoho Mail" if state.get("provider")=="zoho" else "Gmail"
    out = [f'<h2 id="mail">{provider} activity</h2><p class="hint">Last successful sync '+
           esc(state["updated"])+'. Sent dates use this PC’s time zone. Check held conversations in your mailbox.</p>']
    for domain, row in sorted(rows.items()):
        label = mail_label(row)
        if label:
            out.append('<p class="note'+(' amber' if mail_hold(row) else '')+'"><b>'+
                       esc(names.get(domain,domain))+'</b> &nbsp; '+esc(label)+'</p>')
    if not rows:
        out.append("<p>No matching email activity.</p>")
    return "".join(out)


def dashboard(book, stats):
    current = active(book)
    today = date.today().isoformat()
    due = due_list(book,today)
    counts = {s:sum(r.get("stage","Research")==s for r in current.values()) for s in STAGES}
    won = counts["Won"]
    closed = won+counts["Lost"]
    metrics = {"Due now":len(due), **counts}
    cards = "".join(f"<div><b>{n}</b>{key}</div>" for key,n in metrics.items())
    rate = f"{won/closed:.0%}" if closed else "—"
    out = [f'<div class="metrics">{cards}</div><p>Win rate among closed deals <b>{rate}</b> · {closed} closed</p>',
           '<h2 id="due">Manual follow-ups</h2>']
    milestones = ("Demo booked","Demo completed","Installed","Pilot active","Won")
    reached = [set(step for _,step in r.get("history",[])) | {r.get("stage")} for r in current.values()]
    out.insert(1,'<p>Milestones recorded across open and closed deals · '+
               " · ".join(f"{step} <b>{sum(step in stages for stages in reached)}</b>" for step in milestones)+'</p>')
    if not due:
        out.append("<p>No manual reminders due today.</p>")
    for when, domain in due:
        r = current[domain]
        state = "Overdue" if when < today else "Today"
        out.append(f'<p class="note amber">{state} · {when} · <a href="#site-{esc(domain)}">{esc(r["name"])}</a> · {esc(r["stage"])}</p>')
    out.append('<details><summary>What is converting?</summary><table><tr><th>Group</th><th>Won</th><th>Lost</th><th>Win rate</th></tr>')
    for group, (wins,n) in stats.items():
        rate = f"{wins/n:.0%}" if n else "—"
        out.append(f'<tr><td>{group}</td><td>{wins}</td><td>{n-wins}</td><td>{rate}</td></tr>')
    out.append('</table><p>After five closed decisions in a group, its win rate with one extra win and one extra loss helps order similar prospects within the same evidence tier.</p></details>')
    return "".join(out)


def intro_token(host, lead, mail):
    # Bind approval to this mailbox, recipient, source and exact introduction.
    fields = [host, mail.get("account"), lead["contact"], lead["source_url"],
              lead["contact_date"], email_text(lead,False,attach=False)]
    return sha256(json.dumps(fields).encode()).hexdigest()


def confirm_intro(host, book, mail, ev, token):
    if mail.get("provider")!="zoho" or mail.get("records",{}).get(host):
        raise Problem("Check Zoho activity before preparing an introduction.")
    lead = eligible(host,book,mail)
    if (not token or token != intro_token(host,lead,mail) or
            ev.get("state")!="Company site match" or website(ev.get("proof"))!=host
            or ev["proof"] not in ev["pages"] or lead["source_url"] not in ev["pages"]
            or ev["contacts"].get(lead["contact"]) != lead["source_url"]):
        raise Problem("Check the current company evidence, email and source before queuing this draft.")
    return dict(lead, intro_key=token, intro_proof=ev["proof"], intro_date=date.today().isoformat())


def intro_panel(host, book, mail, ev, action):
    lead = book[host]
    base = (f'<form method="post" action="{action}">'
            f'<input type="hidden" name="source" value="{esc(host)}">')
    if lead.get("intro_key"):
        return (base+'<p>Queued for Zoho sync through the day after approval. Editing the review clears approval.</p>'
                '<button name="operation" value="cancel_intro">Cancel queued introduction</button></form>')
    if mail.get("provider")!="zoho" or not EMAIL.fullmatch(lead.get("contact","")):
        return ""
    try:
        token = intro_token(host,lead,mail)
        confirm_intro(host,book,mail,ev,token)
    except Problem:
        return '<p class="hint">Check the site and email source in live mode and review Zoho history before queuing.</p>'
    return (base+'<h3>First email · Zoho draft only</h3>'
            f'<p>To {esc(lead["contact"])} · {anchor(lead["source_url"],"Check source")}</p>'
            f'<p style="white-space:pre-wrap">{esc(email_text(lead,False,attach=False))}</p>'
            '<p class="hint">This version has no attachment. Review it in Zoho Drafts before sending.</p>'
            f'<label><input type="checkbox" required name="permission" value="{token}"> '
            'I have permission to contact this recipient and have checked Zoho Sent.</label>'
            '<button name="operation" value="queue_intro">Queue one Zoho introduction</button></form>')


def render(rows,count,theme,book,action,err="",offline=False,evidence=None,mail=None,report=""):
    mail = mail or {}
    saved_book = book
    sales = follow_panel(book,mail)
    book = mail_view(book,mail)
    events = mail.get("records",{})
    if evidence is None:
        evidence = {r["host"]: r["evidence"] for r in rows if "evidence" in r}
    def review_form(host,ev,saved=None,group="Unassigned"):
        return form_for(host,action,ev,saved,group,book=saved_book,mail=mail)
    known = {website(p[1]) for p in PICKS}
    picks = [p for p in PICKS if website(p[1]) not in book and not mail_hold(events.get(website(p[1]),{}))]
    run_count = len(rows)
    if report:
        picks = []
        known_channels = known_contacts(saved_book,mail)
        hidden = {r["host"] for r in rows if r["host"] not in book and (
            any(related(r["host"],h) for h in set(events)|set(book))
            or known_channels.intersection(contact_keys(r["evidence"]["contacts"])))}
        evidence = {h:e for h,e in evidence.items() if h not in hidden}
        rows = [r for r in rows if r["host"] not in hidden]
    stats = outcomes(book)
    new = [r for r in rows if r["host"] not in book and r["host"] not in known
           and not any(related(r["host"],h) for h in events)
           and evidence.get(r["host"],{}).get("state") != "Excluded"]
    new.sort(key=lambda r: priority(r,evidence.get(r["host"],{}),stats))
    matches = [r for r in new if evidence.get(r["host"],{}).get("proof")]
    pending = [r for r in new if not evidence.get(r["host"],{}).get("proof")]
    ready = sum(v["status"]=="Qualified" for v in book.values())
    target = "sales" if mail.get("provider")=="zoho" else "due"
    mode = "Offline" if offline else "No Brave search" if theme=="Customer verification" else f"{count} search results checked"
    out = [f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Bolcash | Distributor sales</title><style>{STYLE}</style><body>
    <header><div><strong>BOLCASH &nbsp; / &nbsp; CUSTOMER ACQUISITION</strong>
    <h1>Distributor sales review</h1>{esc(theme)} &nbsp; · &nbsp; {date.today().isoformat()} &nbsp; · &nbsp; {mode}</div></header>
    <main><nav><a href="#{target}">Follow-ups</a><a href="#live">Site matches · {len(matches)}</a><a href="#manual">Manual checks · {len(pending)}</a>
    <a href="#start">Starting list · {len(picks)}</a><a href="#saved">Reviewed · {len(book)}</a>
    <a href="#qualified">Qualified · {ready}</a><a href="#finish">Finish</a></nav>"""]
    if err:
        out.append('<p class="note amber">'+esc(err)+'</p>')
    if report:
        out.append(f'<details><summary>Daily report · {run_count} prospects at run time · target 10–20</summary>'
                   f'<p style="white-space:pre-wrap">{esc(report)}</p></details>')
    new_hosts = {r["host"] for r in new}
    verification = {h:e for h,e in evidence.items() if not report or h not in new_hosts}
    out.append(verification_panel(verification,saved_book,mail,theme=="Customer verification"))
    out.append(sales)
    out.append(dashboard(book,stats))
    out.append(mail_panel(mail))
    out.append("""<h2 id="live">Distributor sites to verify</h2>
    <details><summary>How priority works</summary>Search matches need a selected city, distribution and consumer goods.
    We check up to 60 new sites. One live page must show the business identity, local retail supply and recurring operations.
    Fit starts at 50. Dues or returns add 15, delivery routes and field sales add 10 each, a public email adds 10 and a phone adds 5. Scores measure evidence only.
    Confirm each business and its needs yourself. No messages are sent.</details>""")
    if not matches:
        summary = "No new sites currently meet the evidence and public contact checks."
        if theme=="Customer verification":
            summary = "Checking existing businesses only. No discovery searches requested."
        out.append("<p>"+("Offline review. No websites requested." if offline else summary)+"</p>")
    for r in matches:
        host = r["host"]
        ev = evidence.get(host,{})
        chips = "".join(f'<span class="tag">{esc(tag)}</span>' for tag in r["tags"])
        out.append(f"""<article id="site-{esc(host)}"><span class="tag amber">{"Company fit" if r.get("fit") else "Search match"} · {r['score']}/100</span><h3>{esc(r['title'])}</h3>
        {anchor(r["url"],host)}<p>{esc(r["description"])}</p>{chips}
        {site_panel(host,ev,action,offline)}
        <div class="question"><b>Ask</b> &nbsp; {esc(r['question'])}</div>
        {review_form(host,ev,group=segment(ev.get("tags") or r["tags"]))}</article>""")
    out.append(f'<h2 id="manual">Manual checks · {len(pending)}</h2>')
    if pending:
        out.append('<p class="hint">These are unverified links. Check the site owner before recording a business.</p>')
    for row in pending:
        host = row["host"]
        ev = evidence.get(host,{})
        out.append(f"""<article id="site-{esc(host)}"><h3>{anchor(row["url"], host)}</h3>
        {site_panel(host,ev,action,offline)}
        {review_form(host,ev,group=segment(row["tags"]))}</article>""")
    out.append('<h2 id="start">Starting companies</h2><p class="hint">Separate from the daily search. Confirm current details before saving.</p>')
    for name,link,summary,question,demo in picks:
        host = website(link)
        ev = evidence.get(host,{})
        event = events.get(host,{})
        if mail_hold(event):
            continue
        out.append(f"""<article id="site-{esc(host)}"><h3>{esc(name)}</h3>
        <b>{esc(mail_label(event))}</b>
        {anchor(link,host)}<p>{esc(summary)}</p>{site_panel(host,ev,action,offline)}
        <div class="question"><b>Ask</b> &nbsp; {esc(question)}</div><p>{esc(demo)}</p>
        {review_form(host,ev,group=segment(ev.get("tags",[])))}</article>""")
    if report:
        out.append('<p>Use the offline review for the separate starting list.</p>')
    for host in sorted(previous_prospects(mail)-(set() if report else known)-set(book)):
        out.append(f'<article id="site-{esc(host)}"><h3>{esc(host)}</h3>'
                   '<p>Found in Sent. Verify the business and published address independently.</p>'
                   +'<p>'+esc(mail_label(events[host]))+'</p>'
                   +site_panel(host,evidence.get(host,{}),action,offline)
                   +review_form(host,evidence.get(host,{}))+'</article>')
    out.append('<h2 id="saved">My reviews</h2><div id="qualified"></div>')
    if not book:
        out.append("<p>No reviews saved yet.</p>")
    for host,r in sorted(book.items(),key=lambda pair:(STATUS.index(pair[1]["status"]),pair[1].get("follow") or "9999",pair[0])):
        ev = evidence.get(host,{})
        out.append(f'<article id="site-{esc(host)}"><span class="tag">{esc(r["status"])}</span> <small>{esc(r["checked"])}</small><h3>{esc(r["name"])}</h3>')
        if r["status"] in STATUS[:2]:
            stage = r.get("stage","Research")
            out.append(f'<p>{anchor("https://"+host+"/",host)} · <b>{stage}</b> · {esc(r["need"])}</p>')
            if r.get("follow"):
                out.append(f'<p>Next follow-up · {esc(r["follow"])}</p>')
            if r.get("contact"):
                out.append(f'<p>{esc(r["contact"])} · {anchor(r["source_url"],"Source")} · checked {esc(r["contact_date"])}</p>')
            event = events.get(host,{})
            if event:
                out.append("<p>"+esc(mail_label(event))+"</p>")
            if stage not in CLOSED and not mail_hold(event):
                out.append(site_panel(host,ev,action,offline))
                follow = bool(event.get("sent"))
                if follow and mail.get("provider")=="zoho":
                    out.append('<p><a href="#sales">Review Zoho follow-ups</a></p>')
                else:
                    try:
                        eligible(host,book,mail,follow)
                    except Problem:
                        pass
                    else:
                        kind = "Follow-up" if follow else "Manual video introduction"
                        option = " --follow-up" if follow else ""
                        out.append(f'<details><summary>{kind} email preview</summary>'
                                   f'<p style="white-space:pre-wrap">{esc(email_text(r,follow))}</p>'
                                   f'<small>Local preview only. Check eligibility in PowerShell.</small>'
                                   f'<p><code>python -m bots zoho draft {esc(host)}{option}</code></p></details>')
                if stage=="Research" and not event:
                    out.append(intro_panel(host,saved_book,mail,ev,action))
                    out.append(drafts(r["name"], r["need"]))
            if r.get("history"):
                out.append('<details><summary>Stage history</summary>'+ "".join(
                    f'<p>{esc(day)} · {esc(step)}</p>' for day,step in r["history"])+'</details>')
        else:
            out.append(f'<p>{esc(host)}</p>')
        if r["status"] != "Do not contact" and not events.get(host,{}).get("stop"):
            out.append(review_form(host,ev,r))
        out.append("</article>")
    out.append(f"""<footer id="finish"><form method="post" action="{action}close"><button>Finish review</button></form>
    <p class="hint">Reviews and any connected mail activity stay on this computer. This session expires after four hours.</p></footer></main></body></html>""")
    return "".join(out)


def save_channel(domain, decision, form, evidence):
    if decision["status"] not in STATUS[:2]:
        return
    if form.get("remove_contact") == "yes":
        for field in ("contact", "source_url", "contact_date", "public_recipient"):
            decision.pop(field, None)
        return
    manual = form.get("manual","").strip()
    channel = form.get("channel")
    if manual:
        entry = form.get("manual_url","").strip()
        if channel or website(entry) != domain or "?" in entry or "#" in entry:
            raise Problem("Provide one business contact and a matching HTTPS page without tracking parameters.")
        if not (EMAIL.fullmatch(manual) or PHONE.fullmatch(manual)):
            raise Problem("Enter a published business email or Indian phone number.")
        page = CompanyHTML()
        page.parts = ["Contact: "+manual]
        channel = next(business_channels(page,domain),None)
        if not channel:
            raise Problem("Use a role address on the business domain or an Indian business line.")
    elif channel:
        entry = evidence.get("contacts",{}).get(channel)
        if not entry or website(entry) != domain:
            raise Problem("Check this contact on the company site first.")
    else:
        return
    decision.pop("public_recipient",None)
    decision.update(contact=channel, source_url=entry, contact_date=date.today().isoformat())


def approve_drafts(decision, form, old):
    decision.pop("auto_to",None)
    if form.get("auto_drafts")!="yes" or decision.get("status") not in STATUS[:2] or decision.get("stage") not in STAGES[:2]:
        return
    address = decision.get("contact","")
    if not EMAIL.fullmatch(address):
        raise Problem("Save a verified business email or uncheck automatic Zoho drafts.")
    key = fingerprint(address)
    if old.get("auto_to") and old["auto_to"] != key:
        raise Problem("Uncheck automatic drafts before changing the address. Confirm permission for the new email separately.")
    decision["auto_to"] = key


def server_for(folder,rows,count,theme,err="",offline=False,checks=None,report=""):
    path=folder/"reviews.json"
    lock=threading.Lock()
    book=read_book(path)
    evidence = {r["host"]: r["evidence"] for r in rows if "evidence" in r}
    if checks and not offline:
        evidence.update(checks)
    allowed=set(book)|{r["host"] for r in rows}|{website(p[1]) for p in PICKS}
    candidates = {row["host"]:row for row in rows}
    sites = {domain: "https://"+domain+"/" for domain in book}
    sites.update({r["host"]:r["url"] for r in rows})
    sites.update({website(p[1]):p[1] for p in PICKS})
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
                page=render(rows,count,theme,book,route,err,offline,evidence,mail_state(folder),report)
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
                form={k:v[0] for k,v in parse_qs(self.rfile.read(n).decode(),max_num_fields=24).items()}
                with lock, pipeline_lock(folder):
                    if read_book(path)!=book:
                        raise Problem("Another review window changed the file. Reopen this review before saving.")
                    source = form.get("source", "")
                    mail = mail_state(folder)
                    event = mail.get("records",{}).get(source,{})
                    op = form.get("operation")
                    if op in ("queue_intro","cancel_intro"):
                        if source not in book:
                            raise Problem("Save an independent review first.")
                        if op=="queue_intro":
                            if offline or book[source].get("intro_key"):
                                raise Problem("Use a live review and check existing approvals.")
                            item=confirm_intro(source,book,mail,evidence.get(source,{}),form.get("permission"))
                        else:
                            item={k:v for k,v in book[source].items() if not k.startswith("intro_")}
                        write(path,json.dumps({**book,source:item},indent=2,ensure_ascii=False).encode("utf-8"))
                        book[source]=item
                        return self.answer(303,location=route+"#site-"+source)
                    if event.get("stop") and form.get("decision")!="block":
                        raise Problem("Email opt-out. Do not contact this company.")
                    if form.get("operation") == "research":
                        if (offline or source not in (allowed | previous_prospects(mail))
                                or mail_hold(event) or book.get(source, {}).get("status") in STATUS[2:]):
                            raise Problem("Site checks require an active prospect in live mode.")
                        if source not in evidence:
                            evidence[source] = inspect_row(candidates[source]) if source in candidates else inspect_site(
                                sites.get(source,"https://"+source+"/"),cities=MARKETS["both"],
                                recipient=prior_recipient(mail,source))
                        if evidence[source].get("state") == "Excluded":
                            return self.answer(303, location=route+"#manual")
                        return self.answer(303, location=route+"#site-"+source)
                    domain,decision=decide(form,allowed | previous_prospects(mail),book)
                    if (decision["status"] in STATUS[:2] and
                            evidence.get(domain,{}).get("state") == "Excluded"):
                        raise Problem("Excluded page. Verify the distributor on its own website.")
                    accept_contact(domain,decision,form,evidence.get(domain,{}),book,mail)
                    stage = decision.get("stage")
                    if stage in STAGES[:3] and event.get("sent") and decision["status"] in STATUS[:2]:
                        if stage=="Replied" and not event.get("reply"):
                            event = dict(event,reply=decision["checked"])
                        target = "Replied" if event.get("reply") else "Contacted"
                        decision["stage"] = target
                        if target != book.get(domain,{}).get("stage"):
                            history = list(book.get(domain,{}).get("history",[]))
                            if not any(h[1]=="Contacted" for h in history):
                                history.append([event["sent"],"Contacted"])
                            if target=="Replied":
                                history.append([event["reply"],target])
                            decision["history"] = history
                    approve_drafts(decision,form,book.get(domain,{}))
                    updated=dict(book)
                    updated[domain]=decision
                    write(path,json.dumps(updated,indent=2,ensure_ascii=False).encode("utf-8"))
                    book.update(updated)
                self.answer(303,location=route+"#site-"+domain)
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
    parser.add_argument("--region", choices=tuple(MARKETS), help="Rotate cities within your search budget. Save with --install.")
    parser.add_argument("--queries", type=int, choices=range(1, len(THEMES)+1),
                        help="Brave searches per run (default 1). Save for the existing task with --install.")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--verify",action="store_true",help="Check existing companies against public sites and cached Zoho history without Brave")
    mode.add_argument("--offline",action="store_true",help="Review starting companies and past checks without a search")
    mode.add_argument("--install",action="store_true",help="After a successful search back up and replace the original runner")
    mode.add_argument("--refresh-runner",action="store_true",help="Upgrade a known installed review without a Brave search")
    mode.add_argument("--restore",action="store_true",help="Restore the backed-up runner without using Brave")


def main(args=None):
    if args is None:
        parser = argparse.ArgumentParser(description=__doc__)
        add_options(parser)
        args = parser.parse_args()
    if (args.install or args.restore or getattr(args,"refresh_runner",False)) and os.name != "nt":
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
        if getattr(args,"refresh_runner",False):
            if target.is_symlink() or not target.is_file() or signature(target.read_bytes()) == ORIGINAL:
                raise Problem("No installed qualification runner. Use --install for the initial upgrade.")
            console(change_runner(folder))
            return 0
        if args.restore:
            console(change_runner(folder,True))
            return 0
        if args.install and not (folder / "brave.dpapi").is_file():
            raise Problem("The daily task needs the Windows-protected Brave key. No changes made.")
        budget = folder/"search-budget.txt"
        limit = args.queries
        if limit is None:
            limit = int(budget.read_text("ascii")) if budget.exists() and not args.offline else 1
        if not 1 <= limit <= len(THEMES):
            raise Problem("Invalid search budget. Use --queries 1.")
        region_file = folder/"search-region.txt"
        region = args.region or (region_file.read_text("ascii").strip() if region_file.exists() else "hyderabad")
        if region not in MARKETS:
            raise Problem("Invalid region. Choose --region hyderabad, telangana, andhra or both.")
        topics = topics_for(region, limit, date.today())
        theme = topics[0][0] if limit == 1 else f"Up to {limit} searches • "+", ".join(dict.fromkeys(t[0].split(" / ")[0] for t in topics))
        book = read_book(folder/"reviews.json")
        rows,count,err,report=[],0,"",""
        verifying = getattr(args,"verify",False)
        if verifying:
            theme = "Customer verification"
        elif not args.offline:
            try:
                rows,count,err=live(folder,[t[1] for t in topics])
            except Problem as error:
                err=str(error)
            except ImportError:
                err="Install httpx and pywin32 in the Python environment used by the original Leads task."
            except Exception as error:
                err="Check your Windows login, saved key and connection ("+type(error).__name__+")."
            rows,report=discovery_run(folder,rows,count,theme,err)
            console(f"Daily report saved at {folder/'daily-report.txt'} | {len(rows)} prospects")
        checks = {} if args.offline else verify_customers(book,mail_state(folder))
        if checks or verifying:
            console(f"Checked {len(checks)} existing company sites. Review any suggested contacts before saving.")
        server,url,finished=server_for(folder,rows,count,theme,err,args.offline,checks,report)
        with server:
            console("Review on this PC only: "+url)
            if not webbrowser.open_new_tab(url):
                raise Problem("Cannot open the default browser. Check your browser and retry.")
            if args.install and not err:
                try:
                    console(change_runner(folder))
                    if args.region:
                        write(region_file, region.encode("ascii"))
                    if args.queries is not None:
                        write(budget, str(limit).encode("ascii"))
                    console(f"Scheduled search budget per run: {limit}")
                except Problem as issue:
                    err = str(issue)
            if err:
                status("FIX - "+err+(" Upgrade skipped." if args.install else ""))
            else:
                status("OK - "+("Offline review" if args.offline else "Distributor qualification search")+" opened. Click Finish review to exit.")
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
