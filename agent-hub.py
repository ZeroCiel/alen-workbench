#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent-hub.py — 通用 Agent 插件（所有 agent 可调用的本地服务 + CLI）。

整合现有资产，不依赖 ALEN 工作台：
  - 模型控制：接 AutoRouter 127.0.0.1:8789（auto 自动换线 / 显式切换 21 条）
  - 工作控制：outbox 8770（派活/领活/回报/看板，superagent.db SQLite）
  - 额度条：读 TokenMeter 台账快照（线路/状态/倒计时，只读）
  - 自主运行：后台定时巡检（>24h 超时任务、冷却线路），不等 ALEN 指派

用法:
  python agent-hub.py --serve            # 起本地 HTTP 服务（0.0.0.0:8790，局域网 agent 也能调）
  python agent-hub.py --status           # 总状态
  python agent-hub.py --models           # 列出全部可切换模型
  python agent-hub.py --switch <model>   # 显式切换模型（经 router-select）
  python agent-hub.py --dispatch <text>  # 派活到 outbox
  python agent-hub.py --quota            # 额度条快照
  python agent-hub.py --tick             # 一次自主巡检

HTTP API（所有 agent 通用，JSON）:
  GET  /status             总状态
  GET  /models             模型列表（来自 8789）
  POST /model/switch       {"model": "auto"|"<id>"}
  GET  /quota              额度快照
  POST /task/dispatch      {"text": "...", "agent": "...", "title": "..."}
  GET  /tasks              任务看板（superagent.db）
  POST /tick               触发一次巡检
