"""HTTP API and web page."""
import hmac
import re
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import config, parsing, providers, rag, store


def auth(x_api_key: str = Header(default="")):
    want = config.env("APP_API_KEY")
    if want and not hmac.compare_digest(x_api_key.encode(), want.encode()):
        raise HTTPException(401, "Wrong or missing X-API-Key header")


app = FastAPI(title="Policy coverage search", version="1.0")
secured = [Depends(auth)]


@app.exception_handler(providers.ProviderError)
def provider_error(_: Request, e: providers.ProviderError):
    return JSONResponse({"detail": str(e)}, status_code=503)


class Ask(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    policy_ids: list[int] | None = None
    k: int | None = Field(default=None, ge=1, le=30)


@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/policies", dependencies=secured)
def policies():
    return {"policies": store.docs(), "llm": f"{config.llm_provider()}:{providers.llm_model()}".rstrip(":"),
            "embeddings": providers.embed_id()}


@app.post("/api/ask", dependencies=secured)
def ask(body: Ask):
    return rag.ask(body.question, body.policy_ids, body.k)


@app.post("/api/search", dependencies=secured)
def search(body: Ask):
    """Retrieval only, without an answer model. Useful as a tool for a voice or chat agent."""
    return rag.retrieve(body.question, body.policy_ids, body.k)


@app.post("/api/upload", dependencies=secured)
def upload(file: UploadFile):
    name = re.sub(r"[^\w .()-]", "_", Path((file.filename or "").replace("\\", "/")).name).strip(". ")
    if Path(name).suffix.lower() not in parsing.SUPPORTED:
        raise HTTPException(400, f"Use one of: {', '.join(sorted(parsing.SUPPORTED))}")
    data = file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {config.MAX_UPLOAD_MB} MB")
    config.policies_dir().mkdir(parents=True, exist_ok=True)
    target = config.policies_dir() / name
    if target.exists():
        raise HTTPException(409, f"{name} already exists. Replace it in the policies folder, then re-index.")
    target.write_bytes(data)
    result = store.ingest(log=lambda *_: None)
    if name in result["failed"]:
        target.unlink()
        raise HTTPException(422, f"Could not index {name}: {result['failed'][name]}")
    return result


@app.post("/api/reindex", dependencies=secured)
def reindex():
    return store.ingest(log=lambda *_: None)


@app.get("/api/files/{doc_id}", dependencies=secured)
def source_file(doc_id: int):
    doc = next((d for d in store.docs() if d["id"] == doc_id), None)
    path = config.policies_dir() / doc["file"] if doc else None
    if not path or not path.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(path, filename=path.name, content_disposition_type="inline")
