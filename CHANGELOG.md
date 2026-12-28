# Changelog

Notable changes to the method and toolkit. This project has no releases — it tracks WordPress's
cadence rather than its own, so entries are grouped by what changed.

## Unreleased

### Added: three PHP checks to run by hand (2026-12-28)

Run each with `wp eval-file` on a throwaway site. `scripts/x-serial-01-fixed-point.php` re-saves
unchanged posts and reports any byte that moved. `scripts/kses-allowlist-roundtrip.php` lists which
inline CSS values survive `wp_kses_post()`. `scripts/viewport-unit-sweep.php` checks a theme's own
viewport breakpoints from `theme.json` to the rendered media queries.

### Fixed: a wrong text domain no longer passes the translation check (2026-12-26)

`plugin-theme-authors/ci/plugin-check.yml` has a new value to fill in, `TEXT_DOMAIN`. The translation
job fails while it's empty or differs from the plugin's `Text Domain` header. Before this, a wrong
header hid every string and the job passed. If you copied the file earlier, copy it again and set
the value.

### Added: an abilities job in the compatibility starter (2026-12-26)

`plugin-theme-authors/ci/wp-compat.yml` runs `test-abilities.php` on current WordPress. A plugin
that registers abilities without testing them fails. When the job finds no abilities and no test for
them, it passes and the run says so. The README lists what it can't see.

The test now asks an ability's permission check before it runs the ability. Until now it ran first,
so an ability that let the wrong person in really did its work before the test reported it.
`fixtures/abilities/prove.sh` breaks the plugin 17 ways and fails if the write ever runs for someone
it should refuse.

### Added: an object cache leg and a PHP floor job in the compatibility starter (2026-12-26)

`plugin-theme-authors/ci/wp-compat.yml` runs your tests once more with SQLite Object Cache 1.7.0,
and checks with PHPStan for functions, classes and some syntax newer than your `Requires PHP` header.
`fixtures/compat/prove.py` runs both sets of steps, as written, on planted and clean plugins, and
the PHP floor on Akismet, Classic Editor and bbPress as published. The self-test workflow runs it.

### Added: a check of translated strings in the Plugin Check starter (2026-12-26)

`plugin-theme-authors/ci/plugin-check.yml` runs `wp i18n audit` from WP-CLI 3.0.1 and fails when it
finds a problem. The command exits 0 either way. It reads JavaScript, which Plugin Check doesn't.
It doesn't find text that was never wrapped for translation.

### Added: a before-and-after list of what a site stores (2026-12-26)

`scripts/state-snapshot.sh` lists a site's options, cron events, rewrite patterns, tables, roles,
capabilities, meta keys, taxonomies and post types. With `--since` it compares that list with an
earlier one, which shows what a plugin left after you uninstalled it.

### Added: a monthly check for repository drift (2026-12-26)

`scripts/repo-drift.py` compares each repository's description, homepage and topics with
`scripts/repo-drift.json`, and checks its community files and "Tested up to". The Repository drift
workflow runs it on the 3rd of each month and keeps one issue while something differs.

### Added: the upstream watch reads Forgejo and Gitea servers (2026-12-26)

An `upstream` that starts with `https://` in `sources/upstream-watch.csv` is read from that server
instead of GitHub. The first one is Awesome WordPress, Javier Casares's list of maintained
WordPress tools.

### Added: "Tested up to" pull requests from beta results (2026-12-26)

`scripts/bump-tested-up-to.py` takes a WordPress release, reads the issue the beta check keeps in
each repository listed in `scripts/bump-tested-up-to.json`, and prepares the change where the result
is a pass. It refuses on a failure, a missing result, another release, or a later run that failed
without updating the issue. It opens nothing without `--open`.

### Added: a starter test for the Abilities API (2026-12-25)

`plugin-theme-authors/starter-tests/phpunit/test-abilities.php` runs every ability a plugin
registers over REST, as someone allowed and as someone who isn't.
`fixtures/abilities/prove.sh` breaks a small plugin 15 ways and checks that each one fails the test
meant to catch it. The self-test workflow runs it on WordPress 7.1.5 and 7.2.

Since 2026-12-26 it also fails an ability whose permission check says yes to someone the ability
then refuses. REST answers 403 either way, so the status alone doesn't show it.

Don't use `'properties' => new stdClass()` for an ability with no input. Core stops with a fatal
error when a client sends any property. Leave `properties` out and core answers 400.

### Added: the beta check as a workflow other repositories call (2026-12-25)

`.github/workflows/plugin-beta.yml` runs the comparison and the upgrade test for any repository
that calls it, and keeps one issue per release.
`plugin-theme-authors/ci/wp-beta.yml` is the copy to start from.
A self-test sends the `breaks` and `sound` fixtures through it and fails unless every planted
failure is reported and the sound plugin passes.

When the test can't finish, the report now says where it stopped. A failed login names the box that
was empty or wrong, whether the form was sent and what WordPress answered, with a screenshot. Values
are never written down.

### Added: plugin testing that starts at Beta 1 and follows the changes (2026-12-25)

`scripts/release-focus.sh` compares two WordPress packages and intersects the difference with a
plugin or theme. It automates steps 2 and 3 of the release-diff method, which until now meant
reading dev notes into a list of names by hand. It tokenizes PHP, so an edit to a comment isn't a
change, and it matches `save_post_recipe` to core's `save_post_{$post->post_type}`, a blind spot
the grep method lists.

`scripts/plugin-beta-site.sh` then upgrades a real site. It saves a post holding each changed core
block the plugin uses, upgrades in place, reopens it, and reports only what got worse.

- Backtest across 12 plugin and theme repositories, 7.1.5 as the old build: 7.2 final touches 441
  things they use, and 7.2-beta1 already showed 414 of them (94%).
- Neither 7.2 build changed anything in the "could break" group for the 12 repositories tried, so
  `fixtures/release-focus/` plants one of each kind, and `breaks/` fails five ways after an upgrade.
  The upgrade test caught all five and ignored the console error that was there before.
- Not covered: JavaScript inside `@wordpress/*` packages is reported as "rebuilt", not by export.

### Added: known-vulnerability baseline (2026-12-25)

`scripts/vuln-baseline.py` lists the known vulnerabilities in a core version and a site's plugin
versions, from the WPVulnerability API, so a finding made after an upgrade can be compared with
what was already known before it. Fourteen offline controls run in `check-repo.py`.

Versions compare the way PHP's `version_compare()` does. The first merged copy joined the digits in
each part, so `1.2.4-beta1` read as 1.2.41 and passed as newer than a fix in 1.2.4. Text from the
API prints on one line with escape codes removed.

