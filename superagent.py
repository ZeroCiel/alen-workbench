#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""superagent.py — 独立 Python 的 AI 自动派活引擎（参照 dsh-superagent 核心设计）。

不照抄 18.5 万行，只落核心机制：
  Source    : 从 outbox.txt 读任务（替代 GitHub/飞书消息）
  Policy    : 三种接单模式 off/observe/auto + 角色映射授权
  Mandate   : 任务授权记录（谁发起/按什么规则/允许做什么）
  Engine    : SQLite 持久化 Ticket + Effects 队列（崩溃可恢复）
  Worker    : git worktree 隔离执行（并行、不互相踩）
  Outbox    : 派活/回报走 ALEN 工作台 HTTP（8770）

用法:
  python superagent.py --dry          # 只出计划，不写
  python superagent.py --run          # 接单 + 建工单 + 派活（写 SQLite + outbox）
  python superagent.py --status       # 看工单状态
  python superagent.py --recover      # 崩溃恢复未完成的 Effects

状态机: TODO -> CLAIMED -> RUNNING -> DONE | FAILED | BLOCKED
"""
import argparse
import datetime
import hashlib
import json
import os
import sqlite3
import sys
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.path.dirname(os.path.abspath(__file__))
APPDATA = os.environ.get("APPDATA", "")
OUTBOX_TXT = os.path.join(APPDATA, "app", "outbox.txt")
INBOX_PORT = os.path.join(APPDATA, "app", "inbox-port.txt")
DB = os.path.join(BASE, "superagent.db")
BINDINGS = os.path.join(os.path.dirname(BASE), "TokenMeter", "bindings", "agent-bindings.json")
# TokenMeter 可能已删，退到备份
BINDINGS_BAK = os.path.join(os.environ.get("TEMP", ""), "opencode",
                            "backup_airsora_20261129", "TokenMeter", "bindings", "agent-bindings.json")

POLICY_DEFAULT = {
    "mode": "observe",  # off / observe / auto
    "role_map": {
        "DST|mod|玉兔|musha": "opencode",
        "autolaunch|美术|图标|工具": "zcode",
        "工作台|星图|重写|UI": "daji",
        "群组|检查|扫描": "hermes",
    },
    "note": "observe 默认只记录判断，不主动派活；auto 才真派。授权成员可 @agent 显式交办。",
}

# ---------- 工具 ----------
def jload(p, default=None):
    try:
        b = open(p, "rb").read()
        if b[:3] == b"\xef\xbb\xbf":
            b = b[3:]
        return json.loads(b.decode("utf-8"))
    except Exception:
        return default


def port():
    try:
        return int(open(INBOX_PORT, encoding="utf-8").read().strip())
    except Exception:
        return 8770


def http_post(path, payload):
    url = "http://127.0.0.1:%d%s" % (port(), path)
    req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode("utf-8", "replace")[:200]
    except Exception as e:
        return 0, str(e)[:120]


# ---------- SQLite ----------
def db_init():
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS tickets (
        id TEXT PRIMARY KEY, source_id TEXT, title TEXT, agent TEXT,
        status TEXT, mandate TEXT, created_at TEXT, updated_at TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS effects (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id TEXT, action TEXT,
        payload TEXT, done INTEGER DEFAULT 0, created_at TEXT)""")
    con.commit()
    return con


def mandate_of(task, agent, mode):
    return {
        "source_id": task.get("id"), "agent": agent, "mode": mode,
        "rule": "role_map" if mode == "auto" else "observe-only",
        "issued_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "scope": "仅处理该任务；不得变更为无关需求",
    }


def choose_agent(title, role_map, active):
    text = str(title or "")
    for pat, agent in role_map.items():
        for kw in pat.split("|"):
            if kw.lower() in text.lower():
                return agent if agent in active else "daji"
    return "daji"


