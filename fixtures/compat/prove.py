#!/usr/bin/env python3
"""Run wp-compat.yml's object cache, PHP floor and abilities steps, as written, on planted and clean plugins.

Run it through the script that sets up the WordPress test library. It needs the sqlite3 extension:

  WP_AUDIT_DB_HOST=... WP_AUDIT_DB_NAME=... WP_AUDIT_DB_USER=... WP_AUDIT_DB_PASS=... \\
  WP_TESTS_PHPUNIT_POLYFILLS_PATH=/path/to/vendor/yoast/phpunit-polyfills PHPUNIT=/path/to/vendor/bin/phpunit \\
    bash scripts/plugin-beta-tests.sh 7.2 fixtures/compat python3 prove.py
"""
import hashlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

import yaml

HERE = pathlib.Path(__file__).resolve().parent
JOBS = yaml.safe_load((HERE / "../../plugin-theme-authors/ci/wp-compat.yml").read_text())["jobs"]
CONTENT = pathlib.Path(os.environ["WP_CORE_DIR"]) / "wp-content"
CLEARED_ON_EXIT = tempfile.TemporaryDirectory()
TEMP = CLEARED_ON_EXIT.name
PHPUNIT = '"$PHPUNIT" --no-configuration --do-not-cache-result --bootstrap bootstrap.php --test-suffix test-clear.php .'
# Published plugins, by version and by the sha256 of the zip on WordPress.org.
PUBLISHED = {
    "akismet": ("5.7.2", "a098f4edb7fd303f45fd52a4e21c3065eb2ceba76c75481fa6396b89be48b613"),
    "classic-editor": ("1.7.0", "7cc7799b0b7d820fbb7528dbff8027c736e52513992416cb37279f44d3d9dd77"),
    "bbpress": ("2.6.25", "4c4b2f453c726f0a2f54eb02ae6c8a2738c59d6b55e186fcac4813b945739ac8"),
}
bad = 0


def step(job, name):
    return next(s["run"] for s in JOBS[job]["steps"] if s.get("name") == name)


def check(what, script, where, code, text, **env):
    """One line per case: did the script exit with this code and say this?"""
    global bad
    done = subprocess.run(["bash", "-e", "-c", script], cwd=HERE / where, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, env={**os.environ, "RUNNER_TEMP": TEMP, "TMPDIR": TEMP, **env})
    ok = done.returncode == code and all(t in done.stdout for t in text)
    bad += not ok
    print(f"{'ok  ' if ok else 'BAD '} {what}: exit {done.returncode}" + ("" if ok else f", wanted {code} and {text}\n{done.stdout[-3000:]}"))


def published(slug):
    version, wanted = PUBLISHED[slug]
    body = urllib.request.urlopen(f"https://downloads.wordpress.org/plugin/{slug}.{version}.zip", timeout=60).read()
    if hashlib.sha256(body).hexdigest() != wanted:
        sys.exit(f"BAD  {slug} {version} isn't the zip this was written with")
    zipfile.ZipFile(io.BytesIO(body)).extractall(pathlib.Path(TEMP) / "published")
    return pathlib.Path(TEMP) / "published" / slug


def written(**files):
    """A plugin written here instead of kept as a fixture, because the repository's PHP lint reads every fixture."""
    where = pathlib.Path(tempfile.mkdtemp(dir=TEMP))
    for name, text in files.items():
        (where / f"{name}.php").write_text(text)
    return where


def abilities(what, plugin, code, text, test=None, named="test-abilities.php", only_look=False, also=None, **env):
    """The abilities job's own two steps, on a plugin laid out the way `wp scaffold plugin-tests` does it."""
    where = pathlib.Path(tempfile.mkdtemp(dir=TEMP))
    files = {"plugin.php": plugin, "vendor/bin/phpunit": '#!/bin/sh\nexec "$PHPUNIT" --do-not-cache-result "$@"\n',
             "phpunit.xml.dist": '<phpunit bootstrap="tests/bootstrap.php"><testsuites><testsuite name="t"><directory prefix="test-" suffix=".php">./tests/</directory></testsuite></testsuites></phpunit>',
             "tests/bootstrap.php": (HERE / "../abilities/bootstrap.php").read_text().replace("/abilities.php", "/../plugin.php")}
    if test:
        files[f"tests/{named}"] = test
    files.update(also or {})
    for name, content in files.items():
        (where / name).parent.mkdir(parents=True, exist_ok=True)
        (where / name).write_text(content)
    (where / "vendor/bin/phpunit").chmod(0o755)
    # Each step in its own shell, with only the outputs the workflow hands over.
    look, run = step("abilities", "Look for abilities"), step("abilities", "Test every ability")
    script = f'( {look}\n)\n. "$GITHUB_OUTPUT"\n[ "${{found:-}}" != 1 ] || (\nexport CLASS="$class"\nunset found class calls file files\n{run}\n)'
    if only_look:
        script = look + '\ncat "$GITHUB_OUTPUT"'
    (where / "output").write_text("")
    check(f"abilities, {what}", script, where, code, text, GITHUB_OUTPUT=str(where / "output"), **env)


