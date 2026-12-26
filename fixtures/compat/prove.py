#!/usr/bin/env python3
"""Run wp-compat.yml's object cache and PHP floor steps, as written, on planted and clean plugins.

Run it through the script that sets up the WordPress test library. It needs the sqlite3 extension:

  WP_AUDIT_DB_HOST=... WP_AUDIT_DB_NAME=... WP_AUDIT_DB_USER=... WP_AUDIT_DB_PASS=... \\
  WP_TESTS_PHPUNIT_POLYFILLS_PATH=/path/to/vendor/yoast/phpunit-polyfills PHPUNIT=/path/to/vendor/bin/phpunit \\
    bash scripts/plugin-beta-tests.sh 7.2 fixtures/compat python3 prove.py
"""
import os
import pathlib
import subprocess
import sys
import tempfile

import yaml

HERE = pathlib.Path(__file__).resolve().parent
JOBS = yaml.safe_load((HERE / "../../plugin-theme-authors/ci/wp-compat.yml").read_text())["jobs"]
CONTENT = pathlib.Path(os.environ["WP_CORE_DIR"]) / "wp-content"
TEMP = tempfile.mkdtemp()
PHPUNIT = '"$PHPUNIT" --no-configuration --do-not-cache-result --bootstrap bootstrap.php --test-suffix test-clear.php .'
bad = 0


def step(job, name):
    return next(s["run"] for s in JOBS[job]["steps"] if s.get("name") == name)


def check(what, script, where, code, text, **env):
    """One line per case: did the script exit with this code and say this?"""
    global bad
    done = subprocess.run(["bash", "-e", "-c", script], cwd=HERE / where, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, env={**os.environ, "RUNNER_TEMP": TEMP, **env})
    ok = done.returncode == code and all(t in done.stdout for t in text)
    bad += not ok
    print(f"{'ok  ' if ok else 'BAD '} {what}: exit {done.returncode}" + ("" if ok else f", wanted {code} and {text}\n{done.stdout[-3000:]}"))


def forget():
    for f in CONTENT.glob(".ht.object-cache*"):
        f.unlink()


used = step("matrix", "Check that the tests used the object cache")
floor = step("php-floor", "Check the code against the Requires PHP header")

check("no object cache, planted plugin passes, which is why the leg exists", PHPUNIT, "cache", 0, ["OK (1 test"], FAULT="rows")
check("no object cache, the check notices", used, "cache", 1, ["The tests ran without the object cache"])
turn_on = step("matrix", "Turn on the object cache")
check("another version of the object cache is refused", turn_on.replace("1.7.0.zip", "1.6.6.zip"), "cache", 1, ["FAILED"])
check("the object cache is copied in", turn_on, "cache", 0, ["OK"])
check("object cache, planted plugin", PHPUNIT, "cache", 1, ["The lookup is still served after clearing"], FAULT="rows")
check("object cache, the check finds its file", used, "cache", 0, [".ht.object-cache"])
forget()
check("object cache, clean plugin", PHPUNIT, "cache", 0, ["OK (1 test"], FAULT="")
check("object cache, the check finds its file again", used, "cache", 0, [".ht.object-cache"])

check("PHPStan installs outside the plugin", step("php-floor", "Install PHPStan outside the repository"), "floor-sound", 0, [])
check("PHP floor, planted plugin", floor, "floor-planted", 1, ["Checking against PHP 8.2", "mb_trim", "json_validate", "Class constants with native types"])
check("PHP floor, clean plugin", floor, "floor-sound", 0, ["Checking against PHP 8.2", "No errors"])
check("PHP floor, no header", floor, "cache", 1, ["No 'Requires PHP' header"])
sys.exit(bool(bad))
