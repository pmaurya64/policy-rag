"""Command line: python -m app.cli ingest | ask "..." | search "..." | check | serve"""
import argparse
import sys

from . import config, providers, rag, store


def show_passages(chunks):
    for n, c in enumerate(chunks, 1):
        print(f"\n[{n}] {c['policy']} | {c['section']}" + (f" | p.{c['page']}" if c["page"] else "") + f" ({c['kind']})")
        print("    " + c["text"][:400])


def check() -> int:
    """Makes one real call to each configured provider."""
    ok = True
    print(f"Policies folder : {config.policies_dir()}")
    print(f"Indexed policies: {len(store.docs())}")
    print(f"Embeddings      : {providers.embed_id()}")
    if providers.embed_id() == "none":
        print("   OFF: keyword search only. Set EMBED_PROVIDER to gemini or local for search by meaning.")
    else:
        try:
            v = providers.embed(["Is maternity covered?", "Pregnancy and childbirth benefit", "Lost baggage"])
            good = v[0] @ v[1] > v[0] @ v[2]
            ok &= bool(good)
            print(f"   {'OK' if good else 'PROBLEM: similarity looks wrong'}: {v.shape[1]} dimensions")
        except providers.ProviderError as e:
            ok = False
            print(f"   FAILED: {e}")
    print(f"Answer model    : {config.llm_provider()} {providers.llm_model()}")
    if config.llm_provider() == "none":
        print("   OFF: returns passages only. Set an API key in .env for written answers.")
    else:
        try:
            print("   OK:", providers.complete('Reply only with JSON {"ok": true}', "Test. Reply in JSON.").strip()[:80])
        except providers.ProviderError as e:
            ok = False
            print(f"   FAILED: {e}")
    return 0 if ok else 1


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ingest", help="index new and changed files in data/policies")
    sub.add_parser("check", help="test the configured models")
    for name in ("ask", "search"):
        sub.add_parser(name).add_argument("question")
    s = sub.add_parser("serve", help="start the web page and API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    try:
        if a.cmd == "check":
            return check()
        if a.cmd == "ingest":
            r = store.ingest()
            print(f"Done: {len(r['added'])} indexed, {len(r['unchanged'])} unchanged, {len(r['removed'])} removed, {len(r['failed'])} failed")
            return 1 if r["failed"] else 0
        if a.cmd == "serve":
            import uvicorn
            uvicorn.run("app.server:app", host=a.host, port=a.port)
        elif a.cmd == "search":
            show_passages(rag.retrieve(a.question)["chunks"])
        else:
            r = rag.ask(a.question)
            print(f"[{r['status']}] {r['answer']}")
            for c in r["conditions"]:
                print(f"  - {c}")
            for c in r["citations"]:
                print(f"  > {c['policy']}, {c['section']}" + (f", p.{c['page']}" if c["page"] else "") + f': "{c["quote"]}"')
            for p in r["problems"]:
                print(f"  ! {p}")
            if not r["citations"]:
                show_passages(r["sources"][:5])
    except providers.ProviderError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
