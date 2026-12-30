#!/usr/bin/env python3
"""Report where a repository's public page has drifted from what its owner decided. Read only.

scripts/repo-drift.json records the description, homepage and topics each repository should
have. This compares them with GitHub, checks that the homepage loads and the community files
exist, and checks that "Tested up to" matches the current WordPress release, on GitHub and,
for a listed plugin, on WordPress.org. Plugin rows require a wporg slug or an explicit
null for no monitored listing. Optional release_check compares the tagged and downloaded
readmes, main PHP version, screenshot captions and a known guide target.

  python3 scripts/repo-drift.py             report, as the issue body the workflow posts
  python3 scripts/repo-drift.py --control   self-test, offline

Exit codes: 0 no drift, 3 drift found, 1 something couldn't be read or the self-test failed.
A failed read is never counted as no drift."""
import zipfile
from urllib.parse import urldefrag
import base64, contextlib, copy, io, json, pathlib, re, subprocess, sys, urllib.request

REGISTER = pathlib.Path(__file__).with_name("repo-drift.json")
COMMUNITY = {"readme": "README", "license": "license", "contributing": "contributing guide",
             "code_of_conduct": "code of conduct", "pull_request_template": "pull request template"}


class Missing(Exception):
    """The server answered that the thing doesn't exist."""


