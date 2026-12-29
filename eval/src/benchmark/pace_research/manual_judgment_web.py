"""PACE-MANUAL-WEB-01：本地 loopback 人工是/否判断 Web UI。"""

from __future__ import annotations

import argparse
import json
import threading
from datetime import datetime, timezone
import ipaddress
import re
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from benchmark.pace_research import manual_judgment as mj

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
LAN_BINDS = {"0.0.0.0", "::"}
_HOST_RE = re.compile(r"^[A-Za-z0-9._:\-\[\]]{1,255}$")


def _host_token(header: str) -> str | None:
    if not header:
        return ""
    if len(header) > 255 or any(ord(c) < 32 for c in header):
        return None
    raw = header.strip()
    if raw.startswith("["):
        end = raw.find("]")
        if end < 0:
            return None
        host = raw[1:end]
        rest = raw[end + 1:]
        if rest and not (rest.startswith(":") and rest[1:].isdigit()):
            return None
    else:
        if raw.count(":") == 1:
            host, port = raw.rsplit(":", 1)
            if not port.isdigit():
                return None
        elif raw.count(":") > 1:
            host = raw
        else:
            host = raw
    return host.lower().strip("[]")


def _lan_host_allowed(host: str) -> bool:
    if not host or host == "localhost" or host == "0.0.0.0":
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        local = socket.gethostname().lower()
        return host == local or host.endswith(".local")
    return ip.is_private or ip.is_loopback or ip.is_link_local


