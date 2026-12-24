# Policy coverage search (RAG)

Ask "Is maternity covered on Gold?" and get an answer taken only from your policy documents, with the exact wording, section and page. It has a web page, an HTTP API and a command line.

The three policies in `data/policies` are **fictional samples**. Replace them with your own.

## Start it on any machine

You need Python 3.10+ **or** Docker.

| | |
|---|---|
| **Windows** | Double-click `run.bat` |
| **Mac / Linux** | `./run.sh` |
| **Docker** | `cp .env.example .env`, then `docker compose up --build` |

Open http://127.0.0.1:8000. API docs are at `/docs`.

It starts without any key, but then it only shows matching passages. For written answers and search by meaning:

1. Open `.env` and set `GEMINI_API_KEY=...` (create a key in Google AI Studio).
2. Start it again. The policies are re-indexed automatically.
3. Test the connection: `.venv/bin/python -m app.cli check` (Windows: `.venv\Scripts\python -m app.cli check`).

Below, `python` means the one inside `.venv`.

## Add your policies

1. Put PDF, DOCX, TXT or MD files in `data/policies` (or use "Add a policy file" on the page).
2. Describe them in `data/policies/metadata.csv`:

   ```csv
   file,policy,insurer,type,effective,aliases
   abc_gold_2026.pdf,ABC Gold,ABC Insurance,health,2026-01-01,ABC Gold Plan;Gold 2026
   ```

   `policy` is the name shown to users. If a question contains the policy, insurer or alias in full, only the matching policies are searched. Without a row, the file name is used.
3. Run `python -m app.cli ingest`. Only new and changed files are processed; deleted files are removed.

Before relying on a new document, run `python -m app.cli search "maternity"` and compare the passages with the PDF. Complex tables are the most likely thing to be read wrongly.

**Scanned PDFs** have no text and produce a warning. Convert them first, for example `ocrmypdf input.pdf output.pdf`.

## How it works

```
INDEXING   file -> sections, clauses, table rows -> tag (coverage / exclusion / waiting period ...)
                -> vectors + keyword index -> data/index.db

QUESTION   -> named policy? limit the search to it
           -> keyword search + search by meaning -> merged ranking
           -> add the best exclusion and waiting-period clauses for each policy found
           -> model writes an answer with quotes
           -> code checks every quote and figure -> answer, or "could not verify"
```

| Choice | Why |
|---|---|
| One chunk per benefit-table row, with column names attached | `Dental \| Silver: AED 1,000 \| Gold: AED 3,500` keeps each limit with its plan |
| Clauses keep their section path | "Cosmetic treatment" only means something if you know it sits under Exclusions |
| Keyword **and** meaning search | Keywords catch exact terms; meaning catches "stomach stapling" = bariatric surgery |
| Exclusions are always fetched | A benefit table may say "covered" while a clause elsewhere takes it away |
| Quotes and figures checked in code | If a quote or number is not in the cited source, it retries once, then withholds the answer |
| SQLite and in-memory vectors | One file, no database server. Move to pgvector or Qdrant beyond roughly 200,000 chunks |

**What the check does not do:** it proves the quotes and figures exist in the source, not that the reasoning is right. A correct figure for the wrong plan would pass. Have someone review answers before customers rely on them.

## Settings (`.env`)

| Setting | Options |
|---|---|
| `LLM_PROVIDER` | `gemini`, `anthropic`, `openai` (also Ollama/vLLM through `OPENAI_BASE_URL`), `none` |
| `LLM_MODEL` | Empty = `gemini-3.8-flash` or `claude-sonnet-5-6`. Required for `openai` |
| `EMBED_PROVIDER` | `gemini`, `local` (no key, downloads a small English model once), `none` |
| `EMBED_MODEL` | For `local`, a multilingual option is `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` |
| `TOP_K` | Passages sent to the model, before exclusions are added. Default 10 |
| `APP_API_KEY` | If set, every API call needs the header `X-API-Key` |

- `local`, `anthropic` and `openai` need `pip install -r requirements-optional.txt` (Docker already has them).
- After changing `EMBED_PROVIDER` or `EMBED_MODEL`, run `ingest` again.
- With a hosted provider, questions and policy text are sent to that provider. Customers may type health details, so check your data rules first. To keep everything on the machine, use `EMBED_PROVIDER=local` with Ollama.

## API

```bash
curl -X POST http://127.0.0.1:8000/api/ask -H "Content-Type: application/json" \
  -d '{"question": "Is maternity covered on Oasis Gold?"}'
```

Important response fields:

- `status`: `covered`, `not_covered`, `conditional`, `varies`, `information`, `not_found`, `unverified`, `passages_only`
- `answer`, `conditions`: short text, readable aloud
- `citations`: `policy`, `section`, `page`, `quote`
- `verified`: **a voice or chat bot should only speak the answer when this is `true`**, and otherwise hand over to an advisor

`POST /api/search` takes the same body and returns passages only, for an agent that writes its own answer. `policy_ids` (from `GET /api/policies`) limits either call to chosen policies.

## Measure quality

```bash
python eval/run_eval.py             # is the right passage found? (free)
python eval/run_eval.py --answers   # are the answers right? (calls the model)
```

Replace `eval/questions.csv` with 50-100 real customer questions whose answers you have checked. Run it after every change to documents, prompt or model.

| If this is wrong | Change this |
|---|---|
| A passage is `MISSED` | Add terms to `SYNONYMS` in `app/rag.py`, turn on embeddings, or raise `TOP_K` |
| Table text is garbled | `table_rows` in `app/parsing.py`; then raise `SCHEMA_VERSION` in `app/store.py` and run `ingest` |
| The answer misreads a clause | `SYSTEM` in `app/rag.py`, or a stronger `LLM_MODEL` |

## Upload to GitHub

With the [GitHub CLI](https://cli.github.com) (`gh auth login` once), this creates a **private** repository and uploads the project:

```bash
python scripts/push_to_github.py --repo policy-rag
```

Without the CLI, create an empty repository on github.com and use:

```bash
python scripts/push_to_github.py --url https://github.com/YOUR_NAME/policy-rag.git
```

For later changes: `python scripts/push_to_github.py -m "What changed"`.

- `.env` is never uploaded, and the script stops if it finds something that looks like a key.
- Your own policy files are **not** uploaded by default. Edit the end of `.gitignore` to include them.
- GitHub runs the tests on each push (`.github/workflows/tests.yml`).

## Move it to another machine

- **Zip or GitHub:** copy or clone the project, add `.env` and your policy files, then start it. The index is rebuilt.
- **Skip re-indexing:** also copy `data/index.db`, and keep the same embedding settings.
- **No internet there:** `docker save policy-rag -o policy-rag.tar`, copy it with the project folder, then `docker load -i policy-rag.tar` and `docker compose up`. Written answers then need a model on that network, such as Ollama.

## Before opening it to other people

Set `APP_API_KEY`, put HTTPS in front (nginx, Caddy or your cloud load balancer), and only then change the port line in `docker-compose.yml`. The key is one shared password; use your company login for per-user access.

## Files

```
app/parsing.py     files -> chunks          app/server.py          API
app/store.py       index and search         app/static/index.html  web page
app/rag.py         retrieval, prompt, checks app/cli.py             command line
app/providers.py   Gemini, Claude, OpenAI, local models
eval/              question set and scoring  tests/                 pip install -r requirements-dev.txt, then pytest
```
