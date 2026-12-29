"""Compare each company with its most recent successful observation."""
import json


def competitors(s, db):
    latest = {item["name"]: item for item in db.previous("competitors") or []
              if item["status"] != "unavailable"}
    missing = {c.name for c in s.competitors} - latest.keys()
    if missing:
        for row in db.db.execute("SELECT payload FROM reports ORDER BY id DESC"):
            for old in json.loads(row[0])["bots"].get("competitors", []):
                if old["name"] in missing and old["status"] != "unavailable":
                    latest[old["name"]] = old
                    missing.remove(old["name"])
            if not missing:
                break
    for c in s.competitors:
        old = latest.get(c.name)
        state = "baseline" if not old else "changed" if old["observation"] != c.observation else "unchanged"
        latest[c.name] = dict(name=c.name, source=str(c.source), observation=c.observation,
                              previous=old["observation"] if state == "changed" else None,
                              status=state, as_of=s.as_of.isoformat())
    return list(latest.values())
