#!/usr/bin/env bash
# Upgrade a site running your plugin to a Beta or RC, and report only what got worse.
#
#   bash scripts/plugin-beta-site.sh --from=7.2 --to=7.3-beta1 --focus=focus.json --out=out ./my-plugin
#
# 1. Install current stable with the plugin (and anything its header requires) active.
# 2. In the block editor, save a post holding every changed core block the plugin uses, plus the
#    plugin's own blocks. Load the front end and each of the plugin's admin screens.
# 3. Upgrade that same site in place. Load everything again, and reopen the saved post.
# 4. Compare. An error that was there before the upgrade is not this release's news.
#
# Needs php, wp (WP-CLI), node and Playwright. Uses SQLite unless WP_AUDIT_DB_HOST is set, with
# WP_AUDIT_DB_NAME, WP_AUDIT_DB_USER and WP_AUDIT_DB_PASS. MySQL is closer to a real host.
#
# Exit: 0 nothing got worse · 4 something did · 1 the test itself could not run
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FROM=""; TO=""; FOCUS=""; OUT="beta-out"; SRC=""; SLUG=""
for a in "$@"; do
  case "$a" in
    --from=*) FROM="${a#*=}" ;; --to=*) TO="${a#*=}" ;; --focus=*) FOCUS="${a#*=}" ;;
    --out=*) OUT="${a#*=}" ;; --slug=*) SLUG="${a#*=}" ;; --*) echo "unknown option $a" >&2; exit 1 ;;
    *) SRC="$a" ;;
  esac
done
die() { echo "plugin-beta-site: $*" >&2; exit 1; }
[ -d "$SRC" ] && [ -n "$FROM" ] && [ -n "$TO" ] && [ -f "$FOCUS" ] || die "need --from, --to, --focus and a plugin directory"
SRC="$(cd "$SRC" && pwd)"; SLUG="${SLUG:-$(basename "$SRC")}"
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"; FOCUS="$(cd "$(dirname "$FOCUS")" && pwd)/$(basename "$FOCUS")"
CACHE="${WP_AUDIT_CORE_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/wp-audit-core}"
[ -O "$CACHE" ] && [ ! -L "$CACHE" ] || die "$CACHE is missing, belongs to someone else or is a link; run release-focus.sh first"
for v in "$FROM" "$TO"; do
  [ -d "$CACHE/$v/wordpress" ] || die "WordPress $v is not in $CACHE; run release-focus.sh first"
done

SITE="$(mktemp -d "${TMPDIR:-/tmp}/wp-beta-site.XXXXXX")"; SITE="$(cd "$SITE" && pwd -P)"
PORT="${WP_AUDIT_PORT:-8899}"; URL="http://127.0.0.1:$PORT"; SERVER=""
stop() { [ -z "$SERVER" ] || { pkill -P "$SERVER"; kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; } || true; SERVER=""; }
# 4 means "something got worse" and nothing else may use it. Any other failure is 1.
trap 'rc=$?; stop; case $rc in 0|4) exit $rc ;; *) echo "plugin-beta-site: could not finish (site kept at $SITE)" >&2; exit 1 ;; esac' EXIT
# WP-CLI can lag behind PHP and print notices about itself. Keep its output unless a command fails.
w() { wp --path="$SITE" --quiet "$@" > "$OUT/wp-cli.log" 2>&1 || { tail -5 "$OUT/wp-cli.log" >&2; return 1; }; }
cp -R "$CACHE/$FROM/wordpress/." "$SITE/"

if [ -n "${WP_AUDIT_DB_HOST:-}" ]; then
  w config create --dbname="$WP_AUDIT_DB_NAME" --dbuser="$WP_AUDIT_DB_USER" --dbpass="$WP_AUDIT_DB_PASS" --dbhost="$WP_AUDIT_DB_HOST"