def _json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _parse_body(raw: bytes) -> dict:
    if not raw or len(raw) > 65536:
        raise ValueError("请求体为空或过大")
    try:
        obj = json.loads(raw.decode("utf-8"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError("NaN")))
    except Exception as exc:
        raise ValueError(f"JSON 无效: {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError("JSON 顶层必须是对象")
    return obj


class App:
    def __init__(self, output: Path, slots: list[dict]) -> None:
        self.output = Path(output)
        self.slots = slots
        self.by_id = {s["slot_id"]: s for s in slots}
        self.existing = mj._parse_existing(self.output, self.by_id)
        self.lock = threading.RLock()
        self.skipped: set[str] = set()
        self.save_failed = False
        self.qids = sorted({s["question_id"] for s in slots})
        self.arms = ["P", "A11", "S_mmr"]

    def _progress(self) -> dict:
        return {"answered": len(self.existing), "remaining": max(0, 120 - len(self.existing)),
                "session_skipped": len(self.skipped)}

    def _filtered(self, qid: str | None, arm: str | None) -> list[dict]:
        if qid and qid not in self.qids:
            raise ValueError(f"未知 question_id: {qid}")
        if arm and arm not in self.arms:
            raise ValueError(f"未知 arm: {arm}")
        return [s for s in self.slots if (not qid or s["question_id"] == qid)
                and (not arm or s["arm"] == arm)]

    def state(self, qid: str | None, arm: str | None) -> dict:
        with self.lock:
            pool = self._filtered(qid, arm)
            nxt = next((s for s in pool if s["slot_id"] not in self.existing and s["slot_id"] not in self.skipped), None)
            slot = None
            if nxt is not None:
                slot = {"slot_id": nxt["slot_id"], "question_id": nxt["question_id"],
                        "question_text": nxt["question_text"], "must_have_text": nxt["must_have_text"],
                        "must_have_index": nxt["must_have_index"], "arm": nxt["arm"],
                        "answer": nxt["answer"], "evidence": nxt["evidence"]}
            return {"ok": True, "slot": slot, "progress": self._progress(),
                    "filters": {"question_id": qid, "arm": arm,
                                "question_ids": self.qids, "arms": self.arms}}

    def save(self, slot_id: str, judgment: bool) -> dict:
        with self.lock:
            if self.save_failed:
                raise RuntimeError("此前保存失败，已停止后续保存")
            if type(judgment) is not bool:
                raise ValueError("judgment 必须是严格 bool")
            slot = self.by_id.get(slot_id)
            if slot is None:
                raise ValueError("未知 slot_id")
            if slot_id in self.existing:
                raise ValueError("该槽已有判断，拒绝重复")
            rec = {"schema_version": mj.SCHEMA, "kind": mj.KIND, "package_manifest_sha256": mj.MANIFEST_SHA256,
                   "slot_id": slot["slot_id"], "question_id": slot["question_id"],
                   "must_have_index": slot["must_have_index"], "arm": slot["arm"],
                   "answer_sha256": slot["answer_sha256"], "evidence_digest": slot["evidence_digest"],
                   "judgment": judgment,
                   "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                   "expert_signoff": False}
            try:
                mj._append(self.output, rec)
            except Exception:
                self.save_failed = True
                raise
            self.existing[slot_id] = rec
            return self.state(None, None)

    def skip(self, slot_id: str) -> dict:
        with self.lock:
            if slot_id not in self.by_id:
                raise ValueError("未知 slot_id")
            if slot_id in self.existing:
                raise ValueError("该槽已有判断")
            self.skipped.add(slot_id)
            return self.state(None, None)


HTML_HEAD = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PACE 人工判断题</title>
<style>
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;max-width:980px;margin:24px auto;padding:0 18px;line-height:1.55;color:#222}
h1{font-size:22px} .muted{color:#666}.box{border:1px solid #ddd;border-radius:8px;padding:14px;margin:14px 0;background:#fafafa}
pre{white-space:pre-wrap;word-break:break-word;background:#fff;padding:12px;border:1px solid #eee;max-height:42vh;overflow:auto}
button{font-size:17px;padding:8px 16px;margin:6px 8px 0 0;cursor:pointer}
button.primary{background:#1f6feb;color:#fff;border:0;border-radius:6px} button.skip{background:#eee;border:0;border-radius:6px}
select{font-size:15px;padding:4px} .ev{border-top:1px solid #eee;padding-top:10px;margin-top:10px}
#msg{min-height:1.5em;color:#8a1f11} .q{font-weight:600;font-size:18px}
</style></head><body><h1>PACE 人工判断题</h1>
<p class="muted">仅本地 loopback。每一题只做人工是/否判断，不是专家签核。</p>
<div class="box"><label>题目筛选 <select id="qid"></select></label>
<label style="margin-left:12px">臂 <select id="arm"></select></label>
<span id="progress" class="muted" style="margin-left:12px"></span></div>
<div id="main"></div><div id="msg"></div>
"""
HTML_JS = r"""
const $=s=>document.getElementById(s); let state=null;
function esc(t){const d=document.createElement('div');d.textContent=t==null?'':String(t);return d.innerHTML}
async function getState(){
 const q=$('qid').value, a=$('arm').value;
 const r=await fetch('/api/state?question_id='+encodeURIComponent(q)+'&arm='+encodeURIComponent(a));
 const j=await r.json(); if(!j.ok){$('msg').textContent=j.error||'错误';return}
 state=j; render();
}
function render(){
 const p=state.progress; $('progress').textContent='已回答 '+p.answered+'/120；剩余 '+p.remaining+'；本次跳过 '+p.session_skipped;
 const s=state.slot;
 if(!s){$('main').innerHTML='<div class="box"><b>当前筛选没有待做题目。</b><p class="muted">已完成或已跳过；可切换筛选或保存退出。</p></div>';return}
 let ev='';
 for(const [i,e] of s.evidence.entries()){
  ev+='<div class="ev"><div class="muted">['+(i+1)+'] source: '+esc(e.source_id)+' / anchor: '+esc(e.anchor_id)+' / 页: '+esc(e.page_start)+'-'+esc(e.page_end)+' / 字符: '+esc(e.char_start)+'-'+esc(e.char_end)+'</div><pre>'+esc(e.quote)+'</pre></div>';
 }
 $('main').innerHTML='<div class="box"><div class="q">'+esc(s.question_text)+'</div>'+
  '<p><b>待核对命题：</b>'+esc(s.must_have_text)+'</p>'+
  '<p><b>当前答案（'+esc(s.arm)+'）：</b></p><pre>'+esc(s.answer)+'</pre>'+
  '<p><b>原文证据：</b></p>'+ev+
  '<p class="q" style="margin-top:16px">该答案是否表达了这条命题，且得到所列原文支持？</p>'+
  '<button class="primary" onclick="send(true)">是 (y)</button><button class="primary" onclick="send(false)">否 (n)</button>'+
  '<button class="skip" onclick="skip()">跳过 (s)</button><button class="skip" onclick="quit()">保存退出 (q)</button></div>';
 $('msg').textContent='';
}
async function send(v){
 if(!state||!state.slot)return;
 const r=await fetch('/api/judgment',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({slot_id:state.slot.slot_id,judgment:v})});
 const j=await r.json(); if(!j.ok){$('msg').textContent=j.error||'保存失败';return} await getState();
}
async function skip(){
 if(!state||!state.slot)return;
 const r=await fetch('/api/skip',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({slot_id:state.slot.slot_id})});
 const j=await r.json(); if(!j.ok){$('msg').textContent=j.error||'跳过失败';return} await getState();
}
async function quit(){
 const r=await fetch('/api/quit',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
 const j=await r.json(); if(!j.ok){$('msg').textContent=j.error||'错误';return}
 $('main').innerHTML='<div class="box"><b>已保存退出。</b><p>'+esc(j.summary)+'</p></div>'; $('msg').textContent='';
}
function setup(){
 const qs=state?state.filters.question_ids:[]; const arms=state?state.filters.arms:['P','A11','S_mmr'];
 $('qid').innerHTML='<option value="">全部题目</option>'+qs.map(q=>'<option>'+esc(q)+'</option>').join('');
 $('arm').innerHTML='<option value="">全部臂</option>'+arms.map(a=>'<option>'+esc(a)+'</option>').join('');
 $('qid').onchange=getState; $('arm').onchange=getState;
}
document.addEventListener('keydown',e=>{
 if(!state||!state.slot)return;
 const k=e.key.toLowerCase();
 if(k==='y'){e.preventDefault();send(true)} else if(k==='n'){e.preventDefault();send(false)}
 else if(k==='s'){e.preventDefault();skip()} else if(k==='q'){e.preventDefault();quit()}
});
(async()=>{await getState(); setup(); if(state){$('qid').value=state.filters.question_id||'';$('arm').value=state.filters.arm||''}})();
</script></body></html>"""


LAN_BANNER = '<div style="background:#fff3cd;border:1px solid #ffe08a;padding:10px 12px;border-radius:6px;margin:10px 0;color:#7a4d00"><b>局域网临时模式：勿输入敏感信息。</b> 仅用于可信局域网，不代表生产部署。</div>'


class Handler(BaseHTTPRequestHandler):
    app: App
    lan_mode: bool = False

    def log_message(self, fmt, *args):
        return

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, _json_bytes(obj), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        host = self.headers.get("Host", "")
        if not host:
            return True
        h = _host_token(host)
        if h is None:
            return False
        if h == "":
            return True
        if self.server.lan_mode:
            return _lan_host_allowed(h)
        return h in LOOPBACK

    def do_GET(self):
        try:
            if not self._host_ok():
                self._json(400, {"ok": False, "error": "Host 必须为 loopback"}); return
            u = urlparse(self.path)
            if u.path == "/":
                banner = LAN_BANNER.encode() if self.server.lan_mode else b""
                self._send(200, HTML_HEAD.encode() + banner + b"<script>" + HTML_JS.encode(), "text/html; charset=utf-8"); return
            if u.path == "/api/state":
                q = parse_qs(u.query).get("question_id", [""])[0] or None
                a = parse_qs(u.query).get("arm", [""])[0] or None
                try:
                    self._json(200, self.app.state(q, a))
                except ValueError as exc:
                    self._json(400, {"ok": False, "error": str(exc)})
                return
            self._json(404, {"ok": False, "error": "not found"})
        except Exception as exc:
            self._json(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    def do_POST(self):
        try:
            if not self._host_ok():
                self._json(400, {"ok": False, "error": "Host 必须为 loopback"}); return
            u = urlparse(self.path)
            if u.path not in {"/api/judgment", "/api/skip", "/api/quit"}:
                self._json(404, {"ok": False, "error": "not found"}); return
            n = int(self.headers.get("Content-Length", "0") or 0)
            body = _parse_body(self.rfile.read(n))
            if u.path == "/api/quit":
                if body:
                    raise ValueError("quit 不接受字段")
                p = self.app._progress()
                self._json(200, {"ok": True, "summary": f"已回答 {p['answered']}/120；剩余 {p['remaining']}；本次跳过 {p['session_skipped']}", "progress": p}); return
            if set(body) != ({"slot_id", "judgment"} if u.path == "/api/judgment" else {"slot_id"}):
                raise ValueError("字段不匹配")
            if not isinstance(body.get("slot_id"), str):
                raise ValueError("slot_id 必须是字符串")
            if u.path == "/api/judgment":
                if type(body.get("judgment")) is not bool:
                    raise ValueError("judgment 必须是严格 bool")
                result = self.app.save(body["slot_id"], body["judgment"])
            else:
                result = self.app.skip(body["slot_id"])
            self._json(200, result)
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self._json(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})

    def do_PUT(self):
        self._json(405, {"ok": False, "error": "method not allowed"})

    def do_DELETE(self):
        self._json(405, {"ok": False, "error": "method not allowed"})


def serve(output: Path, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    if host not in LOOPBACK and host not in LAN_BINDS:
        raise ValueError("host 仅允许 loopback 或显式 0.0.0.0/::")
    mj._safe_output(Path(output))
    slots = mj._load_slots()
    app = App(Path(output), slots)
    Handler.app = app
    if host == "::":
        class V6Server(ThreadingHTTPServer):
            address_family = socket.AF_INET6
        srv = V6Server((host, port), Handler)
    else:
        srv = ThreadingHTTPServer((host, port), Handler)
    srv.lan_mode = host in LAN_BINDS
    return srv


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PACE 本地 loopback 人工是/否判断题 Web UI")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    try:
        args = ap.parse_args(argv)
        srv = serve(args.output, args.host, args.port)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)); return 2
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False)); return 2
    lan = args.host in LAN_BINDS
    print(json.dumps({"ok": True, "lan_temporary": lan,
                      "bind": f"{args.host}:{srv.server_address[1]}",
                      "url": f"http://{args.host}:{srv.server_address[1]}/"}, ensure_ascii=False))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