The first draft failed in the worst direction. It padded `7.1` to `7.1.0`, and the API answers
"no vulnerabilities" for any version it doesn't recognize, so 7.1 looked clean while 79 records
existed. A fixture captured from that padded request then locked the wrong answer in as a passing
control. Versions now go out exactly as WordPress.org names them, and anything without a record
is UNKNOWN with its own exit code.

### Added: "Tested up to" check against the current release (2026-12-25)

`scripts/tested-up-to.sh` reads the current stable release from api.wordpress.org's
version-check endpoint on every run and compares each plugin's "Tested up to" major.minor with
it, so no release number lives in the script. On 2026-12-25, with 7.2 current, 5 of the 7
plugins `seed-test-content.sh` installs were behind: health-check (6.6), wordpress-importer
(6.8), create-block-theme (6.9), debug-bar (7.0) and test-reports (7.1). The seed now prints
this as step 1b and never fails on it. `check-repo.py` adds 8 calibration cells against
captured responses in `fixtures/plugin-info/`; one raises the pinned release to 7.3 and requires
a plugin that was current to flip to BEHIND, which fails if anyone hardcodes a version.
WordPress Importer and Create Block Theme were also flagged "not tested with 7.0" on Javier
Casares's WordPress Awesome list (git.robotstxt.es/WordPress/awesome), which prompted the check.

### Added: T2 browser cells script (2026-11-26)

[`scripts/t2-browser-cells.mjs`](scripts/t2-browser-cells.mjs) runs the 16 T2 cells of `pilots/release-day/sweep-matrix.csv` in a real admin UI, 14 on a single site and 2 on a subdirectory network. Run it on the build under test and on the prior stable, then compare the two `.jsonl` files. Each cell reads its result back through WP-CLI, so a page that looks right but saved nothing fails.

- Controls from the 7.2 RC3 run: the same cells pass on RC3 and on 7.1.5 scratch copies (14 and 14 single-site, 2 and 2 on a network). A 7.1.5 copy that still held RC3's `db_version` fails all 14, which is the negative control.
- Limits: headless Chromium needs view transitions off (the script does it at launch), each cell exercises one path, and no build produced a console error, so the console-error check has no positive control yet.
- Eight lessons from the run are in `learning/failure-mode-register.csv` (FM-63 to FM-70) and `learning/method-change-proposals.csv` (MC-30 to MC-37), all PROPOSED.

### Added — wp-docs-draft skill (2026-11-17)

[`skills/wp-docs-draft/`](skills/wp-docs-draft/) drafts or revises an official WordPress documentation article and prepares its screenshots. Built from the 7.2 docs checklist work and three read-throughs of the Docs team's own pages: the Documentation Style Guide (104 subpages), the workflows handbook plus the tracker's templates and automation, and the screenshot rules checked against 109 live HelpHub images.

