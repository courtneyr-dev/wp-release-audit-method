#!/usr/bin/env python3
"""Record the known vulnerabilities on a test site BEFORE you upgrade it.

A report that says "after upgrading to the RC, X is exploitable" is wrong if X was
already exploitable on the version you upgraded from. This takes a baseline from the
free WPVulnerability database (https://www.wpvulnerability.net, led by Javier Casares)
for the core version and every plugin version on the site, so a post-upgrade finding
can be compared with what was already known.

WPVulnerability is a discovery source, not a verdict (method/ecosystem-signals.md):
a hit here is a lead to confirm against the primary advisory, never a finding on its
own. The script only reads; it sends the API nothing but core versions and plugin slugs.

  python3 scripts/vuln-baseline.py core 7.0.2
  wp plugin list --fields=name,version --format=csv | python3 scripts/vuln-baseline.py plugins -
  python3 scripts/vuln-baseline.py plugins query-monitor:3.16.0 health-check:1.2.3
  python3 scripts/vuln-baseline.py --control            # self-test, offline

Output: one line per known vulnerability that affects the given version, then a summary.

Exit codes:
  0  nothing known affects the versions given
  4  at least one known vulnerability affects them (a result, not an error)
  3  nothing known, but at least one name or version has no record (not the same as clean)
  1  error (API unreachable, bad input)

Test seam: WP_AUDIT_WPVULN_DIR=<dir> reads <dir>/core-<version>.json,
<dir>/plugin-<slug>.json and <dir>/stable-check.json, so the controls run offline.
"""

import csv
import html
import io
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://www.wpvulnerability.net"
UA = "wp-release-audit (read-only vulnerability baseline)"


# PHP's version_compare() order. A number or the end of the version ranks as "release".
RANK = {"dev": 1, "alpha": 2, "a": 2, "beta": 3, "b": 3, "rc": 4, "pl": 6, "p": 6}
RELEASE = 5


def key(v):
    """Sort key matching PHP's version_compare(), except that 1.2 equals 1.2.0.

    Joining the digits instead reads 1.2.4-beta1 as 1.2.41, newer than a fix in 1.2.4, and
    calls a vulnerable beta clean. A word PHP doesn't know ranks lowest, as it does in PHP.
    """
    out = [(RELEASE, int(p)) if p.isdigit() else (RANK.get(p, 0), 0)
           for p in re.findall(r"[0-9]+|[a-z]+", re.sub(r"^v(?=[0-9])", "", v.strip().lower()))]
    return out + [(RELEASE, 0)] * (8 - len(out))


def clean(text):
    """API text and version headers are other people's. Keep them on one line, with no escapes."""
    return "".join(c if c.isprintable() else " " for c in str(text))


