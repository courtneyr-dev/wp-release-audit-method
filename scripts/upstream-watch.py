#!/usr/bin/env python3
"""Watch the third-party sources this repo adapts technique from, and report drift.

This repo borrows. `scripts/check-latest-release.sh` is adapted from Chris Reynolds's
wpnext-test; `method/preflight-core-probe.md` is documented from Austin Ginder's
CaptainCore. Borrowing once is a citation. Borrowing and then never looking again is how
an attribution goes stale, a technique's honest limits shift underneath the write-up, and
a directory of 58 operational scripts sits unread because one of them was interesting in
August.

The register is `sources/upstream-watch.csv`. Each row names an upstream path, the license
it carries, what here was adapted from it, and the commit we last reviewed. This script
asks GitHub what has landed since — and `--update` moves the baseline forward once a human
has actually looked. An `upstream` that starts with https:// is a repository on a Forgejo or
Gitea server, and that server is asked instead.

  python3 scripts/upstream-watch.py                      # report drift, human-readable
  python3 scripts/upstream-watch.py --format=markdown    # the issue body CI posts
  python3 scripts/upstream-watch.py --id=CC-REMOTE-SCRIPTS
  python3 scripts/upstream-watch.py --update             # AFTER review: baselines to HEAD
  python3 scripts/upstream-watch.py --control            # self-test, offline

Exit codes, mirroring check-latest-release.sh:
  0  no drift — every active row is current
  3  drift found (this is a result, not an error; CI branches on it)
  2  nothing to check — no active rows
  1  error (register unreadable, gh missing or unauthenticated, API failure)

Test seam: WP_AUDIT_UPSTREAM_FIXTURE=<dir> reads <dir>/<watch_id>.json instead of calling
gh, so the controls below run offline in CI. A detector whose controls need the network is
a detector that stops being checked the first week the network is flaky.
"""

import contextlib
import csv
import http.client
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTER = ROOT / "sources" / "upstream-watch.csv"
FIXTURES = ROOT / "fixtures" / "upstream"
PAGE_SIZE = 100

FIELDS = [
    "watch_id", "upstream", "path", "license", "author", "why_we_watch",
    "integrated_into", "baseline_sha", "baseline_date", "status", "notes",
]


class WatchError(Exception):
    pass


def read_register(path=REGISTER):
    if not path.exists():
        raise WatchError(f"register not found: {path}")
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise WatchError(f"register has no rows: {path}")
    missing = [f for f in FIELDS if f not in rows[0]]
    if missing:
        raise WatchError(f"register is missing columns: {', '.join(missing)}")
    return rows


def printable(text):
    """The text on one line, with control and invisible formatting characters as spaces."""
    return "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp") else c for c in str(text))


def checked(row, answer):
    """The commits as {sha, date, title}, or WatchError.

    The server's answer ends up in a GitHub issue, so nothing in it is trusted. An empty
    list is an error too: GitHub sends one when the watched path was renamed.
    """
    who = row["watch_id"]
    if not isinstance(answer, list):
        raise WatchError(f"{who}: the answer isn't a list of commits: {json.dumps(answer)[:200]}")
    if not answer:
        raise WatchError(f"{who}: no commits. Was {row['path'] or 'the repository'} moved or renamed?")
    out = []
    for c in answer:
        commit = c.get("commit") if isinstance(c, dict) else None
        if not isinstance(commit, dict):
            raise WatchError(f"{who}: the answer holds something that isn't a commit: {json.dumps(c)[:200]}")
        sha = str(c.get("sha"))
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
            raise WatchError(f"{who}: '{sha[:80]}' isn't a commit id")
        # Git allows a commit without an author. The committer's date is the next best thing.
        dates = [str(p["date"])[:10] for p in (commit.get("author"), commit.get("committer"))
                 if isinstance(p, dict) and p.get("date")]
        if dates and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", dates[0]):
            raise WatchError(f"{who}: '{dates[0]}' on commit {sha[:8]} isn't a date")
        title = printable(str(commit.get("message") or "").split("\n")[0]).replace("`", "'").strip()
        out.append({"sha": sha, "date": dates[0] if dates else "no date", "title": title[:200] or "(no title)"})
    return out