def github(path, *options):
    r = subprocess.run(["gh", "api", path, *options], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise Missing(path) if "HTTP 404" in r.stderr else OSError(r.stderr.strip()[:200])
    return json.loads(r.stdout)


def web(url, *, guide=False, archive=False):
    request = urllib.request.Request(url, headers={"User-Agent": "repo-drift"})
    with urllib.request.urlopen(request, timeout=30) as r:
        if archive:
            return r.read()
        body = r.read().decode("utf-8", "replace")
        if guide:
            validate_target(url, r.geturl(), body)
        return body


def validate_target(url, final, body):
    page, fragment = urldefrag(url)
    if urldefrag(final).url.rstrip("/") != page.rstrip("/"):
        raise ValueError(f"{url} redirected to {final}")
    if fragment and not re.search(r"""(?i:\sid)=["']""" + re.escape(fragment) + """["']""", body):
        raise ValueError(f"{url} has no matching fragment")


def check_release(want, listing, web):
    slug, options = want["wporg"], want["release_check"]
    version = listing["version"]
    drift = []
    if not re.fullmatch(r"[0-9][a-zA-Z0-9.-]*", version) or listing["slug"] != slug:
        raise ValueError("Invalid listing version or slug")
    stable = web(f"https://plugins.svn.wordpress.org/{slug}/tags/{version}/readme.txt")
    data = web(f"https://downloads.wordpress.org/plugin/{slug}.{version}.zip", archive=True)
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        php = package.read(f"{slug}/{options['main']}").decode()
        readme = package.read(f"{slug}/readme.txt").decode()
    header = re.search(r"(?im)^[ *\t]*Version:[ \t]*(\S+)", php)
    if not header or header[1] != version:
        drift.append(f"ZIP plugin version differs from {version}.")
    if stable.splitlines() != readme.splitlines():
        drift.append("Stable SVN and downloadable ZIP readmes differ.")
    tag = re.search(r"(?im)^Stable tag:[ \t]*(\S+)", stable)
    if not tag or tag[1] != version:
        drift.append("Stable readme names the wrong version.")
    section = re.search(r"(?ims)^== Screenshots ==[ \t]*\r?\n(.*?)(?=^== |\Z)", stable)
    rows = re.findall(r"(?m)^(\d+)\. (.+)$", section[1]) if section else []
    shots = listing["screenshots"]
    if not rows or len(rows) != len(shots) or any(
            key != str(i) or shots.get(key, {}).get("caption") != caption.strip()
            for i, (key, caption) in enumerate(rows, 1)):
        drift.append("Screenshot captions or order differ from the stable readme.")
    page = web(options["guide"], guide=True)
    if f"<title>{options['guide_title']}</title>" not in page:
        drift.append("The guide has the wrong page title.")
    return drift


def file_text(github, repo, path):
    try:
        return base64.b64decode(github(f"repos/{repo}/contents/{path}")["content"]).decode("utf-8", "replace")
    except Missing:
        return None


def release(version):
    """7.2.1 and 7.2 are the same release for "Tested up to"."""
    found = re.match(r"\s*(\d+\.\d+)", version or "")
    return found[1] if found else None


def code(value):
    """Text from elsewhere, as a code span: in the issue, @name notifies nobody and <!-- hides nothing."""
    fence = "`" * (max(map(len, re.findall("`+", value)), default=0) + 1)
    return f"{fence} {value} {fence}" if "`" in value else f"{fence}{value}{fence}"


def check(want, current, github, web):
    repo, drift = want["repo"], []
    have = github(f"repos/{repo}")
    for field in ("description", "homepage"):
        if not have[field]:
            drift.append(f"The {field} is empty.")
        elif have[field] != want[field]:
            drift.append(f"The {field} is {code(have[field])}. Recorded: {code(want[field])}.")
    if not have["topics"]:
        drift.append("There are no topics.")
    elif sorted(have["topics"]) != sorted(want["topics"]):
        extra, gone = set(have["topics"]) - set(want["topics"]), set(want["topics"]) - set(have["topics"])
        drift.append("Topics differ." + (f" Missing: {', '.join(sorted(gone))}." if gone else "") + (f" Not recorded: {', '.join(sorted(extra))}." if extra else ""))
    if have["homepage"]:
        try:
            web(have["homepage"])
        except OSError as e:
            drift.append(f"The homepage {code(have['homepage'])} didn't load ({code(str(e))}).")
    files = github(f"repos/{repo}/community/profile")["files"]
    absent = [name for key, name in COMMUNITY.items() if not files[key]]
    # Asked of GitHub, not looked up as a file: an account's .github repository can supply the policy.
    owner, name = repo.split("/")
    query = f'query={{repository(owner:"{owner}",name:"{name}"){{isSecurityPolicyEnabled}}}}'
    if not github("graphql", "-f", query)["data"]["repository"]["isSecurityPolicyEnabled"]:
        absent.append("security policy")
    if absent:
        drift.append(f"Missing community files: {', '.join(absent)}.")
    if want["header"]:  # null: this repository has no file that says which WordPress it was tested on
        header = re.search(r"(?im)^[\s*]*tested up to:\s*(\S+)", file_text(github, repo, want["header"]) or "")
        if not header:
            drift.append(f"{want['header']} has no \"Tested up to\".")
        elif release(header[1]) != current:
            drift.append(f"{want['header']} says tested up to {code(header[1])}. WordPress is at {current}.")
    if "wordpress-plugin" in want["topics"] and "wporg" not in want:
        drift.append("Plugin needs a WordPress.org slug or explicit null for no monitored listing.")
    elif want.get("release_check") and not want.get("wporg"):
        drift.append("Published plugin has no WordPress.org slug.")
    if want.get("wporg"):
        listing = json.loads(web(f"https://api.wordpress.org/plugins/info/1.0/{want['wporg']}.json"))
        listed = listing["tested"]
        if want.get("release_check"):
            drift.extend(check_release(want, listing, web))
        if release(listed) != current:
            drift.append(f"WordPress.org says tested up to {code(listed) if listed else 'nothing'}. WordPress is at {current}.")
    return drift


def report(register, github, web):
    try:
        offers = json.loads(web("https://api.wordpress.org/core/version-check/1.7/"))["offers"]
        version = next(o["version"] for o in offers if o["response"] == "upgrade")
        current = release(version)
        if not current:
            raise ValueError(f"{version!r} isn't a version")
    except (OSError, ValueError, KeyError, StopIteration) as e:
        print(f"Couldn't read the current WordPress release: {e!r}")
        return 1
    failed = found = 0
    for want in register:
        try:
            drift = check(want, current, github, web)
        except (zipfile.BadZipFile, OSError, ValueError, KeyError, TypeError, Missing, subprocess.TimeoutExpired) as e:
            failed += 1
            print(f"## {want['repo']}\n\n- Couldn't be checked: {e!r}\n")
            continue
        found += len(drift)
        if drift:
            print(f"## {want['repo']}\n\n" + "\n".join("- " + line for line in drift) + "\n")
    print(f"Checked {len(register) - failed} of {len(register)} repositories against WordPress {current}: {found} differences.")
    return 1 if failed or not register else 3 if found else 0


def control():
    want = {"repo": "o/r", "description": "D", "homepage": "https://h/", "topics": ["a", "b"], "header": "readme.txt", "wporg": "r"}
    text = lambda s: {"content": base64.b64encode(s.encode()).decode()}
    api = {"repos/o/r": {"description": "D", "homepage": "https://h/", "topics": ["b", "a"]},
           "repos/o/r/community/profile": {"files": {k: {"url": "x"} for k in COMMUNITY}},
           "graphql": {"data": {"repository": {"isSecurityPolicyEnabled": True}}},
           "repos/o/r/contents/readme.txt": text("=== R ===\nTested up to: 7.2\n")}
    pages = {"https://h/": "ok", "https://api.wordpress.org/plugins/info/1.0/r.json": '{"tested": "7.2.1"}',
             "https://api.wordpress.org/core/version-check/1.7/": '{"offers": [{"response": "upgrade", "version": "7.2.1"}]}'}

    def run(change=lambda a, p, w: None):
        a, p, w = copy.deepcopy(api), dict(pages), copy.deepcopy(want)
        change(a, p, w)

        def fake_github(path, *options):
            if path not in a:
                raise Missing(path)
            if isinstance(a[path], Exception):
                raise a[path]
            return a[path]

        def fake_web(url, *, guide=False, archive=False):
            if url not in p:
                raise OSError("HTTP Error 404")
            if guide:
                validate_target(url, *p[url])
                return p[url][1]
                return p[url][1]
            return p[url]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = report([w], fake_github, fake_web)
        return code, out.getvalue()

    cases = [("clean", lambda a, p, w: None, 0, "0 differences"),
             ("description", lambda a, p, w: a["repos/o/r"].update(description="E"), 3, "description is `E`"),
             ("description with a mention and a comment", lambda a, p, w: a["repos/o/r"].update(description="@octocat <!-- `x"), 3, "description is `` @octocat <!-- `x ``. Recorded: `D`."),
             ("description empty", lambda a, p, w: a["repos/o/r"].update(homepage="https://h/", description=None), 3, "description is empty"),
             ("homepage changed", lambda a, p, w: (a["repos/o/r"].update(homepage="https://i/"), p.update({"https://i/": "ok"})), 3, "homepage is `https://i/`"),
             ("empty on both sides", lambda a, p, w: (a["repos/o/r"].update(homepage=None, topics=[]), w.update(homepage="", topics=[])), 3, "no topics"),
             ("no version claimed", lambda a, p, w: (a.pop("repos/o/r/contents/readme.txt"), w.update(header=None)), 0, "0 differences"),
             ("homepage down", lambda a, p, w: p.pop("https://h/"), 3, "didn't load"),
             ("topic removed", lambda a, p, w: a["repos/o/r"].update(topics=["a"]), 3, "Missing: b"),
             ("topic added", lambda a, p, w: a["repos/o/r"].update(topics=["a", "b", "c"]), 3, "Not recorded: c"),
             ("no license", lambda a, p, w: a["repos/o/r/community/profile"]["files"].update(license=None), 3, "files: license"),
             ("no security policy", lambda a, p, w: a["graphql"]["data"]["repository"].update(isSecurityPolicyEnabled=False), 3, "security policy"),
             ("readme behind", lambda a, p, w: a.update({"repos/o/r/contents/readme.txt": text("Tested up to: 7.1")}), 3, "says tested up to `7.1`"),
             ("readme names a person", lambda a, p, w: a.update({"repos/o/r/contents/readme.txt": text("Tested up to: @octocat")}), 3, "says tested up to `@octocat`"),
             ("readme has no header", lambda a, p, w: a.update({"repos/o/r/contents/readme.txt": text("x")}), 3, "has no"),
             ("listing behind", lambda a, p, w: p.update({"https://api.wordpress.org/plugins/info/1.0/r.json": '{"tested": "7.1"}'}), 3, "WordPress.org says"),
             ("repository gone", lambda a, p, w: a.pop("repos/o/r"), 1, "Couldn't be checked"),
             ("GitHub down", lambda a, p, w: a.update({"repos/o/r": OSError("rate limit")}), 1, "Couldn't be checked"),
             ("security lookup fails", lambda a, p, w: a.update({"graphql": {"data": {"repository": None}}}), 1, "Couldn't be checked"),
             ("listing error page", lambda a, p, w: p.update({"https://api.wordpress.org/plugins/info/1.0/r.json": "<html>"}), 1, "Couldn't be checked"),
             ("WordPress version unreadable", lambda a, p, w: p.update({"https://api.wordpress.org/core/version-check/1.7/": "{}"}), 1, "Couldn't read"),
             ("WordPress version isn't a number", lambda a, p, w: (p.update({"https://api.wordpress.org/core/version-check/1.7/": '{"offers": [{"response": "upgrade", "version": "trunk"}]}'}), w.update(header=None, wporg=None)), 1, "Couldn't read")]
    failed = 0
    for name, change, code, says in cases:
        got, out = run(change)
        good = got == code and says in out
        failed += not good
        print("ok  " if good else "FAIL", name, "-> exit", got)
    with contextlib.redirect_stdout(io.StringIO()):
        empty = report([], None, lambda url: pages[url])
    failed += empty != 1
    print("ok  " if empty == 1 else "FAIL", "empty register -> exit", empty)
    options = {"main": "r.php", "guide_title": "Task", "guide": "https://h/task/#result"}
    stable = "Stable tag: 1.0\n== Screenshots ==\n1. First\n2. Second\n"

    def fixture(a, p, w, version="1.0", copy_text=stable, target="https://h/task/", html='<title>Task</title><h2 id="result">'):
        w.update(release_check=options)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as package:
            package.writestr("r/r.php", " * Version: " + version)
            package.writestr("r/readme.txt", stable)
        p["https://downloads.wordpress.org/plugin/r.1.0.zip"] = buf.getvalue()
        p["https://plugins.svn.wordpress.org/r/tags/1.0/readme.txt"] = copy_text
        p["https://api.wordpress.org/plugins/info/1.0/r.json"] = json.dumps({
            "slug": "r", "version": "1.0", "tested": "7.2",
            "screenshots": {"1": {"caption": "First"}, "2": {"caption": "Second"}}})
        p[options["guide"]] = (target, html)

    def plugin(a, p, w):
        a["repos/o/r"]["topics"] = w["topics"] = ["wordpress-plugin"]
        w.pop("wporg")

    for name, change, expected, message in [
        ("legacy plugin without mapping", plugin, 3, "needs a WordPress.org slug"),
        ("soft homepage", lambda *args: fixture(*args, html='<title>Home</title><h2 id="result">'), 3, "wrong page title"),
        ("published without slug", lambda a, p, w: w.update(release_check=options, wporg=None), 3, "no WordPress.org slug"),
        ("GitHub only", lambda a, p, w: (plugin(a, p, w), w.update(wporg=None)), 0, "0 differences"),
        ("distinct GitHub wording", fixture, 0, "0 differences"),
        ("stale stable", lambda *args: fixture(*args, copy_text=stable+"extra"), 3, "readmes differ"),
        ("wrong ZIP version", lambda *args: fixture(*args, version="1.1"), 3, "ZIP plugin version"),
        ("homepage redirect", lambda *args: fixture(*args, target="https://h/"), 1, "redirected"),
        ("missing fragment", lambda *args: fixture(*args, html="<p>result</p>"), 1, "matching fragment"),
        ("caption order", lambda *args: fixture(*args, copy_text=stable.replace("1. First\n2. Second", "2. Second\n1. First")), 3, "captions")]:
        status, out = run(change)
        good = status == expected and message in out
        failed += not good
        print("ok  " if good else "FAIL", name, "-> exit", status)
    return int(bool(failed))


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--control"]):
        sys.exit(__doc__)
    sys.exit(control() if sys.argv[1:] else report(json.loads(REGISTER.read_text()), github, web))
