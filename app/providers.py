"""Thin wrappers over the embedding and answer models. Add a provider by adding a function."""
import functools

import numpy as np

from . import config
from .config import env

BATCH = 50


class ProviderError(RuntimeError):
    """Readable message for a missing key, a bad model name or a failed API call."""


def _wrap(fn):
    @functools.wraps(fn)
    def inner(*a, **k):
        try:
            return fn(*a, **k)
        except ProviderError:
            raise
        except ImportError as e:
            raise ProviderError(f"Missing package: {e.name}. Run: pip install -r requirements-optional.txt") from e
        except Exception as e:
            raise ProviderError(f"{fn.__name__.strip('_')} call failed: {str(e)[:400]}") from e
    return inner


def _key(name: str) -> str:
    if not env(name):
        raise ProviderError(f"{name} is not set. Add it to the .env file.")
    return env(name)


@functools.lru_cache(maxsize=4)
def _gemini_client(key: str, base_url: str):
    from google import genai
    from google.genai import types
    opts = types.HttpOptions(timeout=60_000, base_url=base_url or None)
    return genai.Client(api_key=key, http_options=opts)


def gemini():
    return _gemini_client(_key("GEMINI_API_KEY"), env("GEMINI_BASE_URL"))


# ---------- embeddings ----------

def embed_id() -> str:
    """Identifies the vector space. Vectors from different ids must never be mixed."""
    p = config.embed_provider()
    if p == "gemini":
        return f"gemini:{env('EMBED_MODEL', 'gemini-embedding-2')}:{env('EMBED_DIM', '768')}"
    if p == "local":
        return f"local:{env('EMBED_MODEL', 'BAAI/bge-small-en-v1.5')}"
    if p == "none":
        return "none"
    raise ProviderError(f"Unknown EMBED_PROVIDER '{p}'. Use gemini, local or none.")


@_wrap
def _gemini_embed(texts: list[str]) -> list[list[float]]:
    from google.genai import types
    _, model, dim = embed_id().split(":")
    out = []
    for i in range(0, len(texts), BATCH):
        # gemini-embedding-2 merges a plain list into ONE vector; separate Content objects keep them apart.
        contents = [types.Content(parts=[types.Part.from_text(text=t)]) for t in texts[i:i + BATCH]]
        res = gemini().models.embed_content(
            model=model, contents=contents,
            config=types.EmbedContentConfig(output_dimensionality=int(dim)))
        out += [e.values for e in res.embeddings]
    if len(out) != len(texts):
        raise ProviderError(f"Expected {len(texts)} vectors, got {len(out)}")
    return out


@functools.lru_cache(maxsize=1)
def _local_model(name: str):
    from fastembed import TextEmbedding
    return TextEmbedding(name, cache_dir=str(config.data_dir() / "models"))


@_wrap
def _local_embed(texts: list[str], query: bool) -> list:
    m = _local_model(embed_id().split(":", 1)[1])
    return list(m.query_embed(texts) if query else m.embed(texts))


def embed(texts: list[str], titles: list[str] | None = None) -> np.ndarray | None:
    """Unit vectors, or None when embeddings are off. Pass titles for documents, omit for queries."""
    p = config.embed_provider()
    if embed_id() == "none":
        return None
    if p == "gemini":
        texts = ([f"title: {t} | text: {x}" for t, x in zip(titles, texts)] if titles
                 else [f"task: search result | query: {x}" for x in texts])
        vecs = _gemini_embed(texts)
    else:
        vecs = _local_embed([f"{t}\n{x}" for t, x in zip(titles, texts)] if titles else texts, query=not titles)
    v = np.asarray(vecs, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


# ---------- answer models ----------

DEFAULT_LLM = {"gemini": "gemini-3.8-flash", "anthropic": "claude-sonnet-5-6"}


def llm_model() -> str:
    return env("LLM_MODEL", DEFAULT_LLM.get(config.llm_provider(), ""))


@_wrap
def _gemini_answer(system: str, prompt: str) -> str:
    from google.genai import types
    res = gemini().models.generate_content(
        model=llm_model(), contents=prompt,
        config=types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json"))
    return res.text or ""


@_wrap
def _anthropic_answer(system: str, prompt: str) -> str:
    import anthropic
    client = anthropic.Anthropic(api_key=_key("ANTHROPIC_API_KEY"), timeout=60, base_url=env("ANTHROPIC_BASE_URL") or None)
    res = client.messages.create(model=llm_model(), max_tokens=4000, system=system,
                                 messages=[{"role": "user", "content": prompt}])
    return "".join(b.text for b in res.content if b.type == "text")


@_wrap
def _openai_answer(system: str, prompt: str) -> str:
    """OpenAI, or any compatible server (Azure, vLLM, Ollama) through OPENAI_BASE_URL."""
    import openai
    if not llm_model():
        raise ProviderError("Set LLM_MODEL in .env when LLM_PROVIDER=openai.")
    base = env("OPENAI_BASE_URL")
    client = openai.OpenAI(api_key=env("OPENAI_API_KEY") or ("local" if base else _key("OPENAI_API_KEY")),
                           base_url=base or None, timeout=120)
    res = client.chat.completions.create(
        model=llm_model(), response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}])
    return res.choices[0].message.content or ""


def complete(system: str, prompt: str) -> str:
    p = config.llm_provider()
    fn = {"gemini": _gemini_answer, "anthropic": _anthropic_answer, "openai": _openai_answer}.get(p)
    if not fn:
        raise ProviderError(f"Unknown LLM_PROVIDER '{p}'. Use gemini, anthropic, openai or none.")
    return fn(system, prompt)
