#!/usr/bin/env python3
"""Run plugin-check.yml's translation steps, as written, on small planted and clean plugins.

  python3 fixtures/translations/prove.py

It needs PyYAML, PHP, sha512sum and a connection, because it downloads WP-CLI as the workflow does.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load((ROOT / "plugin-theme-authors/ci/plugin-check.yml").read_text())
STEPS = WORKFLOW["jobs"]["translations"]["steps"]
download, audit = (next(s["run"] for s in STEPS if s.get("name") == n) for n in ("Download WP-CLI and check it", "Audit translated strings"))
temp = pathlib.Path(tempfile.mkdtemp())
bad = 0

HEAD = "<?php\n/**\n * Plugin Name: Case\n * Text Domain: case\n */\n"
WRONG = HEAD.replace("Domain: case", "Domain: something-else")
UNNUMBERED = "printf( __( 'Copied %d of %d files', 'case' ), 1, 2 );\n"
JS = "wp.i18n.sprintf( wp.i18n.__( 'Copied %d of %d files', 'case' ), 1, 2 );\n"
FIXED = "/* translators: 1: files copied, 2: all files */\nprintf( __( 'Copied %1$d of %2$d files', 'case' ), 1, 2 );\n"
TWO_NOTES = "".join(f"/* translators: %s: {n} */\nprintf( __( 'Hello %s', 'case' ), 'x' );\n" for n in ("name", "city"))
PLURAL = "/* translators: %d: count */\nprintf( _n( 'One file', '%d files', 2, 'case' ), 2 );\n"


def check(what, script, files, code, says, runner=None, domain="case"):
    """One line per case: did the script exit with this code and say this?"""
    global bad
    where = pathlib.Path(tempfile.mkdtemp(dir=temp))
    for name, text in files.items():
        (where / name).parent.mkdir(exist_ok=True)
        (where / name).write_text(text)
    done = subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=where, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, env={**os.environ, "RUNNER_TEMP": str(runner or temp), "TEXT_DOMAIN": domain})
    ok = done.returncode == code and says in done.stdout
    bad += not ok
    print(f"{'ok  ' if ok else 'BAD '} {what}: exit {done.returncode}" + ("" if ok else f", wanted {code} and '{says}'\n{done.stdout[-2000:]}"))


other = download.replace("/download/v3.0.1/wp-cli-3.0.1.phar", "/download/v2.12.0/wp-cli-2.12.0.phar")
assert other != download
swapped = temp / "swapped"
swapped.mkdir()
empty = temp / "empty"
empty.mkdir()
check("a download that isn't the expected file", other, {}, 1, "FAILED", swapped)
check("the expected download", download, {}, 0, "OK")
check("clean plugin", audit, {"case.php": HEAD + FIXED, "app.js": "wp.i18n.__( 'Save', 'case' );\n"}, 0, "No translation problems found.")
check("header ending in closing comment", audit, {"case.php": "<?php\n/* Plugin Name: Case\n * Text Domain: case*/\n" + FIXED}, 0, "No translation problems found.")
check("lowercase Text Domain header", audit, {"case.php": "<?php\n/**\n * plugin name: Case\n * text domain: case\n */\n" + FIXED}, 0, "No translation problems found.")
check("unnumbered placeholders in PHP", audit, {"case.php": HEAD + UNNUMBERED}, 1, "file=case.php,line=6::Multiple placeholders should be ordered.")
check("the same in JavaScript only", audit, {"case.php": HEAD, "app.js": JS}, 1, "file=app.js,line=1::Multiple placeholders should be ordered.")
check("two notes for one string", audit, {"case.php": HEAD + TWO_NOTES}, 1, "2 different translator comments")
check("a plural missing its placeholder", audit, {"case.php": HEAD + PLURAL}, 1, "Missing singular placeholder")
check("no Text Domain header", audit, {"case.php": HEAD.replace(" * Text Domain: case\n", "") + UNNUMBERED}, 1, "has no 'Text Domain' header")
check("the wrong Text Domain header", audit, {"case.php": WRONG + UNNUMBERED}, 1, "is 'something-else', but TEXT_DOMAIN is 'case'")
check("the wrong Text Domain header, clean strings", audit, {"case.php": WRONG + FIXED}, 1, "is 'something-else', but TEXT_DOMAIN is 'case'")
check("TEXT_DOMAIN as the starter ships it", audit, {"case.php": HEAD + UNNUMBERED}, 1, "TEXT_DOMAIN is empty", domain=WORKFLOW["env"]["TEXT_DOMAIN"])
check("the plugin is in a subdirectory", audit, {"plugin/case.php": HEAD + UNNUMBERED}, 1, "has a 'Plugin Name' header")
check("WP-CLI can't run", audit, {"case.php": HEAD}, 1, "didn't finish, so nothing was checked", empty)
sys.exit(bool(bad))