else
  curl -sSfL --max-time 60 -o "$SITE/sqlite.zip" https://downloads.wordpress.org/plugin/sqlite-database-integration.zip
  unzip -q "$SITE/sqlite.zip" -d "$SITE/wp-content/mu-plugins-src"
  sed -e "s#{SQLITE_IMPLEMENTATION_FOLDER_PATH}#$SITE/wp-content/mu-plugins-src/sqlite-database-integration#" \
      -e "s#{SQLITE_PLUGIN}#sqlite-database-integration/load.php#" \
      "$SITE/wp-content/mu-plugins-src/sqlite-database-integration/db.copy" > "$SITE/wp-content/db.php"
  w config create --dbname=wp --dbuser=wp --dbpass=wp --skip-check
fi
w config set WP_DEBUG true --raw; w config set WP_DEBUG_LOG "$SITE/debug.log"; w config set WP_DEBUG_DISPLAY false --raw
w config set DISABLE_WP_CRON true --raw; w config set AUTOMATIC_UPDATER_DISABLED true --raw
WP_AUDIT_PASS="$(php -r 'echo bin2hex( random_bytes( 16 ) );')"; export WP_AUDIT_PASS
w core install --url="$URL" --title="Beta check" --admin_user=admin --admin_password="$WP_AUDIT_PASS" --admin_email=admin@example.org --skip-email
w rewrite structure '/%postname%/'

if [ -f "$SRC/style.css" ] && grep -q '^[ *]*Theme Name:' "$SRC/style.css"; then
  parent="$(sed -n 's/^[ *]*Template:[[:space:]]*//p' "$SRC/style.css" | tr -d '\r' | head -1)"
  [ -z "$parent" ] || w theme install "$parent"
  cp -R "$SRC" "$SITE/wp-content/themes/$SLUG"; w theme activate "$SLUG"
else
  requires="$(grep -rhm1 --include='*.php' --max-count=1 '^[ *]*Requires Plugins:' "$SRC"/*.php 2>/dev/null | head -1 | sed 's/.*Requires Plugins:[[:space:]]*//' | tr -d '\r ' || true)"
  for p in ${requires//,/ }; do w plugin install "$p" --activate; done
  cp -R "$SRC" "$SITE/wp-content/plugins/$SLUG"
  rm -rf "$SITE/wp-content/plugins/$SLUG/node_modules" "$SITE/wp-content/plugins/$SLUG/.git"
  w plugin activate "$SLUG"
fi

serve() {
  # PHP's own server, not "wp server": an old WP-CLI on a new PHP prints notices into every file it
  # serves. PHP_CLI_SERVER_WORKERS lets a page call its own REST API.
  curl -s -o /dev/null --max-time 2 "$URL/" && die "something is already using port $PORT; set WP_AUDIT_PORT"
  PHP_CLI_SERVER_WORKERS=4 php -d display_errors=0 -S "127.0.0.1:$PORT" -t "$SITE" "$here/plugin-beta-router.php" > "$OUT/server-$1.log" 2>&1 &
  SERVER=$!
  for _ in $(seq 1 30); do curl -sf -o /dev/null "$URL/wp-login.php" && return 0; sleep 1; done
  die "the test site did not start; see $OUT/server-$1.log"
}
phase() {
  : > "$SITE/debug.log"
  serve "$1"
  node "$here/plugin-beta-browser.mjs" visit "$URL" "$FOCUS" "$OUT/$1.json" "$OUT/seed.json"
  stop
  # Dates and the site's own path differ between runs. The message is what gets compared.
  sed -E "s/^\[[^]]*\] //; s#$SITE/##g" "$SITE/debug.log" | grep -E '^PHP ' | sort -u > "$OUT/$1.log" || true
}
phase before
cp -R "$CACHE/$TO/wordpress/wp-admin" "$CACHE/$TO/wordpress/wp-includes" "$SITE/"
cp "$CACHE/$TO"/wordpress/*.php "$SITE/"
w core update-db
got="$(sed -n "s/^\$wp_version = '\(.*\)';/\1/p" "$SITE/wp-includes/version.php")"
[ "$got" = "$TO" ] || die "asked for $TO but the site reports $got"
phase after
rc=0
node "$here/plugin-beta-browser.mjs" compare "$OUT" "$SLUG" || rc=$?
stop
case "$SITE" in */wp-beta-site.*) rm -rf "$SITE" ;; esac
exit "$rc"
