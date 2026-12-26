#!/usr/bin/env python3
"""Prepare "Tested up to" pull requests for a WordPress release your beta check passed on.

For each repository in the config file, this reads the issue the beta check keeps
(.github/workflows/plugin-beta.yml, "WordPress 7.2: beta test results and what to check").
If that says the upgrade test passed and no PHP test failed, and no later run failed without
updating the issue, it clones the repository and changes every place that declares the value.
Otherwise it refuses and says why.

It's a dry run unless you pass --open. It never merges, and it never opens a second pull
request for a release, even if you closed the first. An open pull request on any branch counts
if its title or its changes raise the value. Pull requests from forks don't.

  python3 scripts/bump-tested-up-to.py                    # the current WordPress release
  python3 scripts/bump-tested-up-to.py 7.2 --only my-plugin
  python3 scripts/bump-tested-up-to.py 7.2 --open         # push branches and open pull requests
  python3 scripts/bump-tested-up-to.py --control          # self-test, offline

What it changes, when the value is older than the release:
  readme.txt, the main plugin file and style.css   the "Tested up to" header, if there is one
  blueprint*.json                                  a numbered preferredVersions.wp, not "latest"
  files the config lists under "also"              "Tested up to: 7.1", "| Tested up to | 7.1 |"
                                                   or "tested up to WordPress 7.1"
Other files that mention an older version are listed for you to check, not changed.

Config: {"title": "Say tested up to WordPress {version}",
         "repos": [{"repo": "owner/name", "also": ["AGENTS.md"]}]}

Needs git and the gh CLI, signed in.

Exit codes:
  0  every repository is ready, opened or already up to date
  4  at least one was refused (a result, not an error)
  1  error (GitHub unreachable, bad config, a release that isn't out)
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(__file__).with_suffix(".json")
CLONE = "https://github.com/{}.git"
BOT = "github-actions[bot]"
GUIDE = ("https://github.com/courtneyr-dev/wp-release-audit-method/tree/main/"
         "plugin-theme-authors#bump-it-only-when-this-is-true")
NUMBER = r"\d+\.\d+(?:\.\d+)?"

# "Tested up to 5.5 MB" is about something else.
NO_UNIT = r"(?![\d.]*\s*(?:[KMGT]i?B|bytes|%|px|m?s|seconds|minutes)(?!\w))"

HEADER = re.compile(rf"^([ \t/*#@]*Tested up to:[ \t]*)({NUMBER}){NO_UNIT}", re.I | re.M)
BLUEPRINT = re.compile(rf'("preferredVersions"\s*:\s*\{{[^}}]*?"wp"\s*:\s*")({NUMBER})(?=")')
# A colon, a table cell or the word WordPress makes it a declaration. "WC tested up to" is WooCommerce's.
PROSE = re.compile(rf"((?<!WC )(?<!PHP )tested up to(?:[\s\"'`*]*[:|][\s\"'`*]*(?:WordPress |WP )?"
                   rf"|[^\d\n]{{0,15}}\b(?:WordPress|WP)[\s\"'`*]+))({NUMBER}){NO_UNIT}", re.I)
MENTION = re.compile(rf"((?<!WC )(?<!PHP )tested up to[^\d\n]{{0,25}})({NUMBER}){NO_UNIT}", re.I)
REPORT = re.compile(
    r"\ATested \*\*[^*\n]+\*\* at `(?P<commit>[0-9a-f]+)` on \*\*WordPress (?P<build>[^*\s]+)\*\*\. "
    r"\[Run log\]\((?P<log>https://github\.com/[\w./-]+/actions/runs/(?P<run>\d+))\)\s+"
    r"- Upgrade test: (?P<site>[^\n]+)\n- PHP tests: (?P<unit>[^\n]+)")
WORKFLOW = "wp-beta.yml"
BUILD = re.compile(r"(\d+\.\d+)-(beta|RC)(\d+)")


class Refused(Exception):
    """The beta result doesn't support the change."""


class Failed(Exception):
    """Something couldn't be read or done. Not the same as a missing result."""


