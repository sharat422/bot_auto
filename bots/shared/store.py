"""Local review history. Stores results and approved lessons, never raw snapshots."""
import json
import sqlite3
import hashlib
from pathlib import Path


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS reports(
          id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE, stamp TEXT, payload TEXT);
        CREATE TABLE IF NOT EXISTS lessons(
          id INTEGER PRIMARY KEY, agent TEXT, topic TEXT, body TEXT, evidence TEXT,
          state TEXT DEFAULT 'pending', created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS history(
          id INTEGER PRIMARY KEY, lesson INTEGER, decision TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS suppressions(alias TEXT PRIMARY KEY);
        """)

    def propose(self,agent,topic,body,evidence):
        if not all(0<len(s.strip())<=1200 for s in (agent,topic,body,evidence)):
            raise ValueError('Provide a scoped topic, correction and evidence')
        with self.db:
            return self.db.execute('INSERT INTO lessons(agent,topic,body,evidence) VALUES(?,?,?,?)',
                                   (agent,topic.strip().casefold(),body.strip(),evidence)).lastrowid

    def decide(self,key,state):
        if state not in ['approved','rejected','revoked']:
            raise ValueError('Invalid decision')
        before='approved' if state=='revoked' else 'pending'
        with self.db:
            if not self.db.execute('UPDATE lessons SET state=? WHERE id=? AND state=?',
                                   (state,key,before)).rowcount:
                raise ValueError('No matching lesson in that state')
            self.db.execute('INSERT INTO history(lesson,decision) VALUES(?,?)',(key,state))

    def recall(self,agent,topic):
        row=self.db.execute("""SELECT id,body,evidence FROM lessons
            WHERE agent=? AND topic=? AND state='approved' ORDER BY id DESC LIMIT 1""",
                            (agent,topic.strip().casefold())).fetchone()
        return dict(row) if row else None

    def lessons(self):
        return [dict(r) for r in self.db.execute('SELECT * FROM lessons ORDER BY id DESC')]

    def latest(self):
        row=self.db.execute('SELECT payload FROM reports ORDER BY id DESC LIMIT 1').fetchone()
        return json.loads(row[0]) if row else {}

    def remember(self,report):
        data=json.dumps(report,sort_keys=True,ensure_ascii=False)
        fingerprint=hashlib.sha256(data.encode()).hexdigest()
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO reports(fingerprint,stamp,payload) VALUES(?,?,?)',
                            (fingerprint,report['as_of'],data))

    def suppress(self,alias):
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO suppressions VALUES(?)',(alias.casefold(),))

    def blocked(self,alias):
        return bool(self.db.execute('SELECT 1 FROM suppressions WHERE alias=?',(alias.casefold(),)).fetchone())

    def previous(self,agent):
        for row in self.db.execute('SELECT payload FROM reports ORDER BY id DESC'):
            result=json.loads(row[0])['bots']
            if agent in result:
                return result[agent]
        return None
