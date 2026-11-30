"""Gaps found by the real-api-uploads spec (.kiro/specs/real-api-uploads, tasks 2 to 9).

Each test covers a requirement that had no test when the spec was written after the code.
The database tests reuse the upload fixtures of test_real_uploads.py.
"""
import importlib.util
import json
import uuid
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import real_api
from realdb import create_database
from test_real_api import check
from test_real_uploads import drop_first, env, db, get, to_scanned, upload  # noqa: F401  (fixtures)


def _sql(dsn, query, args=()):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        cur = conn.execute(query, args)
        return cur.fetchall() if cur.description else None


def _to_ready_with_event(env, content):
    """A ready upload with one hand-made event, since the 500-packet fixture trips no detector."""
    client = env["client"]
    rid = to_scanned(env, content)
    client.post(f"/api/recordings/{rid}/process", json={"stream_id": "s1"})
    env["uploads"].run_pending_once()
    assert get(client, rid)["status"] == "ready"
    icao, = _sql(env["dsn"], "SELECT icao24 FROM telemetry WHERE raw_ref LIKE %s GROUP BY icao24 "
                             "ORDER BY count(*) DESC LIMIT 1", (rid + ":%",))[0]
    rows = _sql(env["dsn"], "SELECT ts, raw_ref FROM telemetry WHERE icao24 = %s AND raw_ref LIKE %s "
                            "ORDER BY ts LIMIT 3", (icao, rid + ":%"))
    _sql(env["dsn"], "INSERT INTO events (id, type, icao24, start_ts, end_ts, raw_refs) "
                     "VALUES (%s, 'holding', %s, %s, %s, %s)",
         (str(uuid.uuid4()), icao, rows[0][0], rows[-1][0], [r[1] for r in rows]))
    return rid, icao


def _stream_text(client, **params):
    with client.stream("GET", "/api/stream", params=params) as r:
        assert r.status_code == 200
        return r.read().decode()


# ---------- task 2: a recording that is not ready has no data ----------

@pytest.mark.db
@pytest.mark.parametrize("status", ["storing", "failed"])
def test_a_recording_that_is_not_ready_has_no_data(env, monkeypatch, status):
    """Contract RecordingFilter: an unknown or not-ready recording has no data (empty lists, 404 for tracks)."""
    monkeypatch.setenv("FLIGHTMIND_STREAM_DELAY", "0")
    client = env["client"]
    rid, icao = _to_ready_with_event(env, drop_first(11))
    assert len(client.get("/api/events", params={"recording": rid}).json()) == 1
    assert client.get(f"/api/tracks/{icao}", params={"recording": rid}).status_code == 200
    assert "event: event" in _stream_text(client, recording=rid)

    _sql(env["dsn"], "UPDATE uploads SET status = %s WHERE id = %s", (status, rid))  # rows are already stored
    assert rid not in client.get("/api/meta").json()["recordings"]
    assert client.get("/api/events", params={"recording": rid}).json() == []
    assert client.get(f"/api/tracks/{icao}", params={"recording": rid}).status_code == 404
    assert "event:" not in _stream_text(client, recording=rid)
    assert all(not e["raw_refs"][0].startswith(rid + ":") for e in client.get("/api/events").json())


# ---------- task 3: processing stages and progress while the job runs ----------

@pytest.mark.db
def test_status_and_progress_move_through_the_stages_while_the_job_runs(env, monkeypatch):
    client, uploads = env["client"], env["uploads"]
    seen = []

    def runner(path, recording_id, dsn, on_progress=None, recording_date=None):
        def step(stage, done, total):
            on_progress(stage, done, total)
            rec = get(client, recording_id)
            seen.append((rec["status"], rec["progress"]))

        step("decoding", 0, 10)
        step("detecting", 5, 10)
        step("detecting", 6, 10)  # same stage within 0.5 s and not done: not written
        step("not_a_stage", 7, 10)  # ignored
        step("storing", 10, 10)
        return {"raw_records": 10}

    monkeypatch.setattr(uploads, "runner", runner)
    rid = to_scanned(env, drop_first(12))
    assert client.post(f"/api/recordings/{rid}/process", json={"stream_id": "s1"}).json()["progress"] is None
    uploads.run_pending_once()
    progress = lambda done: {"records_done": done, "records_total": 10}  # noqa: E731
    assert seen == [
        ("decoding", progress(0)),
        ("detecting", progress(5)),
        ("detecting", progress(5)),
        ("detecting", progress(5)),
        ("storing", progress(10)),
    ]
    rec = get(client, rid)
    assert rec["status"] == "ready" and rec["progress"] == progress(10) and rec["record_count"] == 10