def sh(*args, cwd=None):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if r.returncode:
        raise Failed(f"{' '.join(args[:3])}: {(r.stderr or r.stdout).strip().splitlines()[-1:]}")
    return r.stdout


def gh(*args):
    return sh("gh", *args)


def shipped():
    with urllib.request.urlopen("https://api.wordpress.org/core/version-check/1.7/", timeout=30) as r:
        return [o["current"] for o in json.load(r)["offers"]]


def minor(v):
    return tuple(int(p) for p in v.split(".")[:2])


def pages(path, key=None):
    """Every item of a paged GitHub answer. An error object can come back with exit 0."""
    got = json.loads(gh("api", "--paginate", "--slurp", path))
    if key:
        got = [page.get(key) if isinstance(page, dict) else None for page in got] if isinstance(got, list) else None
    if not isinstance(got, list) or not all(isinstance(page, list) for page in got):
        raise Failed(f"GitHub's answer for {path.split('?')[0]} isn't a list: {json.dumps(got)[:200]}")
    return [item for page in got for item in page]


def result(repo, version):
    """The newest beta result for this release, or Refused."""
    found_issues = pages(f"repos/{repo}/issues?state=all&per_page=100&creator=github-actions%5Bbot%5D")
    title = f"WordPress {version}: beta test results and what to check"
    # Anyone can open an issue with this title. Only the workflow's own counts.
    mine = [i for i in found_issues if i["user"]["login"] == BOT and "pull_request" not in i]
    found = []
    for i in (i for i in mine if i["title"] == title):
        m = REPORT.match((i["body"] or "").replace("\r\n", "\n"))
        if not m:
            raise Refused(f"#{i['number']} isn't a result this script can read")
        build = BUILD.fullmatch(m["build"])
        if not build or build[1] != version:
            raise Refused(f"#{i['number']} tested WordPress {m['build']}, not {version}")
        # The latest build wins, then the latest run, then the latest attempt at it.
        found.append(((build[2] == "RC", int(build[3]), int(m["run"]), i["updated_at"]), i, m))
    if not found:
        other = [i["title"].split(":")[0] for i in mine if i["title"].endswith("beta test results and what to check")]
        raise Refused(f"no beta result for WordPress {version}" + (f", only for {', '.join(other)}" if other else ""))
    _, issue, m = max(found, key=lambda f: f[0])
    bad = []
    if m["site"].strip() != "Passed":
        bad.append(f"upgrade test: {m['site'].strip('* ')}")
    if not re.fullmatch(r"Passed, with the \S+ test library|Not set up here", m["unit"].strip()):
        bad.append(f"PHP tests: {m['unit'].strip()}".replace("**", ""))
    if bad:
        raise Refused(f"#{issue['number']} ({m['build']}) {'; '.join(bad)}")
    # The workflow updates its issue last, so a run that dies earlier leaves the old pass standing.
    # A failed run that another issue records, such as the next release's, is already accounted for.
    recorded = {r["run"] for r in (REPORT.match((i["body"] or "").replace("\r\n", "\n")) for i in mine) if r}
    for r in pages(f"repos/{repo}/actions/workflows/{WORKFLOW}/runs?per_page=100", "workflow_runs"):
        if r["id"] < int(m["run"]) or (r["id"] > int(m["run"]) and str(r["id"]) in recorded):
            continue
        if r["conclusion"] not in ("success", "skipped", "neutral"):
            raise Refused(f"#{issue['number']} passed on {m['build']}, but run {r['id']} "
                          f"{'is still going' if r['status'] != 'completed' else 'ended in ' + r['conclusion']} "
                          f"and isn't in it. Run {WORKFLOW} again")
    return issue, m


def raise_to(version, pattern, text):
    """The text with older values raised, and whether it declares one at all."""
    seen = False

    def new(m):
        nonlocal seen
        seen = True
        return m[1] + (version if minor(m[2]) < minor(version) else m[2])
    # WordPress reads the first header and ignores the rest.
    return pattern.sub(new, text, count=1 if pattern is HEADER else 0), seen