"""
import argparse
import datetime
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.stdout.reconfigure(encoding="utf-8")
BASE = os.path.dirname(os.path.abspath(__file__))
APPDATA = os.environ.get("APPDATA", "")
DB = os.path.join(BASE, "superagent.db")
ROUTER = "http://127.0.0.1:8789"
OUTBOX_PORT_FILE = os.path.join(APPDATA, "app", "inbox-port.txt")
TOKDIR = os.environ.get("TOKENS_DIR", os.path.join(os.path.dirname(BASE), "default-workspace", "tokens"))
PORT = 8790
POLICY_FILE = os.path.join(BASE, "policy.json")
IMPACT_LOCAL = {"status", "query", "check", "tick", "quota", "list", "read"}  # 本地/只读=低影响，自动放行
IMPACT_EXTERNAL = {"push", "dispatch", "send", "deploy", "publish", "delete", "pay"}  # 外部副作用=需授权


def load_mode():
    """授权模式：off / observe / auto（DS 哲学：只在被要求或规则允许时行动）"""
    d = jload(POLICY_FILE, {}) or {}
    return str(d.get("mode", "observe")).lower()


def impact_of(text):
    t = str(text or "").lower()
    if any(k in t for k in IMPACT_EXTERNAL):
        return "external"
    if any(k in t for k in IMPACT_LOCAL):
        return "local"
    return "local"


def jload(p, default=None):
    try:
        b = open(p, "rb").read()
        if b[:3] == b"\xef\xbb\xbf":
            b = b[3:]
        return json.loads(b.decode("utf-8"))
    except Exception:
        return default


def get_json(url, timeout=8):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return {"ok": False, "error": str(e)[:120]}


def post_json(url, obj, timeout=10):
    req = urllib.request.Request(url, data=json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return {"ok": False, "error": str(e)[:120]}


def outbox_port():
    try:
        return int(open(OUTBOX_PORT_FILE, encoding="utf-8").read().strip())
    except Exception:
        return 8770


def db_init():
    c = sqlite3.connect(DB)
    c.execute("CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, source_id TEXT, title TEXT, agent TEXT, status TEXT, mandate TEXT, created_at TEXT, updated_at TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS memories (key TEXT PRIMARY KEY, value TEXT, agent TEXT, updated_at TEXT)")
    c.commit()
    return c


# ---------- 业务 ----------
def cmd_status():
    models = get_json(ROUTER + "/v1/models", timeout=6)
    sel = get_json(ROUTER + "/router-select", timeout=6)
    tasks = get_json("http://127.0.0.1:%d/tasks" % outbox_port(), timeout=6)
    c = db_init()
    mine = c.execute("SELECT status,COUNT(*) FROM tickets GROUP BY status").fetchall()
    c.close()
    return {
        "ok": True,
        "mode": load_mode(),
        "models_available": len(models.get("data", [])) if isinstance(models, dict) else 0,
        "forced_model": sel.get("forced", "") if isinstance(sel, dict) else "",
        "outbox_tasks": len(tasks.get("tasks", [])) if isinstance(tasks, dict) else 0,
        "my_tickets": {k: v for k, v in mine},
        "router": ROUTER, "outbox": "127.0.0.1:%d" % outbox_port(),
        "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def cmd_models():
    m = get_json(ROUTER + "/v1/models", timeout=6)
    data = m.get("data", []) if isinstance(m, dict) else []
    sel = get_json(ROUTER + "/router-select", timeout=6)
    forced = sel.get("forced", "") if isinstance(sel, dict) else ""
    return {"ok": True, "forced": forced, "count": len(data),
            "models": [{"id": d.get("id"), "name": d.get("name")} for d in data]}


def cmd_switch(model):
    r = post_json(ROUTER + "/router-select", {"model": model}, timeout=6)
    if r.get("ok"):
        # 让 router 重读 forced（router 是内存态，需重启才生效——这里提示）
        r["note"] = "forced 已写入 router-state.json；router 重启后生效（如需立即生效请重启 8789 进程）"
    return r


def cmd_quota():
    out = {"ok": True, "lines": [], "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
    tok = jload(os.path.join(TOKDIR, "TOKENS.json"), {}) or {}
    keys = jload(os.path.join(TOKDIR, "TOKEN-STATUS.json"), {}) or {}
    km = {k.get("name"): k for k in keys.get("keys", [])}
    now = datetime.datetime.now(datetime.timezone.utc).astimezone()
    for t in tok.get("tokens", []):
        tid = t.get("id")
        st = str(t.get("status") or "")
        if st.startswith("removed") or st.startswith("disabled"):
            continue
        exp = t.get("expires_at")
        days = None
        if exp:
            try:
                days = max(0.0, (datetime.datetime.fromisoformat(exp) - now).total_seconds() / 86400)
            except Exception:
                pass
        k = km.get(tid, {})
        md = t.get("model_details") or []
        out["lines"].append({
            "id": tid, "status": st, "auth": k.get("auth"),
            "models": len(md), "usable": sum(1 for m in md if m.get("usable")),
            "days": round(days, 1) if days is not None else None,
        })
    return out


def cmd_dispatch(text, agent="*", title=""):
    """DS 哲学落地：按影响分级 + 授权门；observe 只记录不真派。"""
    mode = load_mode()
    impact = impact_of(text)
    payload = {"agent": agent, "kind": "task", "text": text,
               "title": title or text[:24]}
    if mode == "off":
        return {"ok": False, "blocked": "mode=off", "impact": impact, "payload": payload,
                "note": "授权模式 off：所有派活被拦，只返回计划"}
    if mode == "observe":
        # observe：只记录到 db（只记录不执行），不写 outbox
        c = db_init()
        tid = "OBS-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        c.execute("INSERT OR IGNORE INTO tickets VALUES (?,?,?,?,?,?,?,?)",
                  (tid, "observe", title or text[:40], agent, "OBSERVED",
                   json.dumps({"mode": mode, "impact": impact}, ensure_ascii=False),
                   datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                   datetime.datetime.now().astimezone().isoformat(timespec="seconds")))
        c.commit()
        c.close()
        return {"ok": True, "observed": True, "ticket": tid, "impact": impact,
                "payload": payload, "note": "observe 模式：只记录，未真派；要真派把 policy.json 的 mode 改 auto"}
    if impact == "external" and mode != "auto":
        return {"ok": False, "blocked": "external impact needs auto mode", "impact": impact, "payload": payload}
    r = post_json("http://127.0.0.1:%d/outbox" % outbox_port(), payload, timeout=10)
    return {"ok": True, "dispatched": True, "impact": impact, "mode": mode,
            "outbox": r, "payload": payload}


def cmd_tasks():
    c = db_init()
    rows = c.execute("SELECT id,agent,status,title FROM tickets ORDER BY updated_at DESC LIMIT 50").fetchall()
    c.close()
    return {"ok": True, "tasks": [{"id": r[0], "agent": r[1], "status": r[2], "title": r[3]} for r in rows]}


def cmd_tick():
    c = db_init()
    now = datetime.datetime.now().astimezone()
    stale = []
    for tid, agent, title, upd in c.execute("SELECT id,agent,title,updated_at FROM tickets WHERE status IN ('CLAIMED','RUNNING')").fetchall():
        try:
            t = datetime.datetime.fromisoformat(upd)
            if t.tzinfo is None:
                t = t.replace(tzinfo=now.tzinfo)
            h = (now - t).total_seconds() / 3600
        except Exception:
            h = 0
        if h > 24:
            stale.append({"id": tid, "agent": agent, "hours": round(h), "title": title})
    # 同时把 router 的冷却状态拉来
    sel = get_json(ROUTER + "/router-status", timeout=6)
    cooling = [c0["id"] for c0 in sel.get("candidates", []) if c0.get("cooling")] if isinstance(sel, dict) else []
    c.close()
    # DS 哲学：健康状态不占空间——无异常时只回一行摘要
    if not stale and not cooling:
        return {"ok": True, "at": now.isoformat(timespec="seconds"),
                "healthy": True, "summary": "巡检正常，无需人工介入"}
    return {"ok": True, "at": now.isoformat(timespec="seconds"),
            "stale_tasks": stale, "cooling_models": cooling,
            "needs_attention": True,
            "note": "有异常：超时任务建议重派，冷却线路会在 router 自动恢复"}


def cmd_memory(key=None, value=None, agent="unknown"):
    """共享记忆层：所有 agent 读写同一份上下文（替代各自记忆）。"""
    c = db_init()
    if key is None:
        rows = c.execute("SELECT key,value,agent,updated_at FROM memories ORDER BY updated_at DESC LIMIT 50").fetchall()
        c.close()
        return {"ok": True, "memories": [{"key": r[0], "value": r[1], "agent": r[2], "at": r[3]} for r in rows]}
    if value is None:
        row = c.execute("SELECT value,agent,updated_at FROM memories WHERE key=?", (key,)).fetchone()
        c.close()
        return {"ok": True, "key": key, "value": row[0] if row else None, "agent": row[1] if row else None}
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    c.execute("INSERT OR REPLACE INTO memories VALUES (?,?,?,?)", (key, value, agent, now))
    c.commit()
    c.close()
    return {"ok": True, "written": True, "key": key, "agent": agent, "at": now}


# ---------- HTTP 服务 ----------
class Handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/status"):
            return self._send(cmd_status())
        if self.path.startswith("/models"):
            return self._send(cmd_models())
        if self.path.startswith("/quota"):
            return self._send(cmd_quota())
        if self.path.startswith("/tasks"):
            return self._send(cmd_tasks())
        if self.path.startswith("/memory"):
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            key = q.get("key", [None])[0]
            return self._send(cmd_memory(key))
        if self.path.startswith("/health"):
            return self._send({"ok": True, "service": "agent-hub"})
        return self._send({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n) if n else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}
        if self.path.startswith("/model/switch"):
            return self._send(cmd_switch(body.get("model", "auto")))
        if self.path.startswith("/task/dispatch"):
            return self._send(cmd_dispatch(body.get("text", ""), body.get("agent", "*"), body.get("title", "")))
        if self.path.startswith("/memory"):
            return self._send(cmd_memory(body.get("key"), body.get("value"), body.get("agent", "unknown")))
        if self.path.startswith("/tick"):
            return self._send(cmd_tick())
        return self._send({"ok": False, "error": "not found"}, 404)

    def log_message(self, *a):
        pass


def serve():
    def loop():
        while True:
            time.sleep(1800)  # 30 分钟自主巡检
            try:
                cmd_tick()
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True).start()
    print("agent-hub listening on http://0.0.0.0:%d (LAN agents can call)" % PORT)
    print("  GET /status /models /quota /tasks /health")
    print("  POST /model/switch /task/dispatch /tick")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--models", action="store_true")
    ap.add_argument("--switch")
    ap.add_argument("--quota", action="store_true")
    ap.add_argument("--dispatch")
    ap.add_argument("--agent", default="*")
    ap.add_argument("--tasks", action="store_true")
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--memory-key")
    ap.add_argument("--memory-value")
    a = ap.parse_args()
    if a.serve:
        serve()
    elif a.status:
        print(json.dumps(cmd_status(), ensure_ascii=False, indent=2))
    elif a.models:
        print(json.dumps(cmd_models(), ensure_ascii=False, indent=2))
    elif a.switch:
        print(json.dumps(cmd_switch(a.switch), ensure_ascii=False, indent=2))
    elif a.quota:
        print(json.dumps(cmd_quota(), ensure_ascii=False, indent=2))
    elif a.dispatch:
        print(json.dumps(cmd_dispatch(a.dispatch, a.agent), ensure_ascii=False, indent=2))
    elif a.tasks:
        print(json.dumps(cmd_tasks(), ensure_ascii=False, indent=2))
    elif a.tick:
        print(json.dumps(cmd_tick(), ensure_ascii=False, indent=2))
    elif a.memory_key:
        print(json.dumps(cmd_memory(a.memory_key, a.memory_value), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(cmd_status(), ensure_ascii=False, indent=2))