def fetch(kind, ident):
    fixture = os.environ.get("WP_AUDIT_WPVULN_DIR")
    if fixture:
        path = Path(fixture) / f"{kind}-{ident}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    req = urllib.request.Request(f"{API}/{kind}/{ident}/", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def core_releases():
    """Every stable core version WordPress.org knows, exactly as it names them."""
    fixture = os.environ.get("WP_AUDIT_WPVULN_DIR")
    if fixture:
        return set(json.loads((Path(fixture) / "stable-check.json").read_text(encoding="utf-8")))
    req = urllib.request.Request("https://api.wordpress.org/core/stable-check/1.0/",
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return set(json.loads(r.read().decode("utf-8")))


def in_range(version, op):
    """WPVulnerability's operator block: min/max version with ge/gt/le/lt."""
    v = key(version)
    lo, lo_op = op.get("min_version"), op.get("min_operator")
    hi, hi_op = op.get("max_version"), op.get("max_operator")
    if lo:
        if lo_op == "gt" and not v > key(lo):
            return False
        if lo_op in ("ge", None) and not v >= key(lo):
            return False
    if hi:
        if hi_op == "lt" and not v < key(hi):
            return False
        if hi_op in ("le", None) and not v <= key(hi):
            return False
    return True


def describe(vuln):
    """One line per vulnerability: its CVE IDs if any, else the first source's title."""
    srcs = vuln.get("source") or []
    cves = sorted({s.get("id") for s in srcs if re.fullmatch(r"CVE-[0-9]{4}-[0-9]{4,}", s.get("id") or "")})
    if cves:
        return ", ".join(cves)
    for s in srcs:
        if s.get("name"):
            return html.unescape(s["name"])[:110]
    return html.unescape(vuln.get("name") or "unnamed")


def fix_note(op):
    if str(op.get("unfixed")) == "1":
        return "no fixed version yet"
    hi, hi_op = op.get("max_version"), op.get("max_operator")
    if not hi:
        return "fix version not recorded"
    return f"fixed in {hi}" if hi_op == "lt" else f"fixed after {hi}"


def core(version):
    """The API answers "no vulnerabilities" for versions it has never heard of, including
    7.1.0 for 7.1 (79 records on 2026-12-25). So the version goes out exactly as
    WordPress.org names it, and one WordPress.org doesn't list is UNKNOWN, not clean."""
    if version not in core_releases():
        return None
    data = fetch("core", version)
    if data is None or data.get("error"):
        raise RuntimeError(f"no WPVulnerability record for core {version}")
    vulns = (data.get("data") or {}).get("vulnerability") or []
    return [("core", version, describe(v)) for v in vulns]


def plugin(slug, version):
    data = fetch("plugin", slug)
    # A slug the database doesn't hold comes back as success with every field null.
    if data is None or data.get("error") or not (data.get("data") or {}).get("name"):
        return None
    if not any(c.isdigit() for c in version):
        return None
    hits = []
    for v in (data.get("data") or {}).get("vulnerability") or []:
        op = v.get("operator") or {}
        if in_range(version, op):
            hits.append((slug, version, f"{describe(v)} [{fix_note(op)}]"))
    return hits


def parse_pairs(args):
    if args == ["-"]:
        text = sys.stdin.read()
        rows = list(csv.reader(io.StringIO(text)))
        pairs = []
        for row in rows:
            if len(row) < 2 or row[0] == "name":
                continue
            pairs.append((row[0].strip(), row[1].strip()))
        return pairs
    pairs = []
    for a in args:
        if ":" not in a:
            raise ValueError(f"'{a}' is not slug:version")
        s, v = a.split(":", 1)
        pairs.append((s, v))
    return pairs


def run(argv):
    if not argv or argv[0] not in ("core", "plugins"):
        print(__doc__, file=sys.stderr)
        return 1
    hits, unknown = [], []
    try:
        if argv[0] == "core":
            if len(argv) != 2:
                raise ValueError("core takes one version")
            hits = core(argv[1])
            if hits is None:
                hits, unknown = [], [f"core {argv[1]}"]
        else:
            for slug, version in parse_pairs(argv[1:]):
                h = plugin(slug, version)
                if h is None:
                    unknown.append(f"{slug} {version}".strip())
                else:
                    hits.extend(h)
    except (RuntimeError, ValueError, OSError) as e:
        print(f"vuln-baseline: {e}", file=sys.stderr)
        return 1
    for what, ver, lab in hits:
        print(clean(f"   KNOWN    {what} {ver}: {lab}"))
    for slug in unknown:
        print(clean(f"   UNKNOWN  {slug}: no record for this name and version, so not known to be clean"))
    print(f"summary: {len(hits)} known vulnerabilities affect these versions, "
          f"{len(unknown)} unknown. Leads only: confirm each against its advisory.")
    return 4 if hits else 3 if unknown else 0


def control():
    """Offline controls against fixtures/wpvulnerability/."""
    os.environ["WP_AUDIT_WPVULN_DIR"] = str(ROOT / "fixtures" / "wpvulnerability")
    bad = []
    import contextlib

    def quiet(args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = run(args)
        return rc, buf.getvalue()

    cells = (
        # name, args, wanted exit, text the output must contain
        ("core with a known CVE", ["core", "7.0.2"], 4, "CVE-2026-64638"),
        ("x.y core goes out unpadded", ["core", "7.1"], 4, "KNOWN"),
        ("clean core", ["core", "7.2"], 0, "summary: 0 known"),
        ("core version that doesn't exist", ["core", "99.9"], 3, "UNKNOWN"),
        ("padded core version", ["core", "7.1.0"], 3, "UNKNOWN"),
        ("release candidate", ["core", "7.3-RC1"], 3, "UNKNOWN"),
        ("plugin below the fix", ["plugins", "fixture-plugin:1.2.3"], 4, "fixed in 1.2.4"),
        ("plugin at the fixed version", ["plugins", "fixture-plugin:1.2.4"], 0, "0 unknown"),
        ("beta of the fixed version", ["plugins", "fixture-plugin:1.2.4-beta1"], 4, "fixed in 1.2.4"),
        ("patch after the fix", ["plugins", "fixture-plugin:1.2.4-p1"], 0, "0 unknown"),
        ("two-digit part", ["plugins", "fixture-plugin:1.2.10"], 0, "0 unknown"),
        ("escape codes in a title and version", ["plugins", "fixture-hostile:1.0\x1b[2J"], 4,
         "KNOWN    fixture-hostile 1.0 [2J: Bad  [31m title   KNOWN    core 9.9: fake"),
        ("plugin with a blank version", ["plugins", "fixture-plugin:"], 3, "UNKNOWN"),
        ("plugin not in the database", ["plugins", "fixture-absent:1.0"], 3, "UNKNOWN"),
    )
    for name, args, want, text in cells:
        rc, out = quiet(args)
        if rc != want or text not in out:
            bad.append(f"{name}: want exit {want} with '{text}', got exit {rc}")
    for line in bad:
        print(f"FAIL {line}")
    print(f"vuln-baseline controls: {len(cells) - len(bad)}/{len(cells)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--control"]:
        sys.exit(control())
    sys.exit(run(sys.argv[1:]))
