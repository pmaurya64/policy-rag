"""Uploads this project to GitHub.

First time, with the GitHub CLI (https://cli.github.com, then: gh auth login):
    python scripts/push_to_github.py --repo policy-rag                 creates a PRIVATE repository
    python scripts/push_to_github.py --repo my-company/policy-rag

Into an empty repository you made on github.com (no GitHub CLI needed):
    python scripts/push_to_github.py --url https://github.com/me/policy-rag.git

Later changes:
    python scripts/push_to_github.py -m "Add new policies"
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET = re.compile(r"AIza[\w-]{30,}|sk-[\w-]{20,}|gh[pousr]_\w{30,}|github_pat_\w{30,}|-----BEGIN [A-Z ]*PRIVATE KEY")


def run(*cmd, check=True):
    r = subprocess.run(cmd, cwd=ROOT, text=True, encoding="utf-8", errors="replace", capture_output=True)
    if check and r.returncode:
        sys.exit(f"Failed: {' '.join(cmd)}\n{(r.stderr or r.stdout).strip()}")
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--repo", help="name or owner/name to create with the GitHub CLI")
    where.add_argument("--url", help="address of an existing empty repository")
    ap.add_argument("--public", action="store_true", help="with --repo: make it public (default is private)")
    ap.add_argument("-m", "--message", default="Update policy search")
    a = ap.parse_args()

    if not shutil.which("git"):
        sys.exit("Install git first: https://git-scm.com")
    if not (ROOT / ".git").exists():
        run("git", "init")
        run("git", "symbolic-ref", "HEAD", "refs/heads/main")
    has_remote = run("git", "remote", "get-url", "origin", check=False).returncode == 0
    if has_remote and (a.repo or a.url):
        sys.exit("This folder is already linked to a repository. Run again without --repo or --url.")
    if not has_remote and not (a.repo or a.url):
        sys.exit("First upload: pass --repo NAME or --url ADDRESS. See --help.")
    if a.repo and (not shutil.which("gh") or run("gh", "auth", "status", check=False).returncode):
        sys.exit("Install the GitHub CLI (https://cli.github.com) and run 'gh auth login', or use --url.")

    run("git", "add", "-A")
    staged = [f for f in run("git", "-c", "core.quotepath=off", "diff", "--cached", "--name-only", "--diff-filter=d").stdout.splitlines() if f]
    bad = [f for f in staged if Path(f).name == ".env"
           or SECRET.search((ROOT / f).read_text(encoding="utf-8", errors="ignore"))]
    if bad:
        run("git", "rm", "-r", "--cached", "-q", "--force", *bad)
        sys.exit("Stopped: these files seem to contain a key or password, so nothing was uploaded:\n  " + "\n  ".join(bad))
    if run("git", "diff", "--cached", "--quiet", check=False).returncode:
        run("git", "commit", "-m", a.message)
        print(f"Committed {len(staged)} files.")
    else:
        print("No new changes to commit.")

    if a.repo:
        vis = "--public" if a.public else "--private"
        print(run("gh", "repo", "create", a.repo, vis, "--source", ".", "--remote", "origin", "--push").stdout.strip())
    else:
        if a.url:
            run("git", "remote", "add", "origin", a.url)
        run("git", "push", "-u", "origin", "HEAD")
    print("Uploaded:", run("git", "remote", "get-url", "origin").stdout.strip())


if __name__ == "__main__":
    main()