# ---------- task 4: upload refusals that had no test ----------

@pytest.mark.db
def test_upload_refusals(env, monkeypatch):
    client = env["client"]
    rid, r = upload(client, drop_first(13))
    assert r.status_code == 202
    assert client.put(f"/api/recordings/{rid}/parts/0", content=b"x").status_code == 409  # no longer uploading
    assert client.post(f"/api/recordings/{rid}/complete").status_code == 409

    for method, path in (("get", ""), ("put", "/parts/0"), ("post", "/complete")):
        assert getattr(client, method)(f"/api/recordings/rnope000000{path}").status_code == 404, path
    assert client.post("/api/recordings/rnope000000/process", json={"stream_id": "s1"}).status_code == 404

    _, r = upload(client, drop_first(14), filename="capture.atx")  # a pcap named like a raw file
    assert r.status_code == 415 and "name it .pcap" in r.json()["detail"]

    from real_api import uploads

    monkeypatch.setattr(uploads.shutil, "disk_usage", lambda _p: namedtuple("Usage", "total used free")(1, 1, 0))
    r = client.post("/api/recordings", json={"filename": "a.pcap", "size_bytes": 10})
    assert r.status_code == 413 and "disk space" in r.json()["detail"]


# ---------- task 5: recipe, quarantine and preview from scanned on ----------

@pytest.mark.db
@pytest.mark.parametrize("status", ["queued", "detecting"])
def test_recipe_quarantine_and_preview_work_while_queued_or_processing(env, status):
    client = env["client"]
    rid = to_scanned(env, drop_first(15))
    scanned = client.get(f"/api/recordings/{rid}/recipe").json()
    assert client.post(f"/api/recordings/{rid}/process", json={"stream_id": "s1"}).status_code == 202
    _sql(env["dsn"], "UPDATE uploads SET status = %s WHERE id = %s", (status, rid))

    r = client.get(f"/api/recordings/{rid}/recipe")
    assert r.status_code == 200
    check(r.json(), "/api/recordings/{id}/recipe")
    assert r.json() == scanned and r.json()["stored_bytes"] is None and r.json()["ratio"] is None
    assert client.get(f"/api/recordings/{rid}/quarantine").status_code == 200
    assert client.get(f"/api/recordings/{rid}/preview", params={"stream": "s1"}).status_code == 200
    assert client.get(f"/api/recordings/{rid}/export").status_code == 409


# ---------- task 6: one worker per process, and a startup that survives a database not up yet ----------

def test_one_worker_per_process_and_the_off_switch(monkeypatch):
    from real_api import uploads

    uploads.stop_worker()
    recovered = []
    monkeypatch.setattr(uploads, "recover", lambda: recovered.append(1))
    monkeypatch.setattr(uploads, "_loop", lambda: uploads._stop.wait(10))

    monkeypatch.setenv("FLIGHTMIND_UPLOAD_WORKER", "off")
    uploads.ensure_worker()
    assert uploads._worker is None and recovered == []

    monkeypatch.setenv("FLIGHTMIND_UPLOAD_WORKER", "on")
    try:
        uploads.ensure_worker()
        first = uploads._worker
        uploads.ensure_worker()
        assert uploads._worker is first and first.is_alive() and recovered == [1]
    finally:
        uploads.stop_worker()
    assert not first.is_alive()


def test_startup_goes_on_when_the_worker_cannot_start(monkeypatch):
    from real_api import uploads
    from real_api.app import app

    calls = []

    def broken():
        calls.append(1)
        raise RuntimeError("database not up")

    monkeypatch.setattr(uploads, "ensure_worker", broken)
    monkeypatch.delenv("FLIGHTMIND_DSN", raising=False)
    with TestClient(app):
        pass
    assert calls == []  # no DSN: no worker
    monkeypatch.setenv("FLIGHTMIND_DSN", "postgresql://nobody@127.0.0.1:1/none")
    with TestClient(app) as client:
        assert client.get("/api/meta").status_code == 503  # the app still answers
    assert calls == [1]


# ---------- task 7: CORS ----------

