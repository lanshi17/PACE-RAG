import http.client
import json
import threading
import time
from pathlib import Path

import pytest

from benchmark.pace_research import manual_judgment as mj
from benchmark.pace_research import manual_judgment_web as web


def _start(tmp_path):
    out = tmp_path / "web.jsonl"
    srv = web.serve(out, "127.0.0.1", 0)
    th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
    return srv, th, out


def _stop(srv, th):
    srv.shutdown(); srv.server_close(); th.join(timeout=3)


def _req(srv, method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    raw = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    c.request(method, path, body=raw, headers={"Content-Type": "application/json"} if raw is not None else {})
    r = c.getresponse(); data = r.read(); c.close()
    return r.status, r.getheader("Content-Type"), data


def _json(srv, method, path, body=None):
    st, ct, data = _req(srv, method, path, body)
    return st, json.loads(data)


def test_state_full_text_and_api(tmp_path):
    srv, th, out = _start(tmp_path)
    try:
        st, ct, data = _req(srv, "GET", "/")
        assert st == 200 and "text/html" in ct and "该答案是否表达了这条命题" in data.decode()
        html = data.decode()
        assert html.count("<script>") == html.count("</script>") == 1
        assert html.split("<script>", 1)[1].lstrip().startswith("const $=")
        assert "局域网临时模式" not in html
        st, j = _json(srv, "GET", "/api/state")
        assert st == 200 and j["ok"] and j["slot"]["slot_id"]
        slot = j["slot"]
        assert slot["answer"] and slot["evidence"]
        assert slot["answer"]
        assert all(e["quote"] for e in slot["evidence"])
        assert j["progress"]["answered"] == 0 and j["progress"]["remaining"] == 120
        assert not out.exists()
        st, j = _json(srv, "GET", "/api/state?question_id=NOPE&arm=P")
        assert st == 400 and j["ok"] is False
        st, j = _json(srv, "GET", "/api/state?arm=BAD")
        assert st == 400 and j["ok"] is False
    finally:
        _stop(srv, th)


def test_yes_no_skip_resume_and_quit(tmp_path):
    srv, th, out = _start(tmp_path)
    try:
        _, j = _json(srv, "GET", "/api/state")
        sid = j["slot"]["slot_id"]
        st, j = _json(srv, "POST", "/api/judgment", {"slot_id": sid, "judgment": True})
        assert st == 200 and j["progress"]["answered"] == 1
        rec = json.loads(out.read_text().splitlines()[0])
        assert rec["judgment"] is True and rec["expert_signoff"] is False and rec["schema_version"] == mj.SCHEMA
        # 已保存槽自动跳过
        _, j = _json(srv, "GET", "/api/state")
        assert j["slot"]["slot_id"] != sid
        sid2 = j["slot"]["slot_id"]
        st, j = _json(srv, "POST", "/api/judgment", {"slot_id": sid2, "judgment": False})
        assert st == 200 and j["progress"]["answered"] == 2
        sid3 = j["slot"]["slot_id"]
        st, j = _json(srv, "POST", "/api/skip", {"slot_id": sid3})
        assert st == 200 and j["progress"]["session_skipped"] == 1
        st, j = _json(srv, "POST", "/api/quit", {})
        assert st == 200 and "已回答 2/120" in j["summary"]
        assert len(out.read_text().splitlines()) == 2
    finally:
        _stop(srv, th)


def test_api_type_and_error_contract(tmp_path):
    srv, th, out = _start(tmp_path)
    try:
        _, j = _json(srv, "GET", "/api/state"); sid = j["slot"]["slot_id"]
        assert _json(srv, "POST", "/api/judgment", {"slot_id": sid, "judgment": 1})[0] == 400
        assert _json(srv, "POST", "/api/judgment", {"slot_id": sid, "judgment": True, "extra": 1})[0] == 400
        assert _json(srv, "POST", "/api/judgment", {"slot_id": [], "judgment": True})[0] == 400
        st, _, data = _req(srv, "POST", "/api/judgment", b'{"slot_id":"x","judgment":NaN}')
        assert st == 400 and b"NaN" in data
        assert _json(srv, "POST", "/api/judgment", {"slot_id": "bad", "judgment": True})[0] == 400
        assert _json(srv, "POST", "/api/nope", {})[0] == 404
        assert _req(srv, "PUT", "/api/state", {})[0] == 405
        assert not out.exists()
    finally:
        _stop(srv, th)


def test_duplicate_and_concurrent_same_slot(tmp_path):
    srv, th, out = _start(tmp_path)
    try:
        _, j = _json(srv, "GET", "/api/state"); sid = j["slot"]["slot_id"]
        assert _json(srv, "POST", "/api/judgment", {"slot_id": sid, "judgment": True})[0] == 200
        assert _json(srv, "POST", "/api/judgment", {"slot_id": sid, "judgment": False})[0] == 400
        # 并发另一槽：只允许一个成功，另一个重复/错误
        _, j = _json(srv, "GET", "/api/state"); sid2 = j["slot"]["slot_id"]
        results = []
        def go(v):
            st, _ = _json(srv, "POST", "/api/judgment", {"slot_id": sid2, "judgment": v}); results.append(st)
        ts = [threading.Thread(target=go, args=(v,)) for v in (True, False)]
        [t.start() for t in ts]; [t.join() for t in ts]
        assert sorted(results) == [200, 400]
        assert len(out.read_text().splitlines()) == 2
    finally:
        _stop(srv, th)


def test_save_failure_hard_stop(tmp_path, monkeypatch):
    srv, th, out = _start(tmp_path)
    try:
        _, j = _json(srv, "GET", "/api/state"); sid = j["slot"]["slot_id"]
        monkeypatch.setattr(mj, "_append", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
        st, j = _json(srv, "POST", "/api/judgment", {"slot_id": sid, "judgment": True})
        assert st == 500 and j["ok"] is False
        # 后续保存也停止
        _, j2 = _json(srv, "GET", "/api/state")
        st, j = _json(srv, "POST", "/api/judgment", {"slot_id": j2["slot"]["slot_id"], "judgment": True})
        assert st == 500
        assert not out.exists()
    finally:
        _stop(srv, th)


def test_startup_rejects_bad_output_and_host(tmp_path):
    with pytest.raises(ValueError):
        web.serve(tmp_path / "x", "10.0.0.1", 0)
    link = tmp_path / "link"; link.symlink_to(tmp_path / "target")
    with pytest.raises(ValueError):
        web.serve(link, "127.0.0.1", 0)
    with pytest.raises(ValueError):
        web.serve(Path("eval/src/benchmark/data/__web_forbidden__.jsonl"), "127.0.0.1", 0)


def _req_host(srv, method, path, host, body=None):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    raw = None if body is None else json.dumps(body).encode()
    c.putrequest(method, path, skip_host=True)
    c.putheader("Host", host)
    if raw is not None:
        c.putheader("Content-Type", "application/json")
        c.putheader("Content-Length", str(len(raw)))
    c.endheaders(raw)
    r = c.getresponse(); data = r.read(); c.close()
    return r.status, data


def test_lan_explicit_bind_host_validation(tmp_path):
    out = tmp_path / "lan.jsonl"
    srv = web.serve(out, "0.0.0.0", 0)
    th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
    try:
        st, data = _req_host(srv, "GET", "/", "192.168.2.157:8766")
        assert st == 200 and "局域网临时模式".encode() in data
        html = data.decode()
        assert html.count("<script>") == html.count("</script>") == 1
        assert html.index("局域网临时模式") < html.index("<script>")
        assert html.split("<script>", 1)[1].lstrip().startswith("const $=")
        st, data = _req_host(srv, "GET", "/api/state", "192.168.2.157:8766")
        assert st == 200 and json.loads(data)["ok"]
        j = json.loads(data); sid = j["slot"]["slot_id"]
        st, data = _req_host(srv, "POST", "/api/judgment", "192.168.2.157:8766", {"slot_id": sid, "judgment": True})
        assert st == 200 and json.loads(data)["progress"]["answered"] == 1
        # 明显外部/恶意 Host 拒绝
        assert _req_host(srv, "GET", "/api/state", "evil.example.com")[0] == 400
        assert _req_host(srv, "GET", "/api/state", "bad host")[0] == 400
        assert _req_host(srv, "GET", "/api/state", "127.0.0.1")[0] == 200
    finally:
        _stop(srv, th)


def test_loopback_mode_rejects_lan_host_and_other_binds_rejected(tmp_path):
    srv, th, out = _start(tmp_path)
    try:
        assert _req_host(srv, "GET", "/api/state", "192.168.2.157:8766")[0] == 400
        assert _req_host(srv, "GET", "/", "192.168.2.157:8766")[0] == 400
    finally:
        _stop(srv, th)
    for host in ("192.168.2.157", "example.com", "8.8.8.8"):
        with pytest.raises(ValueError):
            web.serve(tmp_path / "x.jsonl", host, 0)
