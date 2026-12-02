#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sources.py — 外部接入源适配器（GitHub / Gitee / Steam / QQ）。

把外部事件转成 superagent 的工单（写 outbox），接进主引擎。
- GitHub : Issues API（GITHUB_TOKEN 或匿名只读公开仓库）
- Gitee  : OpenAPI（GITEE_TOKEN 已设置）
- Steam  : 只读状态源（无 Issue API），查 DST 工坊项/游戏服务器状态
- QQ     : 看情况——无官方个人消息 API，留 NapCat/Go-CQHTTP 插件接口

用法:
  python sources.py --probe                    # 探活各源
  python sources.py --github owner/repo        # 读该仓库 open issues -> outbox
  python sources.py --gitee owner/repo         # Gitee 仓库 issues -> outbox
  python sources.py --steam appid              # Steam 只读状态
  python sources.py --qq                       # QQ 接入说明/状态
"""
import argparse, datetime, json, os, sys, urllib.error, urllib.request
sys.stdout.reconfigure(encoding="utf-8")
APPDATA = os.environ.get("APPDATA", "")

def jload(p, default=None):
    try:
        b = open(p, "rb").read()
        if b[:3] == b"\xef\xbb\xbf": b = b[3:]
        return json.loads(b.decode("utf-8"))
    except Exception: return default

def http(url, token=None, timeout=15):
    h = {"Accept": "application/json", "User-Agent": "superagent/1.0"}
    if token: h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:200]
    except Exception as e:
        return 0, str(e)[:120]

def send_outbox(agent, text, title):
    try:
        port = int(open(os.path.join(APPDATA, "app", "inbox-port.txt"), encoding="utf-8").read().strip())
    except Exception: port = 8770
    body = json.dumps({"agent": agent, "kind": "task", "text": text, "title": title[:30]}, ensure_ascii=False).encode()
    req = urllib.request.Request("http://127.0.0.1:%d/outbox" % port, data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r: return r.status
    except Exception as e: return 0

def github(repo):
    tok = os.environ.get("GITHUB_TOKEN")
    url = "https://api.github.com/repos/%s/issues?state=open&per_page=20" % repo
    st, data = http(url, tok)
    if st != 200:
        return {"ok": False, "status": st, "error": str(data)[:120]}
    out = []
    for it in data if isinstance(data, list) else []:
        if it.get("pull_request"): continue
        title = it.get("title", "")
        send_outbox("opencode", "[GitHub Issue] %s\n%s" % (title, (it.get("body") or "")[:200]), title)
        out.append({"id": it.get("number"), "title": title[:50]})
    return {"ok": True, "source": "github", "repo": repo, "issues": out}

def gitee(repo):
    tok = os.environ.get("GITEE_TOKEN")
    if not tok: return {"ok": False, "error": "GITEE_TOKEN 未设置"}
    url = "https://gitee.com/api/v5/repos/%s/issues?state=open&access_token=%s&per_page=20" % (repo, tok)
    st, data = http(url)
    if st != 200: return {"ok": False, "status": st, "error": str(data)[:120]}
    out = []
    for it in data if isinstance(data, list) else []:
        title = it.get("title", "")
        send_outbox("opencode", "[Gitee Issue] %s\n%s" % (title, (it.get("body") or "")[:200]), title)
        out.append({"id": it.get("number"), "title": title[:50]})
    return {"ok": True, "source": "gitee", "repo": repo, "issues": out}

def steam(appid="322330"):
    # Steam 无 Issue API；只读公开状态（商店名 + 服务器列表健康）
    st, data = http("https://store.steampowered.com/api/appdetails?appids=%s" % appid)
    name = None
    if st == 200 and isinstance(data, dict):
        d = data.get(appid, {})
        if d.get("success"): name = d.get("data", {}).get("name")
    return {"ok": st == 200, "source": "steam", "appid": appid, "name": name,
            "note": "只读状态源；Steam 无任务/Issue API，不能当派活源"}

def qq():
    return {"ok": False, "source": "qq",
            "note": "QQ 无官方个人消息 API。可选：NapCat/Go-CQHTTP(有封号风险) 或 QQ 邮箱。未接。",
            "status": "看情况"}

def probe():
    print(json.dumps({
        "github": {"token": bool(os.environ.get("GITHUB_TOKEN")), "api": "api.github.com"},
        "gitee": {"token": bool(os.environ.get("GITEE_TOKEN")), "api": "gitee.com/api/v5"},
        "steam": http("https://store.steampowered.com/api/appdetails?appids=322330")[0],
        "qq": qq(),
    }, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--github")
    ap.add_argument("--gitee")
    ap.add_argument("--steam", nargs="?", const="322330")
    ap.add_argument("--qq", action="store_true")
    a = ap.parse_args()
    if a.probe: probe()
    elif a.github: print(json.dumps(github(a.github), ensure_ascii=False, indent=2))
    elif a.gitee: print(json.dumps(gitee(a.gitee), ensure_ascii=False, indent=2))
    elif a.steam: print(json.dumps(steam(a.steam), ensure_ascii=False, indent=2))
    elif a.qq: print(json.dumps(qq(), ensure_ascii=False, indent=2))
    else: probe()