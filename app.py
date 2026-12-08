"""Local, no-login analyst dashboard for Team 12's HW6 prototype.

Run: python app.py
All write actions are local and go to runtime/decisions.sqlite3.
No external API calls or real city systems are involved.
"""
from __future__ import annotations

from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import threading
import uuid
from urllib.parse import parse_qs, urlparse

from matching import RoadMatcher, Settings

ROOT=Path(__file__).resolve().parent
DB_PATH=ROOT / "runtime" / "decisions.sqlite3"
PAGE_PATH=ROOT / "static" / "index.html"
EXAMPLES=[
 {"id":"R0505848", "label":"Typical  -  open ticket", "description":"Same pavement issue as an open earlier report. Expected: duplicate candidate."},
 {"id":"R0557638", "label":"Hard  -  after closure", "description":"Same sidewalk issue after an earlier closure. Expected: return candidate."},
 {"id":"R0499041", "label":"Failure  -  two different defects", "description":"Pothole versus sunken manhole at one stop. A false positive from the rule; analyst rejects it."},
]
PENDING: dict[str,dict]={}
PENDING_LOCK=threading.Lock()


def init_db():
    DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(DB_PATH)) as c:
        c.execute('''CREATE TABLE IF NOT EXISTS decisions (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            new_report_id TEXT NOT NULL,
            old_report_id TEXT NOT NULL,
            candidate_type TEXT NOT NULL,
            decision TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            comment TEXT NOT NULL,
            decided_at TEXT NOT NULL
        )''')


def record_decision(candidate:dict,decision:str,reviewer:str,comment:str)->dict:
    if decision not in ("approve","reject","needs_review"):
        raise ValueError("Decision must be approve, reject or needs_review")
    if not reviewer.strip():
        raise ValueError("Reviewer name is required")
    if decision == "reject" and not comment.strip():
        raise ValueError("Please explain why the suggested link is rejected")
    stamp=datetime.now().astimezone().isoformat(timespec="seconds")
    item={
        "new_report_id":candidate["new_report_id"],
        "old_report_id":candidate["old_report_id"],
        "candidate_type":candidate["match_type"],
        "decision":decision,
        "reviewer":reviewer.strip()[:80],
        "comment":comment.strip()[:1000],
        "decided_at":stamp,
    }
    with closing(sqlite3.connect(DB_PATH)) as c:
        c.execute('''INSERT INTO decisions
          (new_report_id,old_report_id,candidate_type,decision,reviewer,comment,decided_at)
          VALUES (:new_report_id,:old_report_id,:candidate_type,:decision,:reviewer,:comment,:decided_at)''',item)
        c.commit()
    return item


def history(limit=40)->list[dict]:
    with closing(sqlite3.connect(DB_PATH)) as c:
        c.row_factory=sqlite3.Row
        rows=c.execute("SELECT * FROM decisions ORDER BY event_id DESC LIMIT ?",(min(max(limit,1),250),)).fetchall()
    return [dict(x) for x in rows]


class Handler(BaseHTTPRequestHandler):
    matcher: RoadMatcher

    def reply(self,status:int,payload:dict | list):
        body=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self)->dict:
        size=int(self.headers.get("Content-Length","0"))
        if size<1 or size>25000:
            raise ValueError("Expected JSON body below 25 KB")
        data=json.loads(self.rfile.read(size).decode("utf-8"))
        if not isinstance(data,dict):
            raise ValueError("Expected JSON object")
        return data

    def do_GET(self):
        url=urlparse(self.path)
        try:
            if url.path in ("/","/index.html"):
                body=PAGE_PATH.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type","text/html; charset=utf-8")
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif url.path=="/api/examples":
                self.reply(200,EXAMPLES)
            elif url.path=="/api/status":
                self.reply(200,{"status":"ready","reports_loaded":len(self.matcher.reports),
                                "matching":"HW4 strict, no ML model or API",
                                "settings":self.matcher.settings.__dict__})
            elif url.path=="/api/example":
                rid=parse_qs(url.query).get("id",[""])[0]
                self.reply(200,self.matcher.example_report(rid))
            elif url.path=="/api/history":
                self.reply(200,history())
            else:
                self.reply(404,{"error":"Not found"})
        except ValueError as exc:
            self.reply(400,{"error":str(exc)})
        except Exception as exc:
            print("GET error:",repr(exc))
            self.reply(500,{"error":"Internal error. Please check the server log."})

    def do_POST(self):
        try:
            data=self.read_body()
            if self.path=="/api/match":
                result=self.matcher.suggest(data)
                if result["candidates"]:
                    token=uuid.uuid4().hex
                    with PENDING_LOCK:
                        if len(PENDING)>200:
                            PENDING.clear()
                        PENDING[token]={"candidates":result["candidates"]}
                    result["token"]=token
                self.reply(200,result)
            elif self.path=="/api/decision":
                token=str(data.get("token",""))
                rid=str(data.get("old_report_id", ""))
                # Treat one search as one decision. Hold the lock until the
                # database write completes so two clicks cannot save twice.
                with PENDING_LOCK:
                    pending=PENDING.get(token)
                    if not pending:
                        raise ValueError("Candidate session has expired; run matching again")
                    candidate=next((x for x in pending["candidates"] if x["old_report_id"]==rid),None)
                    if candidate is None:
                        raise ValueError("That match was not suggested; decision not stored")
                    item=record_decision(candidate,str(data.get("decision","")),
                                         str(data.get("reviewer","")),str(data.get("comment","")))
                    PENDING.pop(token, None)
                self.reply(200,{"saved":True,"item":item,
                                "message":"Saved locally. No report was closed and no dispatch was cancelled."})
            else:
                self.reply(404,{"error":"Not found"})
        except (ValueError,TypeError,json.JSONDecodeError) as exc:
            self.reply(400,{"error":str(exc)})
        except Exception as exc:
            print("POST error:",repr(exc))
            self.reply(500,{"error":"Internal error. Please check the server log."})

    def log_message(self, fmt,*args):
        if "/api/status" not in fmt%args:
            super().log_message(fmt,*args)


def main():
    import argparse
    p=argparse.ArgumentParser(description="Novograd case 08 analyst MVP")
    p.add_argument("--port",type=int,default=8501)
    p.add_argument("--host",default="127.0.0.1",help="Local demo only by default")
    args=p.parse_args()
    matcher=RoadMatcher()
    Handler.matcher=matcher
    init_db()
    server=ThreadingHTTPServer((args.host,args.port),Handler)
    print(f"\nNovograd Team 12 MVP ready: http://{args.host}:{args.port}/",flush=True)
    print(f"Loaded {len(matcher.reports)} development reports; frozen test data are NOT loaded.",flush=True)
    print("Ctrl+C stops the server. Decisions stay saved in runtime/decisions.sqlite3.\n",flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
    finally:
        server.server_close()

if __name__=="__main__":
    main()
