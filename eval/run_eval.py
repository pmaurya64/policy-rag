"""Scores the system on eval/questions.csv. Run after any change to chunking, models or prompts.

  python eval/run_eval.py             retrieval only (free)
  python eval/run_eval.py --answers   also calls the answer model once or twice per question
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, providers, rag  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", action="store_true")
    ap.add_argument("--file", default=str(Path(__file__).parent / "questions.csv"))
    ap.add_argument("--min-hit", type=float, default=0, help="exit with an error below this hit rate, e.g. 0.9")
    a = ap.parse_args()
    if a.answers and config.llm_provider() == "none":
        print("No answer model configured. Set an API key in .env first.")
        return 1
    with open(a.file, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    print(f"Embeddings: {providers.embed_id()} | Answer model: {config.llm_provider()} {providers.llm_model()}\n")

    ranks, good, answered = [], 0, 0
    for r in rows:
        try:
            res = rag.ask(r["question"]) if a.answers else rag.retrieve(r["question"])
        except providers.ProviderError as e:
            print(f"ERROR   {r['question']}: {e}")
            return 1
        if r["must_find"]:
            chunks = res["sources" if a.answers else "chunks"]
            rank = next((i for i, c in enumerate(chunks, 1)
                         if r["must_find"].lower() in c["text"].lower() and (not r["policy"] or c["policy"] == r["policy"])), 0)
            ranks.append(rank)
            print(f"{'rank ' + str(rank) if rank else 'MISSED':8}{r['question']}")
        if a.answers:
            answered += 1
            text = " ".join([res["answer"], *res["conditions"]]).lower()
            ok = res["status"] in r["expected_status"].split("|") and r["answer_contains"].lower() in text
            good += ok
            if not ok:
                print(f"  WRONG expected {r['expected_status']} '{r['answer_contains']}', got {res['status']}: {res['answer']} {res['problems'] or ''}")

    hit = sum(x > 0 for x in ranks) / len(ranks)
    print(f"\nRetrieval: right passage found {sum(x > 0 for x in ranks)}/{len(ranks)} ({hit:.0%}), "
          f"in the top 3 {sum(0 < x <= 3 for x in ranks)}/{len(ranks)}, MRR {sum(1 / x for x in ranks if x) / len(ranks):.2f}")
    if a.answers:
        print(f"Answers: {good}/{answered} correct ({good / answered:.0%})")
    return 1 if hit < a.min_hit else 0


if __name__ == "__main__":
    sys.exit(main())