def forget():
    for f in CONTENT.glob(".ht.object-cache*"):
        f.unlink()


used = step("matrix", "Check that the object cache started")
floor = step("php-floor", "Check the code against the Requires PHP header")

check("no object cache, planted plugin passes, which is why the leg exists", PHPUNIT, "cache", 0, ["OK (1 test"], FAULT="rows")
check("no object cache, the check notices", used, "cache", 1, ["The object cache never started"])
turn_on = step("matrix", "Turn on the object cache")
check("another version of the object cache is refused", turn_on.replace("1.7.0.zip", "1.6.6.zip"), "cache", 1, ["FAILED"])
check("the object cache is copied in", turn_on, "cache", 0, ["OK"])
check("object cache, planted plugin", PHPUNIT, "cache", 1, ["The lookup is still served after clearing"], FAULT="rows")
check("object cache, the check finds its file", used, "cache", 0, [".ht.object-cache"])
forget()
check("object cache, clean plugin", PHPUNIT, "cache", 0, ["OK (1 test"], FAULT="")
check("object cache, the check finds its file again", used, "cache", 0, [".ht.object-cache"])

check("PHPStan installs outside the plugin", step("php-floor", "Install PHPStan outside the repository"), "floor-sound", 0, [])
check("PHP floor, planted plugin", floor, "floor-planted", 1, [
    "Checking against PHP 7.4", "\nplugin.php:12: ", "\nplugin.php:15: Function mb_trim", "\nplugin.php:16: Function json_validate",
    "\nplugin.php:17: Instantiated class WeakMap", "\nplugin.php:19: Function mb_trim",
    "\nplugin.php:21: Access to undefined constant ReflectionClassConstant::IS_FINAL"])
check("PHP floor, clean plugin with its floor in readme.txt", floor, "floor-sound", 0, ["Checking against PHP 5.6 (PHPStan's 70100)", "Nothing newer"])
check("PHP floor, no floor declared", floor, "cache", 1, ["No 'Requires PHP'"])
MAIN = "<?php\n/**\n * Plugin Name: Written\n * Requires PHP: 7.4\n */\necho mb_trim( ' a ' );\n"
check("PHP floor, a file PHPStan can't parse", floor, written(plugin=MAIN + "echo (;\n"), 1, [
    "Checking against PHP 7.4", "\nplugin.php:7: Syntax error", "couldn't parse"])
library = "<?php\n/**\n * Library Name: Bundled\n * Requires PHP: 8.4\n */\n"
check("PHP floor, a library with its own floor sorts first", floor, written(plugin=MAIN, a_library=library), 1, [
    "Checking against PHP 7.4", "\nplugin.php:6: Function mb_trim not found"])
check("PHP floor, only a library declares one", floor, written(plugin=MAIN.replace("Requires PHP", "Needs"), a_library=library), 1, ["No 'Requires PHP'"])
vendor_dir = written(plugin="<?php\n/**\n * Plugin Name: VendorBoundary\n * Requires PHP: 7.4\n */\n")
(vendor_dir / "vendor-dashboard").mkdir()
(vendor_dir / "vendor-dashboard" / "bad.php").write_text("<?php\necho mb_trim( ' a ' );\n")
check("PHP floor, folder starting with vendor is still checked", floor, vendor_dir, 1, ["vendor-dashboard/bad.php:2: Function mb_trim not found"])
vendor_prefixed = written(plugin="<?php\n/**\n * Plugin Name: VendorPrefixed\n * Requires PHP: 7.4\n */\n")
(vendor_prefixed / "vendor-prefixed").mkdir()
(vendor_prefixed / "vendor-prefixed" / "lib.php").write_text("<?php\necho mb_trim( ' a ' );\n")
check("PHP floor, vendor-prefixed is excluded", floor, vendor_prefixed, 0, ["Nothing newer"])
for slug, says in {"akismet": "PHP 7.2", "classic-editor": "PHP 5.2.4 (PHPStan's 70100)", "bbpress": "crashes on includes/common/attachments.php"}.items():
    where = published(slug)
    check(f"PHP floor, {slug} as published", floor, where, 0, [says, "Nothing newer"])
    (where / "planted.php").write_text("<?php\necho mb_trim( ' a ' );\n")
    check(f"PHP floor, {slug} with a planted call", floor, where, 1, [says, "\nplanted.php:2: Function mb_trim not found"])
