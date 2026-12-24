"""No network or API key needed: model calls go to a local fake server."""
import json
import re
import shutil
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import parsing, providers, rag, server, store

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "policies"
SAMPLE_FILES = ["oasis_health.pdf", "cedar_care.pdf", "voyager_travel.pdf", "metadata.csv"]
ENV = ["GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "LLM_PROVIDER", "LLM_MODEL", "EMBED_PROVIDER",
       "EMBED_MODEL", "EMBED_DIM", "APP_API_KEY", "GEMINI_BASE_URL", "ANTHROPIC_BASE_URL", "OPENAI_BASE_URL"]


@pytest.fixture
def data(tmp_path, monkeypatch):
    for name in ENV:
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    (tmp_path / "policies").mkdir()
    for f in SAMPLE_FILES:
        shutil.copy(SAMPLES / f, tmp_path / "policies")
    return tmp_path


@pytest.fixture
def indexed(data):
    assert not store.ingest(log=lambda *_: None)["failed"]
    return data


def reply(status="covered", answer="x", source=1, quote="x", conditions=()):
    return json.dumps({"status": status, "answer": answer, "conditions": list(conditions),
                       "citations": [{"source": source, "quote": quote}]})


def use_llm(monkeypatch, *replies):
    calls, queue = [], list(replies)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setattr(providers, "complete", lambda s, p: (calls.append(p), queue.pop(0))[1])
    return calls


# ---------- parsing ----------

def test_table_rows_keep_plan_names_and_merged_cells():
    texts = [c.text for c in parsing.parse(SAMPLES / "oasis_health.pdf").chunks]
    assert any("Maternity - normal delivery | Basic: AED 7,000 | Silver: AED 10,000 | Gold: AED 20,000" in t for t in texts)
    surgery = next(t for t in texts if "Surgery and intensive care" in t)
    assert surgery.count("Covered in full") == 3


def test_one_line_exclusions_stay_in_the_exclusions_section():
    c = next(c for c in parsing.parse(SAMPLES / "oasis_health.pdf").chunks if "Hearing aids" in c.text)
    assert c.kind == "exclusion" and c.section == "5 General exclusions"


def test_numbered_items_stay_under_an_unnumbered_exclusions_title(tmp_path):
    p = tmp_path / "x.md"
    p.write_text("# My policy\n# Benefits\nWe pay for surgery.\n# Exclusions\n1. Cosmetic surgery\n2. Dental care\nNo dental care is paid.\n# Claims\nSend forms.")
    chunks = parsing.parse(p).chunks
    assert all(c.kind == "exclusion" for c in chunks if "osmetic" in c.text or "No dental" in c.text)
    assert next(c for c in chunks if "Send forms" in c.text).section == "Claims"


def test_page_footers_are_removed():
    for f in SAMPLE_FILES[:3]:
        assert not any("FICTIONAL SAMPLE" in c.text for c in parsing.parse(SAMPLES / f).chunks)


def test_table_split_over_pages_keeps_its_header():
    header, _ = parsing.table_rows([["Benefit", "Gold"], ["Dental", "AED 10"]])
    assert parsing.table_rows([["Optical", "AED 20"]], header)[1] == ["Benefit: Optical | Gold: AED 20"]


def test_docx(tmp_path):
    import docx
    d = docx.Document()
    d.add_heading("Benefits", 1)
    t = d.add_table(rows=2, cols=2)
    for cell, text in zip([c for r in t.rows for c in r.cells], ["Benefit", "Gold", "Dental", "AED 900"]):
        cell.text = text
    d.save(tmp_path / "a.docx")
    c = parsing.parse(tmp_path / "a.docx").chunks[0]
    assert (c.section, c.text) == ("Benefits", "Benefit: Dental | Gold: AED 900")


def test_scanned_pdf_gives_a_warning(tmp_path):
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(str(tmp_path / "scan.pdf"))
    c.rect(10, 10, 100, 100)
    c.save()
    assert "scanned" in parsing.parse(tmp_path / "scan.pdf").warnings[0]


# ---------- index ----------

def test_ingest_is_incremental(indexed):
    assert len(store.ingest(log=lambda *_: None)["unchanged"]) == 3
    (indexed / "policies" / "cedar_care.pdf").unlink()
    assert store.ingest(log=lambda *_: None)["removed"] == ["cedar_care.pdf"]
    assert not store.keyword_search(["chemotherapy"], 5)


def test_one_broken_file_does_not_stop_the_rest(data):
    (data / "policies" / "bad.pdf").write_bytes(b"not a pdf")
    r = store.ingest(log=lambda *_: None)
    assert list(r["failed"]) == ["bad.pdf"] and len(r["added"]) == 3


# ---------- retrieval ----------

def test_named_policy_limits_the_search(indexed):
    r = rag.retrieve("Is pregnancy covered by Cedar Care?")
    assert r["scope"] == ["Cedar Care"] and {c["policy"] for c in r["chunks"]} == {"Cedar Care"}


def test_exclusions_and_waiting_periods_always_come_along(indexed):
    r = rag.retrieve("Oasis dental benefit", k=1)
    assert {"waiting_period", "exclusion"} & {c["kind"] for c in r["chunks"]}


def test_odd_input_does_not_crash(indexed):
    for q in ['"; DROP TABLE docs; --', "NEAR(a b) OR *", "؟ هل الحمل مغطى", "??"]:
        rag.retrieve(q)


# ---------- answers ----------

def first_source(q):
    return rag.retrieve(q)["chunks"][0]


Q = "How much does Oasis Gold pay for a normal delivery?"