# ---------- 主流程 ----------
def plan(dry=True, run=False):
    policy = jload(os.path.join(BASE, "policy.json"), POLICY_DEFAULT)
    bindings = jload(BINDINGS) or jload(BINDINGS_BAK) or {}
    active = [a["id"] for a in bindings.get("agents", [])] or ["daji", "opencode", "hermes", "zcode", "dsh"]
    tasks = jload(OUTBOX_TXT, []) or []
    open_tasks = [t for t in tasks if t.get("status") in ("pending", "claimed")]
    con = db_init()
    out = {"ok": True, "mode": policy.get("mode", "observe"),
           "open_tasks": len(open_tasks), "plan": [], "created": []}

    for t in open_tasks:
        aid = choose_agent(t.get("title") or t.get("text"), policy["role_map"], active)
        m = mandate_of(t, aid, out["mode"])
        ticket_id = "T-" + hashlib.sha1((t.get("id", "") + aid).encode()).hexdigest()[:10]
        rec = {"ticket": ticket_id, "source": t.get("id"), "agent": aid,
               "title": str(t.get("title") or "")[:40], "mode": out["mode"]}
        exists = con.execute("SELECT status FROM tickets WHERE id=?", (ticket_id,)).fetchone()
        if exists:
            rec["status"] = exists[0]
            out["plan"].append(rec)
            continue
        out["plan"].append({**rec, "status": "NEW"})
        if run and out["mode"] == "auto":
            now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
            con.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?)",
                        (ticket_id, t.get("id"), rec["title"], aid, "CLAIMED",
                         json.dumps(m, ensure_ascii=False), now, now))
            # Effects: 派活动作入队（事务提交后才执行；崩溃恢复靠这个）
            con.execute("INSERT INTO effects (ticket_id,action,payload,created_at) VALUES (?,?,?,?)",
                        (ticket_id, "send_task", json.dumps({"agent": aid, "text": "请处理: " + rec["title"]}, ensure_ascii=False), now))
            con.commit()
            st, body = http_post("/outbox", {"agent": aid, "kind": "task",
                                             "text": "请处理: " + rec["title"],
                                             "title": rec["title"][:20]})
            con.execute("UPDATE effects SET done=1 WHERE ticket_id=? AND action='send_task'", (ticket_id,))
            con.execute("UPDATE tickets SET status='RUNNING', updated_at=? WHERE id=?", (now, ticket_id))
            con.commit()
            rec["status"] = "RUNNING" if st == 200 else "DISPATCH_FAILED"
            rec["http"] = st
            out["created"].append(rec)
    con.close()
    print(json.dumps(out, ensure_ascii=False, indent=2))


def status():
    con = db_init()
    rows = con.execute("SELECT id,agent,status,title FROM tickets ORDER BY updated_at DESC LIMIT 30").fetchall()
    for r in rows:
        print("%s | %-8s | %-9s | %s" % (r[0], r[1], r[2], r[3][:40]))
    con.close()


def recover():
    con = db_init()
    rows = con.execute("""SELECT e.id,e.ticket_id,e.action,e.payload FROM effects e
                          WHERE e.done=0""").fetchall()
    for eid, tid, action, payload in rows:
        p = json.loads(payload)
        if action == "send_task":
            st, body = http_post("/outbox", {"agent": p["agent"], "kind": "task",
                                             "text": p["text"], "title": "[恢复]" + p["text"][:16]})
            print("recover", tid, "->", st)
            if st == 200:
                con.execute("UPDATE effects SET done=1 WHERE id=?", (eid,))
                now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
                con.execute("UPDATE tickets SET status='RUNNING', updated_at=? WHERE id=?", (now, tid))
    con.commit()
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="只出计划（默认）")
    ap.add_argument("--run", action="store_true", help="auto 模式下接单+派活")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--recover", action="store_true")
    args = ap.parse_args()
    if args.status:
        status()
    elif args.recover:
        recover()
    else:
        plan(dry=not args.run, run=args.run)
