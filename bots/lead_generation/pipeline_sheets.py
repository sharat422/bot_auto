"""Explicit one-way export. No Google connection unless --sync is supplied."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re

from .qualified import Problem, active, read_book, mail_state, mail_view

HEADERS = ["business", "domain", "segment", "status", "need", "stage", "follow_up", "reviewed"]
TAB = "BolcashPipeline"
MARKER = "Bolcash managed snapshot v1"


def snapshot(book):
    rows = [HEADERS]
    for domain, item in sorted(active(book).items()):
        if item.get("approved") is True:
            rows.append([item["name"], domain, item["segment"], item["status"],
                         item["need"], item["stage"], item.get("follow",""), item["checked"]])
    return rows


def stamp(rows):
    return [MARKER, hashlib.sha256(json.dumps(rows,ensure_ascii=True).encode()).hexdigest()]


def sync(client, sheet, token, rows):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+",sheet):
        raise Problem("Set BOLCASH_PIPELINE_SHEET_ID to the separate spreadsheet ID.")
    base = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet}/values/{TAB}!"
    headers = {"Authorization":"Bearer "+token}
    response = client.get(base+"A:H", params={"valueRenderOption":"FORMULA"},headers=headers)
    response.raise_for_status()
    old = response.json().get("values",[])
    if old and (old[0] != stamp(old[1:]) or old[1:2] != [HEADERS]):
        raise Problem("The export range contains manual changes or unrelated data. No write attempted.")
    data = [stamp(rows), *rows]
    if old == data:
        return "Already up to date."
    # A single write removes stale approvals from this managed snapshot too.
    data.extend([[""]*8 for _ in range(len(old)-len(data))])
    reply = client.put(base+f"A1:H{len(data)}", params={"valueInputOption":"RAW"},
                       headers=headers,json={"values":data})
    reply.raise_for_status()
    return f"Updated {len(rows)-1} approved companies."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync",action="store_true",help="Replace the separate managed snapshot")
    args = parser.parse_args()
    try:
        root = Path(os.environ.get("LOCALAPPDATA",str(Path.home()/".local"/"share")))/"Bolcash"
        path = root/"Leads"/"reviews.json"
        if not path.is_file():
            raise Problem("No review file found. Save a local review first.")
        rows = snapshot(mail_view(read_book(path), mail_state(path.parent)))
        if not args.sync:
            print(f"Preview only. {len(rows)-1} approved companies. No network access.")
            return 0
        sheet = os.getenv("BOLCASH_PIPELINE_SHEET_ID","")
        if not sheet or sheet == os.getenv("BOLCASH_SHEET_ID"):
            raise Problem("Choose a separate spreadsheet with an empty BolcashPipeline tab.")
        import httpx
        from google.oauth2.service_account import Credentials
        from google.auth.transport.requests import Request
        credentials = Credentials.from_service_account_file(
            str(root/"google_credentials.json"), scopes=["https://www.googleapis.com/auth/spreadsheets"])
        credentials.refresh(Request())
        with httpx.Client(timeout=20,trust_env=False,follow_redirects=False) as client:
            print(sync(client,sheet,credentials.token,rows))
        return 0
    except Problem as exc:
        print(str(exc))
    except ImportError:
        print("Install google-auth and requests in this Python environment.")
    except Exception as exc:
        print("Sync unavailable. Check credentials, separate sheet, tab, permissions and network.",
              type(exc).__name__, getattr(getattr(exc,"response",None),"status_code",""))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