def test_verified_answer(indexed, monkeypatch):
    use_llm(monkeypatch, "```json\n" + reply("conditional", "Gold pays AED 20,000.", 1, "Gold: AED 20,000") + "\n```")
    r = rag.ask(Q)
    assert r["verified"] and r["status"] == "conditional" and r["citations"][0]["page"] == 1


@pytest.mark.parametrize("bad", [
    reply(answer="Gold pays AED 25,000.", quote="Gold: AED 20,000"),   # invented figure
    reply(answer="Gold pays AED 20,000.", quote="Gold pays all costs"),  # invented quote
    reply(answer="Gold pays AED 20,000.", source=99),                  # invented source
    "Sorry, no JSON here",
])
def test_unsupported_answers_are_withheld(indexed, monkeypatch, bad):
    calls = use_llm(monkeypatch, bad, bad)
    r = rag.ask(Q)
    assert r["status"] == "unverified" and not r["verified"] and r["problems"]
    assert "25,000" not in r["answer"] and len(calls) == 2


def test_retry_can_fix_an_answer(indexed, monkeypatch):
    use_llm(monkeypatch, "oops", reply(answer="AED 20,000", quote="Gold: AED 20,000"))
    assert rag.ask(Q)["verified"]


def test_without_a_model_passages_are_returned(indexed):
    r = rag.ask(Q)
    assert r["status"] == "passages_only" and r["sources"]


# ---------- real SDKs against a fake server ----------

@pytest.fixture
def fake_api():
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body))
            blocks = re.findall(r"\[(\d+)\] Policy:(.*?)(?=\[\d+\] Policy:|$)", json.dumps(body))
            n = next((int(i) for i, t in blocks if "Gold: AED 20,000" in t), 1)
            text = reply("conditional", "Gold pays AED 20,000.", n, "Gold: AED 20,000")
            if "mbed" in self.path:
                reqs = body["requests"]
                out = {"embeddings": [{"values": self.vec(r["content"]["parts"][0]["text"])} for r in reqs]}
            elif "generateContent" in self.path:
                out = {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}]}
            elif self.path.endswith("/messages"):
                out = {"id": "m", "type": "message", "role": "assistant", "model": "m", "stop_reason": "end_turn",
                       "stop_sequence": None, "content": [{"type": "text", "text": text}],
                       "usage": {"input_tokens": 1, "output_tokens": 1}}
            else:
                out = {"id": "c", "object": "chat.completion", "created": 1, "model": "m",
                       "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}]}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        @staticmethod
        def vec(t):  # toy meaning: "bariatric" and "stapled" point the same way
            t = t.lower()
            return [float("bariatric" in t or "stapled" in t), 0.1, 0.0, 0.05]

        def log_message(self, *_):
            pass

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}", seen
    s.shutdown()


def test_gemini_end_to_end(data, monkeypatch, fake_api):
    url, seen = fake_api
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("GEMINI_BASE_URL", url)
    r = store.ingest(log=lambda *_: None)
    assert not r["failed"], r
    assert rag.ask(Q)["verified"]
    embeds = [b for p, b in seen if "mbed" in p]
    assert embeds[0]["requests"][0]["content"]["parts"][0]["text"].startswith("title: ")
    assert embeds[-1]["requests"][0]["content"]["parts"][0]["text"].startswith("task: search result | query: ")
    # No word in common with the clause: only the vectors can find it.
    assert "Bariatric" in store.get_chunks(store.vector_search(providers.embed(["stapled"])[0], 1))[0]["text"]
    monkeypatch.setenv("EMBED_PROVIDER", "none")
    with pytest.raises(providers.ProviderError, match="ingest"):
        rag.retrieve("x-ray")


@pytest.mark.parametrize("name,suffix", [("anthropic", ""), ("openai", "/v1")])
def test_other_answer_models(indexed, monkeypatch, fake_api, name, suffix):
    pytest.importorskip(name)
    monkeypatch.setenv("LLM_PROVIDER", name)
    monkeypatch.setenv("LLM_MODEL", "m")
    monkeypatch.setenv(f"{name.upper()}_API_KEY", "k")
    monkeypatch.setenv(f"{name.upper()}_BASE_URL", fake_api[0] + suffix)
    assert rag.ask(Q)["verified"]


def test_local_embeddings_path(data, monkeypatch):
    class Fake:
        embed = query_embed = lambda self, texts: iter([np.array([len(t), 1.0]) for t in texts])
    monkeypatch.setenv("EMBED_PROVIDER", "local")
    monkeypatch.setattr(providers, "_local_model", lambda _: Fake())
    assert not store.ingest(log=lambda *_: None)["failed"]
    assert rag.retrieve("dental")["chunks"]


# ---------- API ----------

def test_api(indexed, monkeypatch):
    c = TestClient(server.app)
    assert c.get("/").status_code == 200
    pol = c.get("/api/policies").json()["policies"]
    assert len(pol) == 3
    assert c.post("/api/ask", json={"question": "dental", "policy_ids": [pol[0]["id"]]}).json()["sources"]
    assert c.get(f"/api/files/{pol[0]['id']}").headers["content-type"] == "application/pdf"
    up = c.post("/api/upload", files={"file": ("../../evil.txt", b"1 Benefits\nWe pay for unicorn rides.")})
    assert up.json()["added"] == ["evil.txt"] and (indexed / "policies" / "evil.txt").exists()
    assert "unicorn" in c.post("/api/search", json={"question": "unicorn"}).json()["chunks"][0]["text"]
    assert c.post("/api/upload", files={"file": ("a.exe", b"x")}).status_code == 400
    assert c.post("/api/upload", files={"file": ("evil.txt", b"x")}).status_code == 409
    monkeypatch.setenv("APP_API_KEY", "secret")
    assert c.get("/api/policies").status_code == 401
    assert c.get("/api/policies", headers={"X-API-Key": "secret"}).status_code == 200
