"""One SQLite file holds everything: documents, chunks, keyword index (FTS5) and vectors."""
import csv
import hashlib
import json
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from . import config, parsing, providers

SCHEMA_VERSION = "1"  # raise this after changing parsing, so every file is re-read
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, file TEXT UNIQUE, fingerprint TEXT, policy TEXT, insurer TEXT,
  type TEXT, effective TEXT, aliases TEXT, pages INTEGER, warnings TEXT);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id INTEGER, kind TEXT, section TEXT, page INTEGER, text TEXT, vec BLOB);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(section, text, tokenize='porter unicode61');
"""
_ingest_lock = threading.Lock()
_cache: dict = {}


@contextmanager
def connect():
    config.data_dir().mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.index_path(), timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(SCHEMA)
        with con:
            yield con
    finally:
        con.close()


def _meta(con, key: str) -> str | None:
    row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def _read_metadata() -> dict[str, dict]:
    path = config.policies_dir() / "metadata.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {(r.get("file") or "").strip(): {k: (v or "").strip() for k, v in r.items() if k}
                for r in csv.DictReader(f)}


def _files() -> list[Path]:
    d = config.policies_dir()
    d.mkdir(parents=True, exist_ok=True)
    return sorted(p for p in d.rglob("*") if p.suffix.lower() in parsing.SUPPORTED and not p.name.startswith(("~", ".")))


def _delete(con, doc_id: int):
    con.execute("DELETE FROM fts WHERE rowid IN (SELECT id FROM chunks WHERE doc_id=?)", (doc_id,))
    con.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
    con.execute("DELETE FROM docs WHERE id=?", (doc_id,))


def ingest(log=print) -> dict:
    """Make the index match the policies folder. Unchanged files are skipped."""
    with _ingest_lock:
        return _ingest(log)


def _ingest(log) -> dict:
    space = providers.embed_id()
    metadata = _read_metadata()
    result = {"added": [], "unchanged": [], "removed": [], "failed": {}, "warnings": {}}
    files = {p.relative_to(config.policies_dir()).as_posix(): p for p in _files()}

    with connect() as con:
        known = {r["file"]: dict(r) for r in con.execute("SELECT * FROM docs")}
        for name in set(known) - set(files):
            _delete(con, known[name]["id"])
            result["removed"].append(name)

    for name, path in files.items():
        m = metadata.get(name, {})
        fp = hashlib.sha256(path.read_bytes() + json.dumps([m, space, SCHEMA_VERSION], sort_keys=True).encode()).hexdigest()
        if name in known and known[name]["fingerprint"] == fp:
            result["unchanged"].append(name)
            continue
        policy = m.get("policy") or re.sub(r"[_\-]+", " ", path.stem).strip()
        try:
            parsed = parsing.parse(path)
            vecs = None
            if parsed.chunks:
                vecs = providers.embed([c.text for c in parsed.chunks],
                                       [f"{policy} - {c.section}" for c in parsed.chunks])
        except Exception as e:  # one broken file must not stop the rest
            result["failed"][name] = str(e)[:300]
            log(f"FAILED  {name}: {e}")
            continue
        with connect() as con:
            if name in known:
                _delete(con, known[name]["id"])
            doc_id = con.execute(
                "INSERT INTO docs(file,fingerprint,policy,insurer,type,effective,aliases,pages,warnings) VALUES(?,?,?,?,?,?,?,?,?)",
                (name, fp, policy, m.get("insurer", ""), m.get("type", ""), m.get("effective", ""),
                 m.get("aliases", ""), parsed.pages, json.dumps(parsed.warnings))).lastrowid
            for i, c in enumerate(parsed.chunks):
                cid = con.execute("INSERT INTO chunks(doc_id,kind,section,page,text,vec) VALUES(?,?,?,?,?,?)",
                                  (doc_id, c.kind, c.section, c.page, c.text,
                                   vecs[i].tobytes() if vecs is not None else None)).lastrowid
                con.execute("INSERT INTO fts(rowid,section,text) VALUES(?,?,?)", (cid, c.section, c.text))
        result["added"].append(name)
        if parsed.warnings:
            result["warnings"][name] = parsed.warnings
        log(f"indexed {name}: {len(parsed.chunks)} chunks" + "".join(f"\n  WARNING: {w}" for w in parsed.warnings))

    with connect() as con:
        con.execute("INSERT OR REPLACE INTO meta VALUES('version', ?)", (str(int(_meta(con, "version") or 0) + 1),))
        # Files that failed keep their old rows, whose vectors may be from an earlier model.
        if not result["failed"] or _meta(con, "space") is None:
            con.execute("INSERT OR REPLACE INTO meta VALUES('space', ?)", (space,))
    return result


def docs() -> list[dict]:
    with connect() as con:
        rows = con.execute("""SELECT d.*, (SELECT COUNT(*) FROM chunks c WHERE c.doc_id=d.id) AS chunks
                              FROM docs d ORDER BY policy""").fetchall()
    return [{**dict(r), "warnings": json.loads(r["warnings"] or "[]")} for r in rows]


def check_space():
    with connect() as con:
        space = _meta(con, "space")
    if space is not None and space != providers.embed_id():
        raise providers.ProviderError(
            f"The index was built with '{space}' but the settings now say '{providers.embed_id()}'. "
            "Run: python -m app.cli ingest")


def _filter(doc_ids, kinds):
    sql, args = "", []
    for col, vals in (("c.doc_id", doc_ids), ("c.kind", kinds)):
        if vals is not None:
            sql += f" AND {col} IN ({','.join('?' * len(vals))})"
            args += list(vals)
    return sql, args


def keyword_search(terms: list[str], limit: int, doc_ids=None, kinds=None) -> list[int]:
    if not terms:
        return []
    match = " OR ".join('"' + t.replace('"', "") + '"' for t in terms)
    where, args = _filter(doc_ids, kinds)
    with connect() as con:
        rows = con.execute(
            f"SELECT c.id FROM fts JOIN chunks c ON c.id=fts.rowid WHERE fts MATCH ?{where} "
            "ORDER BY bm25(fts, 1.5, 1.0) LIMIT ?", [match, *args, limit]).fetchall()
    return [r["id"] for r in rows]


def _matrix():
    """All vectors in memory; reloaded only when the index changes. Fine to ~200k chunks."""
    with connect() as con:
        key = (str(config.index_path()), _meta(con, "version"))
        if _cache.get("key") != key:
            rows = con.execute("SELECT id, doc_id, kind, vec FROM chunks WHERE vec IS NOT NULL").fetchall()
            _cache.update(key=key, ids=np.array([r["id"] for r in rows]), docs=np.array([r["doc_id"] for r in rows]),
                          kinds=np.array([r["kind"] for r in rows]),
                          vecs=np.stack([np.frombuffer(r["vec"], np.float32) for r in rows]) if rows else None)
        return dict(_cache)


def vector_search(q: np.ndarray, limit: int, doc_ids=None, kinds=None) -> list[int]:
    m = _matrix()
    if m["vecs"] is None:
        return []
    keep = np.ones(len(m["ids"]), bool)
    if doc_ids is not None:
        keep &= np.isin(m["docs"], list(doc_ids))
    if kinds is not None:
        keep &= np.isin(m["kinds"], list(kinds))
    idx = np.flatnonzero(keep)
    scores = m["vecs"][idx] @ q
    return [int(i) for i in m["ids"][idx[np.argsort(-scores)[:limit]]]]


def get_chunks(ids: list[int]) -> list[dict]:
    if not ids:
        return []
    with connect() as con:
        rows = con.execute(
            f"""SELECT c.id, c.doc_id, c.kind, c.section, c.page, c.text, d.policy, d.insurer, d.type, d.effective, d.file
                FROM chunks c JOIN docs d ON d.id=c.doc_id WHERE c.id IN ({','.join('?' * len(ids))})""", ids).fetchall()
    by_id = {r["id"]: dict(r) for r in rows}
    return [by_id[i] for i in ids if i in by_id]
