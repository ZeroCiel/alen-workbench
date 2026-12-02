#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kanban.py — 五列看板 + Cron 定时 + 智能体小队（参照 dsh-web 核心设计）。"""
import argparse, datetime, json, os, sqlite3, sys
sys.stdout.reconfigure(encoding="utf-8")
BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "superagent.db")
COLORS = {"TODO": "#5566aa", "CLAIMED": "#ffcc44", "RUNNING": "#44ff88", "DONE": "#44ff88", "FAILED": "#ff4466"}
COLS = ["TODO", "CLAIMED", "RUNNING", "DONE", "FAILED"]

def con():
    c = sqlite3.connect(DB)
    c.execute("CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, source_id TEXT, title TEXT, agent TEXT, status TEXT, mandate TEXT, created_at TEXT, updated_at TEXT)")
    c.commit()
    return c

def board():
    c = con()
    rows = c.execute("SELECT id,agent,status,title FROM tickets").fetchall()
    buckets = {k: [] for k in COLS}
    for tid, agent, st, title in rows:
        buckets.setdefault(st, []).append((tid, agent, title))
    print("== 五列看板 (superagent.db) ==")
    for col in COLS:
        print("\n[%s] %d tiao  %s" % (col, len(buckets.get(col, [])), COLORS[col]))
        for tid, agent, title in buckets.get(col, [])[:12]:
            print("   %s | %-8s | %s" % (tid, agent, title[:44]))
    c.close()

def squad():
    d = json.load(open(os.path.join(BASE, "policy.json"), encoding="utf-8"))
    print("== 智能体小队 ==")
    for m in d.get("effective_members", []):
        print("  *", m)
    print("\n角色映射:")
    for k, v in d.get("role_map", {}).items():
        print("   %-28s -> %s" % (k, v))

def tick():
    c = con()
    now = datetime.datetime.now().astimezone()
    rows = c.execute("SELECT id,agent,status,title,updated_at FROM tickets WHERE status IN ('CLAIMED','RUNNING')").fetchall()
    print("== 定时巡检 %s ==" % now.isoformat(timespec="seconds"))
    stale = 0
    for tid, agent, st, title, upd in rows:
        try:
            t = datetime.datetime.fromisoformat(upd)
            if t.tzinfo is None: t = t.replace(tzinfo=now.tzinfo)
            hours = (now - t).total_seconds() / 3600
        except Exception: hours = 0
        if hours > 24:
            stale += 1
            print("  ! 超时 %.0fh: %s | %s | %s" % (hours, tid, agent, title[:36]))
    print("超时任务: %d tiao (>24h, 建议重派)" % stale)
    c.close()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", action="store_true")
    ap.add_argument("--squad", action="store_true")
    ap.add_argument("--tick", action="store_true")
    a = ap.parse_args()
    if a.board: board()
    elif a.squad: squad()
    elif a.tick: tick()
    else: board()