- References: style rules with the conflicts between pages and a governing pick for each; the path to live (tracker issue, `/assign` and `/review`, a team member with HelpHub access publishes); screenshots (where they're stored, the rules, what no page specifies); article structures.
- `scripts/check-draft.py` runs 43 mechanical style checks; `scripts/tests/test-check-draft.sh` proves a clean draft has none and a bad draft trips every one. `scripts/style-guide-pin.sh` reports whether the Style Guide repo moved since a pinned commit.
- Screenshots use the generic `wp-screenshots` skill and WordPress.org conventions.
- Drafts and checks only. It never posts, labels, uploads or publishes.

### Added — wp-docs-release-audit skill (2026-11-17)

[`skills/wp-docs-release-audit/`](skills/wp-docs-release-audit/) checks a release's documentation plan against what shipped and drafts one comment of only what's missing. It was built from the [7.2 docs checklist](https://github.com/WordPress/Documentation-Issue-Tracker/issues/2567) audited at RC1, which found a reverted feature still listed, a wrong ticket, four of seven "(verify)" items that weren't new, didn't exist or weren't in the build, and missing items in Media, Advanced Administration and developer docs.

- Sources and traps, from the 7.2 run: Trac only through its MCP (the site challenges scripts); blessed tasks as their own query, because the checklist's source query excluded the Random content redirect and the new MySQL recommendation; read the ticket's type before citing a number; dev notes lag later commits; reverts after the dev note.
- Five scripts: `fetch-issue.sh` (saves an issue and says whether it changed), `check-gutenberg-refs.sh`, `check-doc-urls.sh`, `devnotes.py` and `topic-overlap.py`.
- Read-only. The operator pastes the comment.

### Added — wp-call-for-testing skill (2026-11-12)

[`skills/wp-call-for-testing/`](skills/wp-call-for-testing/) drafts, reviews, fact-checks and prepares a call for testing on a Make WordPress team blog. It was built from the [7.2 call to test on Make/Hosting](https://make.wordpress.org/hosting/2026/11/12/call-to-test-wordpress-7-2-secrets-api/). It follows the Hosting team handbook's [review and publication steps](https://make.wordpress.org/hosting/handbook/get-involved/): "Pending review", a review request in #hosting, and a Team Rep publishes. It fact-checks against sources the audit didn't write. It carries the rules the 7.2 post earned:

- RC1 is the string freeze, not the code freeze.
- `$_old_files` is updated at RC1, so leftover files during the betas are expected.
- A reviewer's words pasted into chat aren't the operator's approval.
- Every save re-reads the post's status, title and slug first.

`scripts/md_to_blocks.py` turns a Markdown draft into block markup.

### Changed — wordpress-audit-handoff: updating an existing brief (2026-11-10)

[`skills/wordpress-audit-handoff/SKILL.md`](skills/wordpress-audit-handoff/SKILL.md), from a retro on a Beta 5 update to a hosted SRE brief, where an audit found 5 wrong, 8 stale and 5 unsupported statements after the update:
- New section, "Updating a brief that already exists": the live copy is the record, replace superseded text instead of appending beside it, sweep the whole brief after every update, and run the confidentiality grep on the read-back.
- Mode B §3: cite the raw artifact for each axis value; a run log, recap or earlier brief isn't evidence. The brief had claimed PHP 7.4 to 8.4 for a ladder that ran on 7.4 only.
- Output rules: save each live re-check to the evidence folder, and fix a claim at once when a re-check contradicts it.
- Done when: a fresh read-only agent audits every added or touched claim before the brief is called done.

### Changed — WordPress 7.2 hosting guide updated for Beta 5 (2026-11-10)

[`fleet-operators/wordpress-7-2-hosting-tests.md`](fleet-operators/wordpress-7-2-hosting-tests.md):
- The Secrets API section is rewritten for changesets 65385, 65389 and 65390: no salt fallback, the Site Health key line, key rules, recovery of Beta 4 secrets, drop-in behavior and a leak test.
- WP-CLI upgrades delete `default-editor-styles.css`, so only Core-updater sites keep the editor styles.
- Beta 4 to Beta 5 upgrades leave 3 more files, and WP-CLI upgrades from 7.0.2 leave 21.
- New: `/random/` opt-out, load and purge timing; the post-upgrade cached-404 result; the Requests library update; and the PHP coverage of the upgrade ladder (7.4 only).

### Added — media and plugin/theme install suites (2026-11-10)

Three scripts, each with a positive and a negative control, run on 7.2-beta5 and on a 7.1.4 fixture:

- [`scripts/media-suite.sh`](scripts/media-suite.sh): one file per display path (five images with sub-sizes, HEIC, audio and video with and without a player, PDF, an upload-only document, and code types refused without `unfiltered_html`). Each one is embedded with 10 blocks, 5 shortcodes, oEmbed, site logo, site icon and the attachment page. It asserts server-side output and the front end over HTTP, plus the media library, REST `/wp/v2/media`, and crop, rotate, flip and restore through the admin save path. 74 PASS on single site, 47 on a subsite, identical on 7.1.4. Disabling sub-sizes in an mu-plugin turns 7 cells FAIL.
- [`scripts/extension-install-suite.sh`](scripts/extension-install-suite.sh): the upload screens over HTTP with each MIME type browsers send for a zip, the upgrader for six zip shapes through ZipArchive and PclZip, WordPress.org directory installs, URL installs on both HTTP transports, REST, WP-CLI, replace-by-upload, manual copy, mu-plugins and `Requires Plugins`. 44 PASS and 10 INFO on both builds. Forcing every install to fail turns 33 cells FAIL. On a non-Windows server, a PowerShell 5.1 `Compress-Archive` plugin installs as a file named `ms-ext\ms-ext.php`. The Plugins list then shows a path that doesn't exist, and `delete_plugins()` returns true but leaves the files. 7.1.4 does the same, so it isn't a 7.2 change.
- The install suite also reports libzip and runs a `header-mismatch` control. libzip older than 1.10.1 is what broke Finder zips in 6.4.3 (Trac #60398), so a host on newer libzip can't show that bug, and the suite says so. The control zip fails `ZipArchive::CHECKCONS` (error 21) on libzip 1.7.3 and 1.12.1 alike, so it drives the PclZip fallback from r57537 on any host. 7.2-beta5 installed every zip shape on PHP 8.2 with libzip 1.7.3 (Debian bookworm), and on PHP 7.4 with libcurl 7.64.0 (Debian buster) its outbound HTTP matched 7.1.4. libcurl 7.29 (CentOS 7) wasn't run: x86 emulation on an ARM Mac failed to install packages. `--keep-zips=<dir>` saves the archives so they can be replayed on another stack.
- [`scripts/media-type-sweep.sh`](scripts/media-type-sweep.sh): uploads every allowed extension (128 at 7.2) and compares the outcome, stored MIME type and sub-size count with a baseline run on the previous stable. Beta 5 shows 0 differences from 7.1.4. An altered baseline line produces 1 FAIL.

### Added — a 7.2 guide for hosting teams (2026-11-07)

[`fleet-operators/wordpress-7-2-hosting-tests.md`](fleet-operators/wordpress-7-2-hosting-tests.md) is for DevRel and SRE teams at hosts and agencies: how to run this method on 7.2, the 7.2 changes that behave differently on a hosting platform (the two upgrade paths, `/random/` per-site flushing, the Secrets API key source, client-side media's silent fallback and five smaller changes), edge and page-cache tests with one host's results, and what's still untested. It names no host and cites only public sources.

### Added — follow-up watch, twice daily (2026-11-07)

[`scripts/followup-watch.py`](scripts/followup-watch.py) and [its workflow](.github/workflows/followup-watch.yml) report new replies by anyone else on Core Trac tickets, GitHub issues and pull requests, Make posts and forum topics you took part in since the cycle start, plus Core Trac @mentions, as comments on one open issue at 13:00 and 20:00 UTC. Accounts and the cycle start come from repository variables. The digest names no commenter and renders titles inert. `--control` runs 14 canned cases; three deliberately broken filters (own-comment, time window, mention neutralizing) each failed a control before the script was accepted. Core Trac's per-ticket RSS answers 403 to scripts, so the script reads the timeline feed (`authors=` and `max=` work; `author=` is ignored and the default cap is 50 items). The first hosted runs reported GitHub "ok (0 items)" because the unset `WATCH_GITHUB_ORGS` variable reached the script as an empty string, which it read as "search no orgs"; an empty value now means the default, the status line names the orgs searched, and a control case covers it. An earlier fix that dropped the workflow token from search calls was based on an untested guess and didn't change the result; search still runs without the token.
### Changed — upgrade cells, request logs and edge responses, from the 7.2 Beta 4 follow-up (2026-11-07)

The sweep playbook adds three upgrade-cell rules: a third control after one wp-admin request (the `db_upgraded` flush), per-site state on multisite, and reading `db_version` after every step. Execution discipline gains items 8 (log request order) and 9 (save unexpected bodies; classify by content and origin headers; check the host's documented route). The tar-truncation trap records the 7.2 recurrence. `method/validation-and-proof.md` asks for a search of every code path before a "doesn't do X" claim, and no fix proposal before a control confirms the mechanism.

### Changed — wp-release-party skill, from the 7.2 Beta 3 and 4 retro (2026-11-03)

The skill now says to run `rc_build_identity.sh` itself at every start, lists the T1 cells `crud-suite.sh` observes but does not run, names the lane the ladder really runs (WP-CLI) and how to get the Core-updater lane, warns about stdin in chained scripts, says how to read Making WordPress Slack, and adds a second-drop procedure. Counts corrected to ~74 cells and 12 browser cells.

### Changed — the glossary is `GLOSSARY.md` now (2026-10-04)

`CONTEXT.md` moved to [`GLOSSARY.md`](GLOSSARY.md) with `git mv`, so its history follows it.
mattpocock/skills v1.3.0 renamed the domain-doc convention, and its skills (`domain-modeling`,
`tdd`, `diagnosing-bugs`, `codebase-design` and seven others) now look only for `GLOSSARY.md`.
README and CONTRIBUTING link to the new name. Earlier entries in this file still say
`CONTEXT.md`, because that was the file's name when they were written.

### Changed — the upstream watch's first cycle ends with the other two rows reviewed (2026-09-03)

`WPNEXT-TEST` moved from `ace214d8` to `1ae2026c`, one Dependabot bump of a Pantheon deploy
action in a workflow this repo never adapted. `PTR-RUNNER` moved from `64e9da98` to
`c02dd6bf`, a new `.github/SECURITY.md` plus its merge commit, routing runner vulnerabilities
to the official WordPress channels, the split [CONTRIBUTING](CONTRIBUTING.md#disclosure)
already draws. Both checked and cleared, receipts in
[`sources/upstream-techniques.md`](sources/upstream-techniques.md#review-log--wpnext-test-and-phpunit-test-runner-2026-09-03).

The runner facts the participation lane pins to `64e9da98` were re-read at the new HEAD rather
than inferred: `functions.php`, `LICENSE` and `composer.json` are byte-identical across the
range, and `get_env_details()` still sends no environment label. Three open runner PRs would
change that if merged, #333 (environment labels), #319 (database server version instead of the
client binary) and #339 (fail loudly on an unusable `junit.xml`); the review log names them so
the next drift on this row gets read in full.

### Added — the probe's HTTP half, a third control, and four upstream fixes (2026-09-01)

Worked from issue #8, the upstream watch's first real cycle. Seven CaptainCore commits since
the 2026-08-23 baseline, all on `update-core`.

- **HTTP decides now.** `core-preflight-probe.sh` writes a token-gated bootstrap into the
  fixture's web root, requests it through the real web stack, and checks body, status and the
  `X-Core-Preview-Version` header. **A CLI-only fatal downgrades to a NOTE** — the direct fix
  for the false-positive class that made `eps-301-redirects` look like a real 7.1 fatal.
- **A third control guards exactly that.** `fixtures/plugins/fx-filescope-global.php` is
  healthy over HTTP and fatal under WP-CLI. The probe must call it **clean with a note**. All
  three controls pass, each for the right reason: positive → `http_status=500` with a real
  fatal in the body; negative → 200 clean; third → 200 clean plus three `probe=NOTE` lines.
- **Two live bugs in our copy, found by reading Ginder's fixes.** `run_wp` merged stderr into
  every captured value, so a deprecation notice could land inside `$LIVE_VERSION` — his "false
  fails from WP-CLI noise." And our fatal pattern matched any page merely *mentioning*
  "Fatal error", so a post about debugging read as one. Both fixed, plus a broadened
  `wp-settings` require regex and memory-exhaustion treated as a harness fault.
- **A race of our own, found by a control failing.** The boot file is written from the host and
  read by the container; on a mounted volume that isn't instant, so an immediate request can
  404 on a file that exists. Control 3 passed once and failed once on an unchanged fixture. The
  probe now retries up to 12s and **exits 1 as an error** if the file is never served — the
  probe failing to run is not the target failing.

Baseline moved for `CC-REMOTE-SCRIPTS` only. `--update` moves every drifted row by default,
which would have recorded a review of `WPNEXT-TEST` and `PTR-RUNNER` that nobody did; those two
stay where they are and issue #8 stays open for them.

### Fixed — "activation is not a boot" shipped with a refuted receipt, and our own probe has the same defect (2026-08-24)

Adam Silverstein retracted the `eps-301-redirects` finding on
[PR #13198](https://github.com/WordPress/wordpress-develop/pull/13198). Installed by hand
through wp-admin the plugin is **healthy** — front page 200, `wp-login.php` 200, `/wp-admin/`
302, no `debug.log` at all. Only the WP-CLI boot failed.

**The mechanism is WP-CLI's, not WordPress's.** WP-CLI requires `wp-settings.php` from inside
`WP_CLI\Runner->load_wordpress()`, and PHP executes an included file in the *including* scope.
A plugin's file-scope `$Var = new Thing()` therefore becomes a local of that method rather
than a global, and code reading it back with `global $Var` on `init` gets null.
`eps-301-redirects` then calls a method on the null. It only fires when `permalink_structure`
is empty — which is exactly what a fresh `wp core install` leaves behind, so CI hits it and
real sites don't. **Verified here independently in plain PHP, no WordPress involved:** a file
included at global scope creates globals, the same file included inside a method does not.

- **The rule survives in corrected and sharper form.** Activation is still not a boot — but
  the boot must be an **HTTP request**, not `wp eval`. A CLI-only fatal is a *note*, not a
  failure, and the CLI boot runs last so its fatal can't also poison a `debug.log` assertion.
  Corrected in the learning loop's accepted controls, the ecosystem lane, both prompt fences,
  the plugin-author CI drop-in, and `fleet-operators` §4.
- **`scripts/core-preflight-probe.sh` has this exact false-positive class**, and it was merged
  to main earlier today. It boots the target through `wp eval` and has no HTTP check, so its
  `exit 3` means "fataled under WP-CLI" — a strictly larger set than "this release breaks this
  site." Documented in the script header and in its output; adding the HTTP half is now the
  priority on that page rather than a nicety. Its two controls still pass, but only because the
  fixture plugins happen not to use file-scope globals.
- **What the 200-plugin run actually demonstrated is smaller than reported.** Its one failure
  was this, and it wasn't real — so zero confirmed core-related plugin fatals out of 200, with
  the `instagram-feed` sighting the only remaining candidate and unverified here. A workflow
  that finds nothing is still worth having; one reported as finding something it didn't is
  worse than one reporting nothing, which is why this correction matters more than the original
  claim did.

Kept rather than deleted, per *refuted claims are assets*. The draft comment is revised again
and still unfiled.

### Changed — a documentation audit made the invisible lanes findable (2026-08-27)

A repository-wide documentation pass (88 pages inventoried, classified against the repo's
own type system, gap-checked per audience) found the structure sound and the navigation
lying by omission. Fixed in place, nothing moved or deleted:

- **Fleet operators, hosts, and SREs had no row in the README contents table** — the lane
  serving four of this repo's eight audiences was reachable only through a code-block
  directory tree. It has a row now, pointing at the lane, the participation check, the
  fill-in brief, and Mode B.
- **`CONTEXT.md` and `CHANGELOG.md` were orphans** — zero inbound links anywhere. The
  glossary that declares "these terms are used exactly, everywhere" was itself unfindable.
  Both are linked from the README reference row; CONTRIBUTING now points writers at the
  glossary before their first PR.
- The chains index named its four worked examples without linking them, and the chain-run
  report had no inbound link; `templates/` and the changelog were missing from the
  repository tree; the followup skill's "four jobs" line predated §0.
- Known gaps gained the participation lane's honest limits: package→revision target mapping
  is operator-supplied, per-tier attribution needs per-tier reporter accounts, and the
  collector's controls are fixture-exercised with one live read (2026-08-27).
- Claims spot-checked against reality: the CI drop-in install URLs serve the merged
  content (200, `DOTORG_SLUG` present), and every command quoted in the new lane docs was
  executed this session.

### Added — distributed hosting-test participation as fleet evidence (2026-08-27)

The public dashboard at make.wordpress.org/hosting/test-results/ — hosts running core's
PHPUnit suite on their own infrastructure and publishing per-revision results — entered
the method as a read-only evidence lane, with the classification honesty the rest of the
repo demands.

- **One collector, REST-only.** `scripts/hosting-test-participation.py` reads the core
  `wp/v2` surface the live deployment exposes (verified live 2026-08-27: result posts,
  revision containers `rNNNNN`, the `php-version`/`db-version`/`report-result`
  taxonomies, public user identities; the plugin's own namespace is POST-only and never
  touched). No HTML parsing, no credentials, evidence preserved with URL + sha256 +
  retrieval time + replay command. Fails closed on schema drift, exit 3.
- **Two operator positions, two ceilings.** A host employee brings the canonical
  fleet-variant inventory and gets a denominator (declared / exact-target / current-only /
  host-only / no-match / blocked-ambiguous). A customer or consultant auditing one hosted
  server gets conclusions scoped to their tier plus host-level evidence, stated as such.
- **The vocabulary refuses the classic lies.** Participation
  (`VERIFIED_TARGET_VARIANT`…`NOT_APPLICABLE`) is separate from outcome
  (`PASSED`…`INCONCLUSIVE`); a six-level evidence hierarchy is recorded per observation
  and never silently promoted. The load-bearing upstream fact: **public results carry no
  environment label** (optional in the reporter at `fa1fa7b0`, never sent by the stock
  runner at `64e9da98`, unexposed via REST) — so one account mapped to several variants
  caps at `VERIFIED_CURRENT_HOST_ONLY`, and per-variant reporter accounts are the ask.
  Freshness mirrors the dashboard's own 25-most-recent-revisions split. Unmapped targets
  read `INCONCLUSIVE(target-mapping)` — reporters test develop-SVN trunk revisions, which
  are adjacent to, not identical with, a release package.
- **Wired where decisions happen.** `wp-release-followup` gains §0 (host context:
  employee / hosted auditor / not hosted / unknown) and a §3 gate — the check runs before
  the fleet or ecosystem lane is called clean, imports as external evidence under the
  retest discipline, and never substitutes for the probe, ladder, compat sweep, browser
  checks, or monitoring. Mode B gains §4, a participation table with per-variant
  classifications; uncovered variants land in the variance matrix and (author's call,
  never automatic) the pre-GA gates. The fleet brief template gains §3. Twelve offline
  control scenarios run in `check-repo.py`; the live surface was exercised read-only
  (godaddybot at r63366: five PHP rows, all passed, honestly capped at host-only).
- **Outreach stays draft-never-submit.** `templates/participation-request-messages.md`:
  a host-participation request (with the per-product-account ask) and a
  plugin/theme "Tested up to" bump request for maintainers of code you tested but don't
  own — both sent by the operator, never by tooling.
- **Sources and licenses.** Both upstream repos entered `official-sources.md` and the
  upstream-watch register (reporter `fa1fa7b0`, **GPL-3.0 — one-way incompatible with
  this repo's GPL-2.0, so interoperability only, nothing adapted**; runner `64e9da98`,
  GPL-2.0-or-later). CONTEXT.md defines **fleet variant** and **participation status**.

### Changed — the "Tested up to" bump is now the deliverable, and it names every copy (2026-08-27)

The plugin-author guide treated the bump as a caution — nine boxes about when *not* to claim it —
and said nothing about where the claim lives. Both halves are now explicit.

- **The push.** Testing without bumping is named as the mirror failure of bumping without
  testing: every check in the guide produces one machine-read output, and if the field doesn't
  move, users still see "Untested with your version of WordPress" for work that was done. Act
  III, the "Why bother" section, and both release checklists now say the audit isn't finished
  until the field changes.
- **Every copy.** New section: the field lives in the Git repo's `readme.txt`, SVN
  `trunk/readme.txt`, SVN `tags/<stable>/readme.txt` (the only one the directory parses once a
  Stable Tag resolves — [per the handbook](https://developer.wordpress.org/plugins/wordpress-org/how-your-readme-txt-works/#how-the-readme-is-parsed),
  "nothing in trunk will be read any further"), `style.css` for themes, and any README badge.
  Bump mechanics per shipping route, including `10up/action-wordpress-plugin-asset-update` for
  readme-only bumps from GitHub.
- **CI catches the drift.** `plugin-check.yml` gains a step that compares the repo's
  `Tested up to` against what wordpress.org serves for your slug (set `DOTORG_SLUG`; empty
  skips). Warns, never fails — the usual cause is a hand bump in SVN never committed to Git,
  which the next deploy silently reverts on .org.

### Changed — the #65920 dependency gap closed, and our account of the skips was wrong (2026-08-24)

`67005f527b` on [PR #13198](https://github.com/WordPress/wordpress-develop/pull/13198) installs
and activates a plugin's `Requires Plugins` dependencies before activating the plugin itself.
Unmerged, so not yet true of core. Three consequences here.

- **We repeated a claim the source didn't support.** Every page here said the run's *13 skips
  were all WooCommerce add-ons with an unmet `Requires Plugins` header* — because the summary
  line said so. The fix names **four**: `woocommerce-payments`, `google-listings-and-ads`,
  `woocommerce-paypal-payments`, `woocommerce-gateway-stripe`. What the other nine were is
  stated nowhere. Corrected in seven files, and the conflict is preserved rather than resolved
  to a number.
- **The skips-beside-passes rule gained a sharper edge from its own failure.** The original
  reading was that "186 passed" hides 13 untested units. The second is that a **reason attached
  to a count rather than to each skip** is its own hiding place: one plausible cause was written
  beside thirteen units and fitted four. Both prompts now say attach the reason per unit; lie #3
  in the README says the same.
- **A misattribution guard worth stealing.** After the dependencies activate and *before* the
  subject does, the workflow requests the front page and login screen and clears `debug.log`.
  Broken there is the dependency's fault, so the subject is skipped *against the dependency*
  instead of failing for someone else's bug, and an "Also active" column makes the verdict
  auditable. That is the standing objection to every co-installed matrix — including our own
  cell block — and it now has an answer. Added to the ecosystem lane and to the plugin-author
  CI drop-in. Cost: the job timeout went 30 → 45 minutes.

Also recorded: **`instagram-feed` 6.12.0 fatals on `wp_loaded` against 7.1** on a fresh database
(`wp_get_image_editor( WP_Error )`), reached directly rather than through cron. Second real
plugin fatal that workflow has surfaced. External report; not reproduced here.

`drafts/trac-65920-comment.md` revised again — the paragraph arguing for the dependency
pre-install is gone, and its evidence ceiling now reflects that the probe half is exercised.
Still unfiled.

### Added — the preflight core probe is exercised, and it found a fixture-integrity bug (2026-08-24)

`scripts/core-preflight-probe.sh` is this repo's CLI-only adaptation of Ginder's `update-core`,
with no apply path by design. Run against a disposable DDEV fixture on 7.0.4, target 7.1, with
two new [fixture plugins](fixtures/plugins/) reconstructing the WP Rocket mechanism.

- **Both controls pass.** Positive (consumer + closure registrar) → `probe=FATAL`, `TypeError`
  at the `substr()` line. Negative (consumer only) → `booted=7.1`, 69,631 bytes rendered, no
  fatal. Non-destructive abort proven by checksum: exit 3, every file in `wp-admin` and
  `wp-includes` byte-identical before and after, `wp core verify-checksums` still passing.
- **It reproduced the pair/triple asymmetry** the ecosystem lane rests on, which this repo had
  only ever cited from external reports. Precisely: it reproduces the *mechanism* via a
  reconstruction of WP Rocket's code shape. WP Rocket is premium and was never installed.
- **Still unexercised, and now said so explicitly:** the HTTP half (this adaptation is WP-CLI
  only, so *two boots are two denominators* applies to its own evidence), the `db_version`
  mismatch branch (7.0.4 and 7.1 share `wp_db_version` 61833, so it never fired), and the
  apply/restore path.

### Fixed — the probe was sideloading a silently damaged core, and so is every fixture here (2026-08-24)

`wp core download` truncates long filenames on wp-cli 2.12 inside a ddev/colima container: 25
files under `wp-includes/php-ai-client/` lose their name mid-word and their `.php` extension,
so `wp core verify-checksums` fails on a *pristine* install. Ruled out, in order: the release
zip (full names, longest is 53 chars), the filesystem (`touch` succeeds), host path length
(reproduced at 173 chars and at `/tmp/pfx`), and the container mount (`unzip` inside the
container onto the same volume is correct). Only wp-cli's extractor does it.

This nearly shipped as a finding about WordPress packaging. It is written up in
[`drafts/open-issues.md`](drafts/open-issues.md) as a fixture-integrity failure mode instead,
unfiled, with the checks to run before routing it to wp-cli. The probe now fetches and
extracts the package itself and **requires the sideloaded tree to verify against the checksum
API before anything boots** — a damaged sideload is an error, never a probe verdict.

### Changed — Trac #65920's workflow has been run at full scale, and it moves two claims (2026-08-23)

Adam Silverstein posted results from a 200-plugin run of the proposed core plugin-compatibility
workflow on his own fork: **186 passed, 1 failed, 13 skipped**, 4m32s across 8 shards
([PR #13198](https://github.com/WordPress/wordpress-develop/pull/13198) review comments). Two
findings in that line are worth more than the headline, and both were folded into the docs and
the prompts. External report — not reproduced here, and the workflow is unmerged.

- **New rule: activation is not a boot.** The run's one real failure, `eps-301-redirects` 2.85,
  installs and activates cleanly and then fatals the moment WP-CLI loads WordPress with it
  active (`Call to a member function add_admin_message() on null`). An activation-only check
  passes it. Now an accepted control in the learning loop, a section in the ecosystem lane, a
  rule inside both prompts' fences, and a step in the plugin-author CI drop-in. Same family as
  the preflight probe's *two boots are two denominators*, reached from a different direction in
  the same week — which is the argument for writing it as a rule rather than a note.
- **New rule: report skips beside passes, never folded into them.** The run reported 13 skips
  with the reason given as add-ons with an unmet `Requires Plugins` header, and the workflow
  installed one plugin at a time. "186 passed" alone reads as a clean ecosystem when 6.5% was
  never booted. Added to lie #3 in the README, and to both prompts. **Superseded 2026-08-24**
  — see the entry at the top: that single reason turned out to fit four of the thirteen, which
  extended the rule rather than retiring it.
- **The #65920 blind spot is now two, not one.** Premium plugins (directory API can't see them)
  *and* dependency-gated plugins (one-at-a-time installation can't run them). Both are the same
  root cause — the workflow enumerates and a probe doesn't — so the division-of-labor table in
  the ecosystem lane gains a row, and `fleet-operators` §4 and the preflight page now say
  "enumeration blind spots" rather than "premium blind spot."
- **Tide is not the alternative.** Jeff Paul, who maintains it, says on the same thread that it
  has been "generally unsupported for years" and that PHP Compat Checker is about its only
  consumer. Recorded in the ecosystem lane so nobody proposes it as covered ground.

Corrected while in there: #13198 is no longer a draft PR, and the ecosystem lane said it was.

### Added — the preflight core probe, from CaptainCore (2026-08-23)

[`method/preflight-core-probe.md`](method/preflight-core-probe.md) documents the technique in
[Austin Ginder](https://anchor.host/)'s `update-core` remote script in
[CaptainCore](https://github.com/CaptainCore/captaincore/blob/master/lib/remote-scripts/update-core)
(MIT, © 2018–present Austin Ginder; first committed 2026-08-23). Ginder is the operator behind
the *332 sites / 124 fataled / 37%* figure this repo already cites for 7.1 day — this is the
tool he built four days after the outage, which is the reason it's worth reading closely.

- **It goes around the hole named in the fleet lane.** `fleet-operators/README.md` §8 says
  throwaway staging has no path back to live for database changes. The probe doesn't clone:
  it sideloads the new core to `$HOME/tmp`, writes a preview `wp-config.php` pointing at the
  **live** database and **live** `wp-content`, boots it, renders over both WP-CLI and real
  HTTP, and greps for fatals — then applies only after a clean probe. Nothing to promote
  backward, because the site under test is the site.
- **It would have caught the WP Rocket fatal on every affected site, pre-apply**, and it has
  none of the enumeration blind spots [Trac #65920](https://core.trac.wordpress.org/ticket/65920)'s
  proposed top-100 workflow has (see the entry above for both of them, with numbers). A probe
  never enumerates plugins; it boots whatever is installed. New
  [`fleet-operators/README.md` §4](fleet-operators/README.md#4-probe-before-you-apply) (§4–§7
  renumbered to §5–§8) and a third column in the ecosystem lane's division-of-labor table.
- **The fleet-scale move this repo did not have:** `--probe-only` across a fleet against an
  **RC** produces a real-world compatibility census over the population core-side testing
  can't reach — premium plugins, page builders, bespoke client code, in real co-installed
  combinations. Wired into `wp-release-followup` §3 as an evidence source, with the honest
  boundary stated: a probe is a **detector, not a diagnosis**. It says *this site fatals*, not
  which plugin did it.
- **`rollback.md` gains the move-aside-first restore ordering** — `mv` live aside, `cp` the
  backup in, `mv` back on failure. A restore that opens with `rm -rf` on live core has a
  window where a failed copy leaves the site with no core at all.
- **Shipped UNEXERCISED, with the controls that would change that spelled out** — and they
  were run on 2026-08-24, see the entry above. The page still names what it can't do:
  `db_version` unchanged proves core migration didn't run, *not* that plugins wrote nothing;
  front-end only; and the original puts a token-gated executable in the live web root that a
  `SIGKILL` would leave behind.

### Added — a standing watch on the projects this method borrows from (2026-08-23)

Borrowing once is a citation. Borrowing and never looking again is how an attribution goes
stale and a technique's honest limits shift under the write-up.

- **[`sources/upstream-watch.csv`](sources/upstream-watch.csv)** — one row per upstream path
  adapted from, carrying the licence *verified from its LICENSE file*, what here came from it,
  and the commit a human last reviewed. `baseline_sha` means **someone looked**, not someone
  integrated: a commit reviewed and judged irrelevant still moves it, which is what separates
  *checked and cleared* from *never opened*.
- **`scripts/upstream-watch.py`** — reports drift (exit `3`), `--update` moves baselines after
  review, `--control` self-tests offline. Three controls, wired into `check-repo.py`: a stale
  baseline must report the exact drift, a current one must report none, and a baseline absent
  from fetched history must be flagged **truncated** rather than reported as full drift — an
  unfindable baseline can mean a force-push, and "100 new commits" for a rebase is a lie the
  register would then carry forward.
- **[`.github/workflows/upstream-watch.yml`](.github/workflows/upstream-watch.yml)** — weekly,
  keeping **one** open issue and rewriting its body. A fresh issue every Monday trains everyone
  to close it unread. Controls run before the live check, because a watcher whose controls need
  the network becomes a rubber stamp the first flaky week.
- **[`sources/upstream-techniques.md`](sources/upstream-techniques.md)** — the licence rules
  (GPL-2.0 here, so GPL-3.0-only is out and "it's on GitHub" is not a licence), and the standing
  preference for documenting a technique over vendoring the code.

### Fixed — this repo credited an upstream under the wrong licence for twelve days (2026-08-23)

Found by building the register above, on its first run, which is the argument for the register.
Since 2026-08-11 `scripts/check-latest-release.sh` credited
[jazzsequence/wpnext-test](https://github.com/jazzsequence/wpnext-test) as **MIT**. It isn't —
its `license.txt` is WordPress core's **GPL-2.0-or-later** text, because the repo is a Pantheon
WordPress upstream, and no MIT declaration exists anywhere in it. GitHub's licence API returns
`NOASSERTION`, which is not a licence but a prompt to open the file.

No compliance consequence (GPL into GPL, and what was adapted was a technique rather than a
copy). But a stated fact was wrong in a repo whose whole argument is that stated facts need
receipts, and it was wrong in a **header comment** — the least-read, longest-lived place a claim
can hide. Corrected, and kept in the register's `notes` rather than quietly deleted, because a
refuted claim is an asset and removing it would remove the reason the check exists.

### Fixed — the detector could not see a build that shipped before its announcement (2026-08-13)
- **`check-latest-release.sh` now walks the package lane forward past the feeds.** Found by using
  it: on 2026-08-13 it reported 7.1-RC2 as newest while 7.1-RC3 had been packaged and downloadable
  since 2026-08-12 — and *neither* feed contained the string "RC3" anywhere, so this was never a
  parsing bug but a structural one. A feed-only detector is blind to any build that ships before it
  is announced, which is how an automated sweep runs a whole release day against the wrong build.
  The feeds still establish the series and that a cycle is live; the package lane is now the
  authority on which build within it is newest. Betas are also probed for an unannounced RC1.
- **Three more calibration cells (six total).** The walk is the half that cannot be exercised
  against the network in CI, so `WP_AUDIT_PROBE_LIST` names which builds "exist": the walk finds an
  unannounced build, stops when nothing newer exists (negative control), and does not jump a gap.

### Fixed — the chain prompt's adjudication rule was unreachable (2026-08-13)
- **`ADJUDICATE BEFORE YOU BUILD` now lives inside the pasted block.** The rule "none may become a
  test before source adjudication" existed only in the lens sections *below* the fenced prompt, so
  an agent handed the block to run never saw it — the fenced artifact contained no mention of
  adjudication at all. It is now a `<method_rules>` entry carrying its own evidence (of the first
  36 lens-generated proposals, zero survived adjudication unchanged: 16 refuted on verified-false
  premises, 20 corrected), and the completeness contract now requires every built chain to trace to
  a REVISE-status register row with the adjudicating source cited. A suite built from unadjudicated
  proposals tests things that cannot happen and reports the resulting silence as evidence.
  The amendment is flagged in the prompt header, since audit records cite this prompt as run.
  Checked the release-audit prompt for the same defect: its safety rules were already inside its
  fence, and its out-of-fence section is a pure rule-provenance table.

### Changed — interface and vocabulary pass (2026-08-13)
- **One target idiom across all seven upgrade suites.** `verify.sh`, `users-pages-install.sh`,
  `multisite-suite.sh`, `stepped-chain.sh`, `direct-jump-matrix.sh` and `multisite-11.sh` now take
  `--target=<zip-url>`, falling back to `WP_AUDIT_TARGET`, then to each script's existing default —
  so every prior invocation behaves identically. Four of them previously required editing the
  source to point at a new build, which made the file's insides part of its interface; the README
  section teaching that `sed` is gone. Legacy forms (`direct-jump-matrix.sh`'s third positional,
  `multisite-11.sh`'s `TARGET_ZIP=`) still work. Suites still never auto-detect: the caller passes
  a target it can name in a report.
- **The detector has controls.** `check-latest-release.sh` gained three test seams
  (`WP_AUDIT_FEED_FILE`, `WP_AUDIT_STABLE`, `WP_AUDIT_SKIP_PACKAGE_CHECK`) and `check-repo.py`
  gained three calibration cells against a captured feed snapshot in `fixtures/feeds/`: the known
  answer, the no-cycle negative control (same feed, stable pinned past the prerelease), and garbage
  in / no version out. Its only prior test was one live run, which is the confident shrug this repo
  argues against.
- **`CONTEXT.md`** — the glossary for language the repo already spoke but defined in thirty places:
  cell, lane, chain, act, driver, capability, gate, control, fixture, standing environment, target,
  corpus, ledger, BLOCKED, INVALID, harness fault, evidence ceiling, finding. One conflict resolved:
  "standing" now means the never-rebuilt environment and never a lane that runs every cycle (that is
  a *recurring* lane).
- **Skill descriptions pruned** — the five shipped skills' frontmatter descriptions are always-loaded
  context, and carried feature enumeration the bodies already document. Cut 33% (2302 → 1544
  characters) with every trigger phrase preserved verbatim.

### Added — adopted from jazzsequence/wpnext-test (2026-08-11)

Chris Reynolds's [wpnext-test](https://github.com/jazzsequence/wpnext-test) is a standing
Pantheon site that detects new Betas/RCs and upgrades itself unattended. Four of its
capabilities translate to this repo; the standing-site pattern itself becomes a method document.

- **`scripts/check-latest-release.sh`** — Beta/RC detector. Merges the News and Make/Core
  release feeds (the API's version-check never surfaces prereleases), version-sorts the
  mentions, then gates on api.wordpress.org's current stable so a remembered *last* cycle is
  never reported as an active one — the check wpnext-test does by comparing against its live
  site, done here without a site. Verifies the package is actually live (exit 3 = announced
  but not built, mirroring `rc_build_identity.sh`). Calibrated live on 7.1-RC2.
- **`.github/workflows/release-watch.yml`** — daily cron on the detector. On a newly packaged
  build it opens one tracking issue (the issue is the dedup record and the human checklist:
  sweep, build identity, security-backport gate, Slack post) and dispatches the prerelease
  suite, so first results exist before anyone sits down.
- **`.github/workflows/prerelease-suite.yml`** — weekly plus dispatch-on-drop. `self-test.yml`
  proves the tooling against pinned versions; this proves the release: current stable
  installed, upgraded in place to the newest Beta/RC, CRUD suite against the result, output
  kept as an artifact. Green-but-idle outside a cycle, and says so.
- **`scripts/seed-test-content.sh`** — parity between scripted environments and the beta-rc
  Playground blueprint: installs the six-plugin debugging toolkit (including Test Reports)
  and imports both content corpora — theme-test-data (the corpus wpnext-test ships in its
  rig) and a11y-theme-unit-test. Import success is judged by post count, not exit code, and
  a driver without `hostfs` reports BLOCKED for the content half rather than passing vacuously.
- **`method/standing-environment.md`** — the pattern that would not port as code: one site you
  never rebuild, upgraded in place every Beta/RC, state deliberately accumulating. Names the
  bug class fresh fixtures structurally cannot catch (dirty-state upgrades), the rules
  (snapshot before every jump, keep a ledger, never spring-clean), and the reporting loop —
  a failure there is a lead to reduce onto a fresh fixture, not a filing.

### Added — from the 7.1-RC1 release-day run (2026-08-05)
- **`scripts/security_fix_presence.sh` — the security-backport gate.** Diffs a stable security
  release against its predecessor to derive the fix set from source (no hand-maintained CVE
  signatures), then classifies a target build PATCHED / VULNERABLE / DIVERGED per fix. Answers the
  question nothing else in the sweep asks: does this RC contain the fixes from a stable security
  release that shipped after it was cut? Controls calibrate exactly — run against the patched
  release → all PATCHED / exit 0, against the predecessor → all VULNERABLE / exit 4. Playbook gains
  a section on the gate, its two honest limits (line-level not semantic; strong signal not proof —
  confirm high-severity fixes behaviorally), and where it runs (right after build identity).
- **The fast block, and checklist-first ordering** — the report template now opens with the
  short per-check block the community actually reads, and the playbook gains a measured
  fast path (~30 minutes on prebuilt fixtures) that runs exactly the cells proving those
  lines, posts, and lets the ladder, matrix, and browser cells land in the thread. Two
  rules ride along: every posted line traces to a cell that individually executed it (no
  marking by association — the renderer bug that motivated this), and controls still run
  before cells.
- **`scripts/rc_build_identity.sh`** — the build-identity gate the playbook already required but the
  repo never shipped. Checks both package lanes (stable at `downloads.wordpress.org/release/`,
  betas/RCs at the `wordpress.org` root — checking only one lane reports WAITING while the build is
  live), pins sha256 plus `$wp_version`/`$wp_db_version`, and exits 0/3/2 for RELEASED/WAITING/error.
  Calibrated both directions against 7.1-RC1.
- **Direct-jump matrix as a standing lane** — `scripts/direct-jump-matrix.sh` now derives the
  expected post-upgrade version from the target zip name (previously hard-coded, which silently
  failed every rung on a new target) and defaults to the latest patch of **every** release series
  (from `api.wordpress.org/core/stable-check`), overridable via `VERSIONS`. All 21 branches
  4.9 → 7.0.2 proved one-hop clean to 7.1-RC1 in under an hour.
- **Playbook: fixture traps proven on RC1 day** — parked old-version fixtures self-upgrade
  (`auto_update_core_major` defaults on since 5.6; pin `WP_AUTO_UPDATE_CORE=false` and re-assert
  before-state at run start), and container tar truncates >100-char paths (TT2 1.x pattern
  filenames fatal the 5.9/6.0 installs before any upgrade runs; host-extract the zip instead).
- **Playbook: the no-schema-change release** — when the target ships `$wp_db_version` equal to
  current stable, "db advanced" assertions flip to "unchanged, as shipped", and the multisite
  check becomes "processed exactly the eligible count, flags unmoved" — the case where the
  updater's "upgraded on 2/2 sites" line misleads hardest.

### Added
- **Self-test** — `scripts/check-repo.py` and a CI workflow running nine checks, plus an external
  link sweep and a smoke test that proves the inventory tool produces the sections it documents.
- **Issue and PR templates** that require build identity, upgrade lane, environment, controls, and an
  evidence ceiling.
- **[i18n and RTL](i18n/)** — translation loading, the WordPress 6.7 just-in-time change, RTL layout,
  and locale edge cases.
- **[Accessibility](accessibility/)** — the layered method sourced from the WordPress Accessibility
  knowledge base, the accessibility-ready theme guidelines, and the native-control calibration rule.
- **[Blueprint repros](playbooks/blueprint-repros.md)** — Playground blueprints as one-click
  reproductions for bug reports.
- **[Plugin and theme authors](plugin-theme-authors/)** — the release-diff method, adoption of new
  APIs, block testing, co-installed plugins, the extender digest, drop-in CI, and starter tests.
- **`scripts/wp-surface-inventory.sh`** — derives which core surfaces a codebase touches, with
  `--csv` and `--baseline` diff modes.
- **`data/deprecations.csv`** — community-maintainable, with version and replacement per symbol.
- **Classic and block coverage** as four deployments: {block, classic} editor × {block, classic}
  theme.

### Changed
- Performance playbook now carries a concrete path from UNEXERCISED to validated, including the
  negative control that makes a benchmark credible.
- Developer Resources section simplified from a wall of post-type slugs to a handbook table.
- `plugin-authors/` renamed to `plugin-theme-authors/` — it covers themes equally.

### Fixed
- Beta Tester plugin maintainer list, via [#1](https://github.com/courtneyr-dev/wp-release-audit-method/pull/1)
  from @afragen.
- `--baseline` count comparison used `join -t,` which split on the comma inside the composite key.