def edit(clone, version, also):
    """Change every declaration in the clone. Returns whether there is one, and mentions left alone."""
    files = [f for f in sh("git", "ls-files", "-z", cwd=clone).split("\0") if f and not (clone / f).is_symlink()]
    vendored = re.compile(r"(^|/)(node_modules|vendor|tests?)/")
    declared, handled = False, set()
    for f in files:
        path = clone / f
        pattern = None
        if f.lower() == "readme.txt":
            pattern = HEADER
        elif f == "style.css" or ("/" not in f and f.endswith(".php")):
            head = path.read_text(encoding="utf-8", errors="surrogateescape")[:8192]
            if re.search(r"^[ \t/*#@]*(Plugin|Theme) Name:", head, re.I | re.M):
                pattern = HEADER
        elif f.endswith(".json") and "blueprint" in f.lower() and not vendored.search(f):
            pattern = BLUEPRINT
        elif f in also:
            pattern = PROSE
        if not pattern:
            continue
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as h:
            text = h.read()
        # A header ends where the readme's sections start. "Tested up to 7.1" in a changelog is history.
        end = len(text)
        if pattern is HEADER:
            section = re.search(r"^==[^=]", text, re.M) if f.lower() == "readme.txt" else None
            end = section.start() if section else (end if f.lower() == "readme.txt" else 8192)
        changed, seen = raise_to(version, pattern, text[:end])
        if f in also and not seen:
            raise Failed(f"the config lists {f}, which no longer says what it's tested up to")
        declared = declared or seen
        handled.add(f)
        if changed != text[:end]:
            with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as h:
                h.write(changed + text[end:])
    missing = set(also) - handled
    if missing:
        raise Failed(f"the config lists {', '.join(sorted(missing))}, which isn't there")
    left = []
    for f in files:
        # Listed files are read again, for wording that isn't a declaration.
        if (f in handled and f not in also) or vendored.search(f) or "changelog" in f.lower() or (clone / f).stat().st_size > 1_000_000:
            continue
        for n, line in enumerate((clone / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if any(minor(m[2]) < minor(version) for m in MENTION.finditer(line)):
                left.append(f"{f}:{n}")
    return declared, left


def body(version, issue, m, files, left):
    lines = [f"WordPress {version} is out, and the beta check passed: #{issue['number']}.", "",
             f"- Tested: WordPress {m['build']}, with this repository at `{m['commit']}` ([run log]({m['log']}))",
             f"- Upgrade test: {m['site'].strip()}", f"- PHP tests: {m['unit'].strip()}", "",
             "Changed: " + ", ".join(f"`{f}`" for f in files) + "."]
    if left:
        lines += ["", "These also name an older version. I left them alone: " + ", ".join(left) + "."]
    lines += ["", f"The beta check doesn't cover everything. [What should be true before the bump]({GUIDE})."]
    return "\n".join(lines) + "\n"


def open_pr_for(repo, version, files=()):
    """An open pull request that already raises the value, whatever its branch is called."""
    prs = [p for p in json.loads(gh("pr", "list", "-R", repo, "--state", "open", "--limit", "1000",
                                    "--json", "number,title,isCrossRepository")) if not p["isCrossRepository"]]
    for p in prs:
        if not files and re.search(rf"tested up to\b.*(?<![\d.]){re.escape(version)}(?!\d)", p["title"], re.I):
            return f"pull request #{p['number']} is open: {p['title']}"
    for p in prs if files else ():
        for f in pages(f"repos/{repo}/pulls/{p['number']}/files?per_page=100"):
            added = "\n".join(line[1:] for line in (f.get("patch") or "").splitlines() if line.startswith("+"))
            if f["filename"] in files and any(minor(m[2]) >= minor(version) for pattern in (HEADER, BLUEPRINT, PROSE)
                                              for m in pattern.finditer(added)):
                return f"pull request #{p['number']} is open and already changes {f['filename']}"
    return None


def changes(diff):
    """The changed lines, for printing. It drops mode changes and binary files, so never compare with it."""
    return [line for line in diff.splitlines() if re.match(r"\+\+\+ |[-+](?![-+]{2} )", line)]


def pushed_before(clone, branch):
    """Whether an earlier run pushed this same edit and then failed to open the pull request.

    Only a branch that is one commit on today's base, with exactly the tree the edit gives, is ours.
    """
    if not sh("git", "ls-remote", "--heads", "origin", f"refs/heads/{branch}", cwd=clone).strip():
        return False
    there = f"refs/remotes/origin/{branch}"
    sh("git", "fetch", "-q", "--depth", "2", "origin", f"+refs/heads/{branch}:{there}", cwd=clone)
    header = sh("git", "cat-file", "commit", there, cwd=clone).split("\n\n")[0].splitlines()
    parents = [line.split()[1] for line in header if line.startswith("parent ")]
    sh("git", "add", "-u", cwd=clone)
    ours = sh("git", "write-tree", cwd=clone).strip()
    if parents != [sh("git", "rev-parse", "HEAD", cwd=clone).strip()]:
        why = "it isn't one commit on the current default branch"
    elif sh("git", "rev-parse", f"{there}^{{tree}}", cwd=clone).strip() != ours:
        why = "its files differ from this change"
    else:
        return True
    raise Failed(f"the branch {branch} is there without a pull request, and {why}. Open one for it, or delete it")


def one(entry, version, title, open_pr):
    """Returns (state, detail, diff)."""
    repo, branch = entry["repo"], f"tested-up-to-{version}"
    issue, m = result(repo, version)
    source = f"#{issue['number']} passed on {m['build']}"
    # A fork can use the same branch name, and that pull request isn't ours.
    had = [p for p in json.loads(gh("pr", "list", "-R", repo, "--head", branch, "--state", "all", "--limit", "100",
                                    "--json", "number,state,isCrossRepository")) if not p["isCrossRepository"]]
    if had:
        return "EXISTS", f"pull request #{had[0]['number']} is {had[0]['state'].lower()}", ""
    other = open_pr_for(repo, version)
    if other:
        return "EXISTS", other, ""
    with tempfile.TemporaryDirectory(prefix="tested-up-to-") as tmp:
        clone = Path(tmp) / "repo"
        sh("git", "clone", "-q", "--depth", "1", CLONE.format(repo), str(clone))
        base = sh("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=clone).strip()
        declared, left = edit(clone, version, entry.get("also", []))
        diff = sh("git", "diff", "-U0", "--no-color", "--no-ext-diff", cwd=clone)
        files = sh("git", "diff", "--name-only", cwd=clone).split("\n")[:-1]
        if len(left) > 5:
            left = left[:5] + [f"{len(left) - 5} more"]
        note = f"; check by hand: {', '.join(left)}" if left else ""
        if not declared:
            return "NONE", f"declares no \"Tested up to\"{note}", ""
        if not files:
            return "CURRENT", f"says {version} or newer; {source}{note}", ""
        other = open_pr_for(repo, version, files)
        if other:
            return "EXISTS", other + note, ""
        pushed = pushed_before(clone, branch)
        if not open_pr:
            return "READY", f"{source}; {len(files)} file(s) to change{note}", diff
        if not pushed:
            sh("git", "switch", "-q", "-c", branch, cwd=clone)
            sh("git", "commit", "-q", "-am", title, cwd=clone)
            sh("git", "push", "-q", "origin", f"HEAD:refs/heads/{branch}", cwd=clone)
        text = Path(tmp) / "body.md"
        text.write_text(body(version, issue, m, files, left), encoding="utf-8")
        url = gh("pr", "create", "-R", repo, "--base", base, "--head", branch, "--title", title,
                 "--body-file", str(text)).strip()
        return "OPENED", f"{url}{note}", diff


def run(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("version", nargs="?", help="a WordPress release, such as 7.2. Default: the current one")
    p.add_argument("--config", default=str(CONFIG))
    p.add_argument("--only", action="append", default=[], metavar="REPO", help="owner/name or name")
    p.add_argument("--open", action="store_true", help="push branches and open pull requests")
    a = p.parse_args(argv)
    try:
        out = shipped()
        version = a.version or ".".join(out[0].split(".")[:2])
        if not re.fullmatch(r"\d+\.\d+", version):
            raise Failed(f"'{version}' isn't a release like 7.2. Minor releases don't change \"Tested up to\"")
        if minor(version) not in {minor(v) for v in out}:
            raise Failed(f"WordPress {version} isn't out")
        config = json.loads(Path(a.config).read_text(encoding="utf-8"))
        repos = [r for r in config["repos"] if not a.only or r["repo"] in a.only or r["repo"].split("/")[1] in a.only]
        if not repos:
            raise Failed("no repository in the config matches")
        title = config.get("title", "Say tested up to WordPress {version}").replace("{version}", version)
    except (Failed, OSError, ValueError, KeyError) as e:
        print(f"bump-tested-up-to: {e}", file=sys.stderr)
        return 1
    print(f"WordPress {version}" + ("" if a.open else ", dry run: nothing is pushed or opened"))
    counts = {}
    for entry in repos:
        try:
            state, detail, diff = one(entry, version, title, a.open)
        except Refused as e:
            state, detail, diff = "REFUSED", str(e), ""
        except Failed as e:
            state, detail, diff = "ERROR", str(e), ""
        except Exception as e:  # one repository's surprise must not skip the ones after it
            state, detail, diff = "ERROR", f"{type(e).__name__}: {e}", ""
        counts[state] = counts.get(state, 0) + 1
        print(f"{state:<8} {entry['repo']}: {detail}")
        for line in changes(diff):
            print("           " + line.removeprefix("+++ b/"))
    print("summary: " + ", ".join(f"{n} {s.lower()}" for s, n in sorted(counts.items())))
    return 1 if "ERROR" in counts else 4 if "REFUSED" in counts else 0


def control():
    """Offline: local git repositories stand in for GitHub, and a fake gh records what it's asked."""
    import contextlib
    import io
    import shutil

    global CLONE, gh, shipped
    os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="control",
                      GIT_AUTHOR_EMAIL="control@example.com", GIT_COMMITTER_NAME="control",
                      GIT_COMMITTER_EMAIL="control@example.com")
    tmp = Path(tempfile.mkdtemp(prefix="tested-up-to-control-"))
    opened, github = [], {}

    def ran(n, conclusion="success", status="completed"):
        return {"id": n, "status": status, "conclusion": conclusion}

    def pr(n, title="x", state="OPEN", fork=False, branch="bump-7.2", patch="", file="readme.txt"):
        return {"number": n, "title": title, "state": state, "isCrossRepository": fork, "branch": branch,
                "files": [{"filename": file, "patch": patch}]}

    def issue(n, build="7.2-RC1", site="Passed", unit="Not set up here", release="7.2", who=BOT, run=1, body=None):
        return {"number": n, "title": f"WordPress {release}: beta test results and what to check",
                "user": {"login": who}, "updated_at": f"2026-12-{n:02d}T00:00:00Z",
                "body": body if body is not None else
                f"Tested **fx** at `abc1234` on **WordPress {build}**. [Run log](https://github.com/o/fx/actions/runs/{run})"
                f"\n\n- Upgrade test: {site}\n- PHP tests: {unit}\n\n## Upgrade test\n"}

    def fake(*a):
        repo = "/".join(a[-1].split("/")[1:3]) if a[0] == "api" else a[a.index("-R") + 1]
        this = {"issues": passed, "runs": [], "prs": []} if repo == "o/next" else github
        if a[0] == "api":
            if "/runs?" in a[-1]:
                return json.dumps([{"workflow_runs": this["runs"]}])
            if "/files?" in a[-1]:
                return json.dumps([next(p["files"] for p in this["prs"] if f"/{p['number']}/" in a[-1])])
            if this["issues"] is None:
                raise Failed("gh api: no network")
            return json.dumps([this["issues"]])
        if a[1] == "list":
            head = a[a.index("--head") + 1] if "--head" in a else None
            return json.dumps([p for p in this["prs"] if (p["branch"] == head if head else p["state"] == "OPEN")])
        if this.get("create fails"):
            raise Failed("gh pr create: HTTP 502")
        opened.append((repo, Path(a[a.index("--body-file") + 1]).read_text(encoding="utf-8")))
        return f"https://github.com/{repo}/pull/99\n"

    gh, shipped, CLONE = fake, lambda: ["7.2.1", "7.1.5"], f"file://{tmp}/{{}}.git"  # file:// so --depth counts
    php = "<?php\n/**\n * Plugin Name: Fx\n * Tested up to: 7.1\n */\n// Tested up to: 5.5 MB.\n// Tested up to: 6.0 by hand.\n"
    old = {
        "readme.txt": "=== Fx ===\nTested up to: 7.1\nStable tag: 1\n\n== Changelog ==\n* Tested up to: 7.1\n",
        "fx.php": php, "inc/other.php": php,
        "blueprint.json": '{"preferredVersions": {"php": "8.3", "wp": "7.1"}}',
        "demo/blueprint.json": '{"preferredVersions": {"wp": "latest"}}',
        "AGENTS.md": "Min WP: `6.7` | Tested up to: `7.1`\n| Tested up to | 7.1 |\nIt's tested up to WordPress 7.1.\n"
                     "Uploads tested up to 5.5 MB, imports tested up to: 5.55 GB.\nWC tested up to: 6.0\nWas tested up to 6.9 by hand.\n",
        "NOTES.md": "It's tested up to 7.0 today.\n",
    }
    new = {**old, "readme.txt": old["readme.txt"].replace("7.1", "7.2", 1), "fx.php": php.replace("7.1", "7.2"),
           "blueprint.json": old["blueprint.json"].replace("7.1", "7.2"),
           "AGENTS.md": old["AGENTS.md"].replace("7.1", "7.2")}

    def make(name, files):
        work, bare = tmp / "work", tmp / f"o/{name}.git"
        for f, text in files.items():
            (work / f).parent.mkdir(parents=True, exist_ok=True)
            (work / f).write_text(text, encoding="utf-8")
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "x"],
                     ["clone", "-q", "--bare", ".", str(bare)]):
            sh("git", *args, cwd=work)
        shutil.rmtree(work)

    def branch(name):
        return "tested-up-to-7.2" in sh("git", "branch", "--list", cwd=tmp / f"o/{name}.git")

    def tamper(how):
        """Change the pushed branch. Commits and bases are added empty, so only the history differs."""
        work, bare, ref = tmp / "other", tmp / "o/fx.git", "refs/heads/tested-up-to-7.2"
        sh("git", "clone", "-q", "-b", "main" if how == "base" else "tested-up-to-7.2", str(bare), str(work))
        if how in ("commit", "base"):
            sh("git", "commit", "-q", "--allow-empty", "-m", "more", cwd=work)
        elif how == "merge":
            tree, first = (sh("git", "rev-parse", r, cwd=work).strip() for r in ("HEAD^{tree}", "HEAD^"))
            other = sh("git", "commit-tree", tree, "-m", "other", cwd=work).strip()
            merged = sh("git", "commit-tree", tree, "-p", first, "-p", other, "-m", "merge", cwd=work).strip()
            sh("git", "reset", "-q", "--soft", merged, cwd=work)
        else:
            if how == "mode":
                sh("git", "update-index", "--chmod=+x", "readme.txt", cwd=work)
            else:
                (work / f"{how}.bin").write_bytes(b"\0\1" if how == "binary" else b"more\n")
                sh("git", "add", f"{how}.bin", cwd=work)
            sh("git", "commit", "-q", "--amend", "--no-edit", cwd=work)
        sh("git", "fetch", "-q", str(work), "+HEAD:" + ("refs/heads/main" if how == "base" else ref), cwd=bare)
        shutil.rmtree(work)

    passed = [issue(1)]
    dup = [issue(3, site="**Could not finish**", run=5), issue(4, run=9), issue(2, unit="**Failed**, with the 7.2 test library", run=1)]
    cells = (
        # name, files, issues, args, wanted exit, text the output must contain, what else GitHub has
        ("pass, dry run", old, passed, [], 0, "READY    o/fx: #1 passed on 7.2-RC1; 4 file(s) to change; check by hand: AGENTS.md:6, NOTES.md:1", {}),
        ("already there", new, passed, [], 0, "CURRENT  o/fx", {}),
        ("declares a newer one", {"readme.txt": "Tested up to: 7.3\n"}, passed, [], 0, "CURRENT  o/fx", {}),
        ("declares nothing", {"a.txt": "x"}, passed, [], 0, "NONE     o/fx", {}),
        ("upgrade test got worse", old, [issue(1, site="**Something got worse**")], ["--open"], 4, "upgrade test: Something got worse", {}),
        ("upgrade test stopped", old, [issue(1, site="**Could not finish**")], ["--open"], 4, "Could not finish", {}),
        ("PHP tests failed", old, [issue(1, unit="**Failed**, with the 7.2 test library")], ["--open"], 4, "PHP tests: Failed", {}),
        ("no result", old, [], ["--open"], 4, "no beta result for WordPress 7.2", {}),
        ("result for another release", old, [issue(1, "7.3-beta1", release="7.3")], ["--open"], 4, "only for WordPress 7.3", {}),
        ("right title, wrong build", old, [issue(1, "7.1-RC2")], ["--open"], 4, "tested WordPress 7.1-RC2, not 7.2", {}),
        ("someone else's issue", old, [issue(1, who="mallory")], ["--open"], 4, "no beta result", {}),
        ("a result it can't read", old, [issue(1, body="- Upgrade test: Passed")], ["--open"], 4, "isn't a result this script can read", {}),
        ("duplicates, newest run passed", old, dup, [], 0, "READY    o/fx: #4", {}),
        ("duplicates, newest run failed", old, [issue(4, run=1), issue(3, site="**Could not finish**", run=5)], ["--open"], 4, "REFUSED  o/fx: #3", {}),
        ("a later beta1 rerun doesn't hide a failed RC", old, [issue(1, site="**Could not finish**"), issue(2, "7.2-beta1", run=9)], ["--open"], 4, "REFUSED  o/fx: #1", {}),
        ("GitHub unreachable isn't a missing result", old, None, ["--open"], 1, "ERROR    o/fx", {}),
        ("listed file no longer declares it", {**old, "AGENTS.md": "x"}, passed, ["--open"], 1, "the config lists AGENTS.md", {}),
        ("pull request already closed", old, passed, ["--open"], 0, "EXISTS   o/fx: pull request #7 is closed", {"prs": [pr(7, state="CLOSED", branch="tested-up-to-7.2")]}),
        ("a release that isn't out", old, passed, ["7.3", "--open"], 1, "", {}),
        ("a minor release", old, passed, ["7.2.1", "--open"], 1, "", {}),
        ("pass, opened", old, passed, ["--open"], 0, "OPENED   o/fx: https://github.com/o/fx/pull/99", {}),
        ("same bump on another branch, by title", old, passed, ["--open"], 0, "EXISTS   o/fx: pull request #8 is open",
         {"prs": [pr(8, "Bump tested up to for WordPress 7.2")]}),
        ("same bump on another branch, by its changes", old, passed, ["--open"], 0, "EXISTS   o/fx: pull request #8 is open and already changes readme.txt",
         {"prs": [pr(8, "Get ready", patch="@@ -2 +2 @@\n-Tested up to: 7.1\n+Tested up to: 7.2")]}),
        ("an unrelated pull request, opened", old, passed, ["--open"], 0, "OPENED   o/fx",
         {"prs": [pr(8, "Say tested up to WordPress 7.1", patch="@@ -1 +1 @@\n-x\n+y\n Tested up to: 7.2")]}),
        ("a fork's pull request, opened", old, passed, ["--open"], 0, "OPENED   o/fx",
         {"prs": [pr(8, "Tested up to 7.2", fork=True, branch="tested-up-to-7.2")]}),
        ("a newer run died before its report", old, passed, ["--open"], 4, "REFUSED  o/fx: #1 passed on 7.2-RC1, but run 5 ended in failure",
         {"runs": [ran(5, "failure"), ran(1)]}),
        ("a newer run died, then one had nothing to test", old, passed, ["--open"], 4, "run 5 ended in failure",
         {"runs": [ran(6), ran(5, "failure"), ran(1)]}),
        ("a rerun of the same run died", old, passed, ["--open"], 4, "run 1 ended in failure", {"runs": [ran(1, "failure")]}),
        ("a newer run is still going", old, passed, ["--open"], 4, "run 5 is still going",
         {"runs": [ran(5, None, "in_progress"), ran(1)]}),
        ("older failure and nothing to test since, opened", old, [issue(1, run=3)], ["--open"], 0, "OPENED   o/fx",
         {"runs": [ran(4), ran(3), ran(2, "failure")]}),
        ("the next release failed, opened", old, [issue(1), issue(2, "7.3-beta1", site="**Something got worse**", release="7.3", run=5)],
         ["--open"], 0, "OPENED   o/fx", {"runs": [ran(5, "failure"), ran(1)]}),
        ("branch pushed, pull request failed, opened", old, passed, ["--open"], 0, "OPENED   o/fx", {"left behind": "as pushed"}),
        ("branch with a mode change added", old, passed, ["--open"], 1, "its files differ", {"left behind": "mode"}),
        ("branch with a binary file added", old, passed, ["--open"], 1, "its files differ", {"left behind": "binary"}),
        ("branch with a line added", old, passed, ["--open"], 1, "its files differ", {"left behind": "line"}),
        ("branch with a commit added", old, passed, ["--open"], 1, "isn't one commit", {"left behind": "commit"}),
        ("branch on an older base", old, passed, ["--open"], 1, "isn't one commit", {"left behind": "base"}),
        ("branch with a second parent", old, passed, ["--open"], 1, "isn't one commit", {"left behind": "merge"}),
        ("an error object is named", old, {"message": "Server Error"}, [], 1, "ERROR    o/fx: GitHub's answer for repos/o/fx/issues isn't a list", {}),
        ("an error object with exit 0", old, {"message": "Server Error"}, [], 1, "READY    o/next: #1 passed", {"repos": ["o/fx", "o/next"]}),
    )
    bad = []
    try:
        for name, files, found, args, want, text, more in cells:
            shutil.rmtree(tmp / "o", ignore_errors=True)
            make("fx", files)
            make("next", files)
            github.clear()
            github.update({"issues": found, "runs": [], "prs": []} | more)
            config = tmp / "config.json"
            also = ["AGENTS.md"] if "AGENTS.md" in files else []
            config.write_text(json.dumps({"repos": [{"repo": r, "also": also} for r in more.get("repos", ["o/fx"])]}))
            buf = io.StringIO()
            if "left behind" in more:
                github["create fails"] = True
                os.environ["GIT_COMMITTER_DATE"] = "2026-01-01T00:00:00Z"  # yesterday's run, so another commit id
                with contextlib.redirect_stdout(buf):
                    run([*args, "--config", str(config)])
                github["create fails"] = False
                del os.environ["GIT_COMMITTER_DATE"]
                if more["left behind"] != "as pushed":
                    tamper(more["left behind"])
            opened[:], before = [], branch("fx")
            buf.truncate(0)
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                rc = run([*args, "--config", str(config)])
            if rc != want or text not in buf.getvalue():
                bad.append(f"{name}: want exit {want} with '{text}', got exit {rc}: {buf.getvalue().strip()}")
            wrote = bool(opened) or branch("fx") != before
            if wrote != name.endswith(", opened"):
                bad.append(f"{name}: {'pushed or opened something' if wrote else 'opened nothing'}")
            for f, content in new.items() if name.endswith(", opened") else ():
                got = sh("git", "show", f"tested-up-to-7.2:{f}", cwd=tmp / "o/fx.git") if branch("fx") else ""
                if got != content:
                    bad.append(f"{name}: {f} isn't what it should be: {got!r}")
            if name == "pass, opened" and not all(t in opened[0][1] for t in ("#1", "7.2-RC1", "NOTES.md:1")):
                bad.append(f"{name}: the pull request text leaves out the issue, the build or the mentions left alone")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for line in bad:
        print(f"FAIL {line}")
    print(f"bump-tested-up-to controls: {len(cells)} cells, {len(bad)} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--control"]:
        sys.exit(control())
    sys.exit(run(sys.argv[1:]))