def _app_with_cors(monkeypatch, origins):
    """A fresh copy of real_api.app, since FLIGHTMIND_CORS_ORIGINS is read when the module loads."""
    monkeypatch.setenv("FLIGHTMIND_CORS_ORIGINS", origins)
    monkeypatch.delenv("FLIGHTMIND_DSN", raising=False)
    path = Path(real_api.__file__).parent / "app.py"
    spec = importlib.util.spec_from_file_location("real_api._cors_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return TestClient(module.app)


def _preflight(client, origin):
    return client.options("/api/events", headers={"Origin": origin, "Access-Control-Request-Method": "GET"})


def test_cors_allows_only_the_listed_origins(monkeypatch):
    client = _app_with_cors(monkeypatch, " https://a.example ,https://b.example")
    r = _preflight(client, "https://a.example")
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "https://a.example"
    assert "access-control-allow-origin" not in _preflight(client, "https://evil.example").headers
    r = client.get("/api/events", headers={"Origin": "https://b.example"})
    assert r.status_code == 503 and r.headers["access-control-allow-origin"] == "https://b.example"


def test_no_cors_origins_means_same_origin_only(monkeypatch):
    client = _app_with_cors(monkeypatch, "")
    assert "access-control-allow-origin" not in _preflight(client, "https://a.example").headers
    assert "access-control-allow-origin" not in client.get("/api/events", headers={"Origin": "https://a.example"}).headers


# ---------- task 8: /api/ask on the real API ----------

def test_real_ask_checks_length_and_rate_and_passes_the_recording(monkeypatch):
    import real_api.app as app_mod
    from agent.guard import AskGuard

    asked = []

    async def fake_answer(question, api_app, recording_id=None):
        asked.append((question, recording_id))
        return {"answer_md": "Not enough evidence.", "citations": [], "tool_calls": [], "status": "not_enough_evidence"}

    monkeypatch.setattr(app_mod, "agent_enabled", lambda: True)
    monkeypatch.setattr(app_mod, "answer_question", fake_answer)
    monkeypatch.setattr(app_mod, "_guard", AskGuard(per_minute=2, per_day=100))
    client = TestClient(app_mod.app)

    assert client.post("/api/ask", json={"question": "x" * 501}).status_code == 422
    r = client.post("/api/ask", json={"question": "Any holding?", "recording_id": "r0123456789"})
    assert r.status_code == 200
    check(r.json(), "/api/ask", "post")
    assert client.post("/api/ask", json={"question": "Any go-around?"}).status_code == 200
    assert client.post("/api/ask", json={"question": "And now?"}).status_code == 429
    assert asked == [("Any holding?", "r0123456789"), ("Any go-around?", None)]


# ---------- task 9: read endpoint cases with hand-made rows ----------

@pytest.fixture(scope="module")
def bare_db():
    dsn, drop = create_database()
    yield dsn
    drop()


@pytest.mark.db
def test_compression_404_with_no_data_since_filter_and_a_missing_raw_file(bare_db, tmp_path, monkeypatch):
    monkeypatch.setenv("FLIGHTMIND_DSN", bare_db)
    monkeypatch.setenv("FLIGHTMIND_REPORT_DIR", str(tmp_path))
    from real_api.app import app

    client = TestClient(app)
    _sql(bare_db, "INSERT INTO recording_files (id, uri, sha256, size_bytes) VALUES "
                  "('empty0', %s, 'x', 0), ('gone0', %s, 'y', 100)",
         (str(tmp_path / "empty0.pcap"), str(tmp_path / "gone0.pcap")))
    (tmp_path / "empty0.compression.json").write_text(json.dumps({"raw_bytes": 0, "stored_bytes": 0}), encoding="utf-8")
    r = client.get("/api/compression/empty0")
    assert r.status_code == 404 and "no data yet" in r.json()["detail"]
    assert client.get("/api/compression/gone0").status_code == 404  # no report

    t0 = datetime(2026, 11, 14, 8, 0, tzinfo=timezone.utc)
    ids = [str(uuid.uuid4()), str(uuid.uuid4())]
    for i, event_id in enumerate(ids):
        start = t0 + timedelta(minutes=10 * i)
        _sql(bare_db, "INSERT INTO events (id, type, icao24, start_ts, end_ts, raw_refs) "
                      "VALUES (%s, 'holding', 'ABC123', %s, %s, %s)",
             (event_id, start, start + timedelta(minutes=5), [f"gone0:{i + 1}"]))
    since = (t0 + timedelta(minutes=10)).isoformat()
    assert [e["id"] for e in client.get("/api/events", params={"recording": "gone0"}).json()] == ids
    assert [e["id"] for e in client.get("/api/events", params={"recording": "gone0", "since": since}).json()] == ids[1:]

    r = client.get("/api/raw/gone0:1")
    assert r.status_code == 404 and "no longer on this server" in r.json()["detail"]