check("PHP floor, PHPStan can't start", floor.replace("newest=80699", "newest=99999"), "floor-sound", 1, ["PHPStan didn't finish"])

SOUND = (HERE / "../abilities/abilities.php").read_text()
STARTER = (HERE / "../../plugin-theme-authors/starter-tests/phpunit/test-abilities.php").read_text()
MINE = STARTER.replace("PREFIX = 'myplugin/'", "PREFIX = 'acme/'")
after_look = [s.get("if") for s in JOBS["abilities"]["steps"] if "uses" not in s][1:]
assert after_look == ["steps.look.outputs.found == '1'"] * 3, after_look
NO_CASES = MINE.replace("return array(\n\t\t\t'myplugin/list-items'", "return array();\n\t\treturn array(\n\t\t\t'myplugin/list-items'")
NONE = "<?php\n/* Plugin Name: None. It doesn't call wp_register_ability( 'acme/none' ). */\nfunction_exists( 'wp_register_ability' );\n"
CALL = "add_action( 'wp_abilities_api_init', fn() => \\wp_register_ability( 'acme/list', array() ) );\n"
assert NO_CASES != MINE != STARTER
abilities("clean plugin", SOUND, 0, ["OK (16 tests", "::notice::Abilities tested: 3."], STARTER, FAULT="")
abilities("too open", SOUND, 1, ["told this subscriber yes, so the test didn't run it"], STARTER, FAULT="open")
abilities("a refused write that answers 200", SOUND, 1, ["told this subscriber no, but answered 200"], STARTER, FAULT="refused-as-200")
abilities("plugin with none and no test", NONE, 0, ["::notice::No abilities to test: nothing here calls"])
abilities("test file in a plugin with none", NONE, 1, ["./tests/test-abilities.php tests abilities, but nothing here calls"], STARTER)
abilities("plugin with some and no test", NONE + CALL, 1, ["./plugin.php:4\n", "nothing tests them"])
abilities("plugin with some and the starter test untouched", SOUND.replace("myplugin/", "acme/"), 1, ["Registered, apart from core's: acme/list-items, acme/read-log, acme/rename-item."], STARTER, FAULT="")
abilities("plugin with some, and the wrong PREFIX", SOUND, 1, ["ran and tested no ability"], NO_CASES, FAULT="")
abilities("a package registers them", "<?php\n/* Plugin Name: P */\nrequire __DIR__ . '/vendor/acme/abilities.php';\n", 0, ["::notice::Abilities tested: 3."], STARTER, also={"vendor/acme/abilities.php": SOUND}, FAULT="")
abilities("indented final class", SOUND, 0, ["::notice::Abilities tested: 3."], STARTER.replace("\nclass Test_", "\n\tfinal class Test_"), FAULT="")
# PHP won't let a readonly class extend WP_UnitTestCase, so this one goes no further than finding the name.
abilities("final readonly class", SOUND, 0, ["found=1\nclass=Test_Abilities\n"], STARTER.replace("\nclass Test_", "\nfinal readonly class Test_"), only_look=True)
abilities("class name it can't read", SOUND, 1, ["::error::Couldn't read the class name in ./tests/test-abilities.php"], STARTER.replace("\nclass Test_", "\n#[Small] class Test_"), FAULT="")
abilities("a folder that only starts with vendor", NONE, 1, ["./includes/vendor-dashboard/abilities.php:2\n", "nothing tests them"], also={"includes/vendor-dashboard/abilities.php": "<?php\n" + CALL})
abilities("a package with a prefix, and no test", NONE, 0, ["::notice::No abilities to test"], also={"vendor-prefixed/acme/abilities.php": "<?php\n" + CALL, "vendor_prefixed/acme/abilities.php": "<?php\n" + CALL})
REFUSES = "public function test_refuses_everyone_else_with_403( $name ) {\n"
assert STARTER.count(REFUSES) == 1
abilities("test that never calls the ability", SOUND, 1, ["This test did not perform any assertions"], STARTER.replace(REFUSES, REFUSES + "\t\treturn;\n"), FAULT="")
abilities("test allowed without assertions doesn't count", SOUND, 1, ["ran and tested no ability"], STARTER.replace("/** @dataProvider names */\n\t" + REFUSES, "/**\n\t * @dataProvider names\n\t * @doesNotPerformAssertions\n\t */\n\t" + REFUSES + "\t\treturn;\n"), FAULT="")
abilities("test in a file that phpunit.xml leaves out", SOUND, 1, ["PHPUnit didn't run Test_Abilities"], STARTER, "AbilitiesTest.php", FAULT="")
sys.exit(bool(bad))