def commit_url(row, commit):
    """Built from the register, because the server's own html_url could point anywhere."""
    base = row["upstream"] if row["upstream"].startswith("https://") else f"https://github.com/{row['upstream']}"
    return f"{base}/commit/{commit['sha']}"


def fetch_commits(row):
    """Newest-first commits touching this row's path. Fixture wins when set."""
    fixture_dir = os.environ.get("WP_AUDIT_UPSTREAM_FIXTURE")
    if fixture_dir:
        f = Path(fixture_dir) / f"{row['watch_id']}.json"
        if not f.exists():
            raise WatchError(f"fixture not found: {f}")
        return checked(row, json.loads(f.read_text(encoding="utf-8")))

    if row["upstream"].startswith("https://"):  # Forgejo or Gitea: same JSON shape as GitHub
        host, _, repo = row["upstream"].removeprefix("https://").partition("/")
        url = f"https://{host}/api/v1/repos/{repo}/commits?limit=50&stat=false"
        if row["path"]:
            url += f"&path={row['path']}"
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                answer = json.load(resp)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise WatchError(f"{host} failed for {row['watch_id']}: {exc}") from exc
        return checked(row, answer)

    endpoint = f"repos/{row['upstream']}/commits?per_page={PAGE_SIZE}"
    if row["path"]:
        endpoint += f"&path={row['path']}"
    proc = subprocess.run(
        ["gh", "api", endpoint, "--jq",
         "[.[] | {sha, commit: {author: .commit.author, committer: .commit.committer, message: .commit.message}}]"],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        err = (proc.stderr or "").strip().splitlines()
        raise WatchError(f"gh api failed for {row['watch_id']}: {err[-1] if err else 'no output'}")
    try:
        answer = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError as exc:
        raise WatchError(f"unparseable gh output for {row['watch_id']}: {exc}") from exc
    return checked(row, answer)


def drift_for(row, commits):
    """Commits newer than the baseline.

    Returns (new_commits, truncated). `truncated` means the baseline was not found in
    the page we fetched — the drift is real but its size is a floor, not a count. That
    distinction matters: an unfound baseline can also mean a force-push rewrote history,
    and reporting "100 new commits" for a rebase would be a lie the register then carries.
    """
    baseline = (row["baseline_sha"] or "").strip()
    if not baseline:
        return commits, True
    new = []
    for c in commits:
        if c["sha"] == baseline:
            return new, False
        new.append(c)
    return new, True


def render_text(results):
    out = []
    for row, new, truncated in results:
        head = f"{row['watch_id']}  ({row['upstream']}"
        head += f"/{row['path']})" if row["path"] else ")"
        if not new:
            out.append(f"ok    {head} — current at {row['baseline_sha'][:8]}")
            continue
        count = f"{len(new)}+" if truncated else str(len(new))
        out.append(f"DRIFT {head} — {count} new commit(s) since {row['baseline_sha'][:8]} ({row['baseline_date']})")
        for c in new[:10]:
            out.append(f"        {c['sha'][:8]}  {c['date']}  {c['title']}")
        if len(new) > 10:
            out.append(f"        … and {len(new) - 10} more")
        if truncated:
            out.append("        ! baseline not found in the fetched page — count is a floor, "
                       "and history may have been rewritten")
        out.append(f"        integrated into: {row['integrated_into'] or '(nothing yet)'}")
        out.append(f"        license: {row['license']} — {row['author']}")
    return "\n".join(out)


def render_markdown(results):
    drifted = [r for r in results if r[1]]
    if not drifted:
        return "Every watched upstream is current. Nothing to review."
    out = ["The upstream watch found new commits in sources this repo adapts technique from.",
           "", "Review each, then move the baseline forward with:", "",
           "```bash", "python3 scripts/upstream-watch.py --update", "```", ""]
    for row, new, truncated in drifted:
        loc = f"`{row['upstream']}/{row['path']}`" if row["path"] else f"`{row['upstream']}`"
        count = f"{len(new)}+" if truncated else str(len(new))
        out.append(f"### {row['watch_id']} — {loc}")
        out.append("")
        out.append(f"{count} new commit(s) since `{row['baseline_sha'][:8]}` ({row['baseline_date']}). "
                   f"{row['license']}, {row['author']}.")
        out.append("")
        for c in new[:20]:
            # The title is a stranger's text. In a code span, GitHub renders no mention, link or image.
            out.append(f"- [`{c['sha'][:8]}`]({commit_url(row, c)}) {c['date']} — `{c['title']}`")
        if len(new) > 20:
            out.append(f"- … and {len(new) - 20} more")
        if truncated:
            out.append("")
            out.append("> The baseline commit was not in the fetched page. The count above is a "
                       "floor, and upstream history may have been rewritten — check before trusting it.")
        out.append("")
        out.append(f"**Already integrated here:** {row['integrated_into'] or '_nothing yet_'}")
        out.append("")
        out.append("**The review question is not \"is this new code good.\"** It is: does anything "
                   "here change a limit this repo has written down, contradict an attribution, or "
                   "cover a lane we left blocked? A commit that changes nothing for us still gets "
                   "the baseline moved — that is the register recording that someone looked.")
        out.append("")
    return "\n".join(out)


def write_register(rows, path=REGISTER):
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def run_control():
    """Positive and negative control, offline, against the captured fixture.

    A watch that has never reported drift on a known-drifted input is not a detector.
    Both controls run in one pass, per this repo's rule that a probe run without its
    controls passing is not a reading.
    """
    fixture = FIXTURES / "CONTROL-FIXTURE.json"
    if not fixture.exists():
        print(f"FAIL  control fixture missing: {fixture}")
        return 4
    raw = json.loads(fixture.read_text(encoding="utf-8"))
    if len(raw) < 4:
        print(f"FAIL  control fixture needs 4+ commits, has {len(raw)}")
        return 4

    problems = []

    # Positive: a baseline three commits back MUST report exactly three new.
    stale = {"watch_id": "CTL", "upstream": "x/y", "path": "", "baseline_sha": raw[3]["sha"],
             "baseline_date": "", "license": "", "author": "", "integrated_into": ""}
    commits = checked(stale, raw)
    new, truncated = drift_for(stale, commits)
    if len(new) != 3 or truncated:
        problems.append(f"positive control: expected 3 new and truncated=False, "
                        f"got {len(new)} and truncated={truncated}")

    # Negative: a baseline at HEAD MUST report none.
    current = dict(stale, baseline_sha=commits[0]["sha"])
    new, truncated = drift_for(current, commits)
    if new or truncated:
        problems.append(f"negative control: expected 0 new and truncated=False, "
                        f"got {len(new)} and truncated={truncated}")

    # Unknown baseline MUST be flagged truncated, not silently reported as full drift.
    unknown = dict(stale, baseline_sha="0" * 40)
    new, truncated = drift_for(unknown, commits)
    if not truncated:
        problems.append("unknown-baseline control: expected truncated=True, got False")

    # The fixture's last commit is hostile: a mention, an issue link, a link, an image, backticks,
    # an escape code and line breaks in its title and html_url. It MUST stay one line of plain text.
    page = render_markdown([(unknown, new, truncated)]).split("\n")
    want = (f"- [`{raw[-1]['sha'][:8]}`](https://github.com/x/y/commit/{raw[-1]['sha']}) 2026-08-07 — "
            "`@octocat fixes #1 ' [a](https://evil.test) ![b](https://evil.test/b.png)  [31m # Planted heading`")
    if want not in page:
        problems.append(f"hostile control: got {[line for line in page if raw[-1]['sha'][:8] in line]}")
    if any("Planted" in line for line in page if line != want) or len([x for x in page if x.startswith("- ")]) != len(raw):
        problems.append("hostile control: the commit added lines of its own")

    # An answer that can't be right MUST be an error. A commit without an author is fine.
    good = {"sha": "a" * 40, "commit": {"author": {"date": "2026-08-07T00:00:00Z"}, "message": "x"}}
    for name, answer in (
        ("empty list", []), ("object", {"message": "Server Error"}), ("null", None), ("not a commit", ["x"]),
        ("short id", [{**good, "sha": "abc1234"}]), ("id with a line break", [{**good, "sha": "a" * 40 + "\n"}]),
        ("bad date", [{**good, "commit": {"author": {"date": "](https://e"}, "message": "x"}}]),
    ):
        with contextlib.suppress(WatchError):
            problems.append(f"answer control ({name}): expected an error, got {checked(stale, answer)}")
    for name, commit, date in (
        ("no author", {"author": None, "message": "x"}, "no date"),
        ("committer only", {"author": None, "committer": {"date": "2026-08-07T00:00:00Z"}, "message": "x"}, "2026-08-07"),
        ("64-character id", good["commit"], "2026-08-07"),
    ):
        got = checked(stale, [{"sha": "a" * (64 if "64" in name else 40), "commit": commit}])[0]["date"]
        if got != date:
            problems.append(f"answer control ({name}): expected {date}, got {got}")

    # An error MUST print on one line, without the server's control characters.
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        complain(WatchError("bad\x1b[31m\n::error::planted\r"))
    if said.getvalue() != "upstream-watch: bad [31m ::error::planted \n":
        problems.append(f"error text control: got {said.getvalue()!r}")

    # A Forgejo row MUST ask its own server, and an outage or an HTML page MUST be an error,
    # not "no new commits".
    forge = dict(stale, upstream="https://forge.test/o/r", path="README.md")
    asked, real = [], urllib.request.urlopen
    try:
        for name, body in (("commits", fixture.read_bytes()), ("html", b"<html>"), ("empty", b"[]"),
                           ("down", OSError("unreachable")), ("cut off", http.client.IncompleteRead(b""))):
            def fake(url, timeout, body=body):
                asked.append(url)
                if isinstance(body, Exception):
                    raise body
                return io.BytesIO(body)
            urllib.request.urlopen = fake
            try:
                got = len(drift_for(forge, fetch_commits(forge))[0])
            except WatchError:
                got = "error"
            want = 3 if name == "commits" else "error"
            if got != want:
                problems.append(f"forge control ({name}): expected {want}, got {got}")
    finally:
        urllib.request.urlopen = real
    if asked[:1] != ["https://forge.test/api/v1/repos/o/r/commits?limit=50&stat=false&path=README.md"]:
        problems.append(f"forge control: asked {asked[:1]}")

    # The register itself must parse and every active row must carry a baseline.
    try:
        rows = read_register()
    except WatchError as exc:
        problems.append(f"register: {exc}")
        rows = []
    for r in rows:
        if r["status"] == "active" and not (r["baseline_sha"] or "").strip():
            problems.append(f"register: active row {r['watch_id']} has no baseline_sha")

    if problems:
        print(f"FAIL  upstream-watch controls ({len(problems)})")
        for p in problems:
            print(f"        {p}")
        return 4
    print("ok    upstream-watch controls (positive, negative, unknown-baseline, hostile, answers, error text, forge, register)")
    return 0


def complain(exc):
    print(f"upstream-watch: {printable(exc)}", file=sys.stderr)
    return 1


def main(argv):
    fmt, only, update = "text", None, False
    for a in argv:
        if a == "--control":
            return run_control()
        elif a == "--update":
            update = True
        elif a.startswith("--format="):
            fmt = a.split("=", 1)[1]
            if fmt not in ("text", "markdown"):
                print(f"upstream-watch: unknown format '{fmt}'", file=sys.stderr)
                return 1
        elif a.startswith("--id="):
            only = a.split("=", 1)[1]
        else:
            print(f"upstream-watch: unknown argument '{a}'", file=sys.stderr)
            return 1

    try:
        rows = read_register()
    except WatchError as exc:
        return complain(exc)

    active = [r for r in rows if r["status"] == "active" and (only is None or r["watch_id"] == only)]
    if not active:
        print("upstream-watch: no active rows to check.", file=sys.stderr)
        return 2

    results = []
    for row in active:
        try:
            commits = fetch_commits(row)
        except WatchError as exc:
            return complain(exc)
        results.append((row, *drift_for(row, commits)))

    print(render_markdown(results) if fmt == "markdown" else render_text(results))

    drifted = {r[0]["watch_id"]: r for r in results if r[1]}
    if update and drifted:
        for row in rows:
            hit = drifted.get(row["watch_id"])
            if hit:
                newest = hit[1][0]
                row["baseline_sha"] = newest["sha"]
                row["baseline_date"] = newest["date"] if newest["date"] != "no date" else ""
        write_register(rows)
        print(f"\nBaselines moved forward for: {', '.join(sorted(drifted))}")
        print("Commit sources/upstream-watch.csv — the register is the record that a human looked.")
        return 0

    return 3 if drifted else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
