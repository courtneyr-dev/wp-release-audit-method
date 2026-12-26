#!/usr/bin/env bash
# Run a plugin's own PHPUnit tests against a Beta or RC that release-focus.sh has downloaded.
#
#   WP_AUDIT_DB_HOST=127.0.0.1 WP_AUDIT_DB_NAME=wordpress_test WP_AUDIT_DB_USER=root WP_AUDIT_DB_PASS=root \
#     bash scripts/plugin-beta-tests.sh 7.3-beta1 ./my-plugin composer test
#
# The usual bin/install-wp-tests.sh asks for a tag named after the version, and betas have none in
# wordpress-develop. This takes the release branch's test library, or trunk's while that branch
# doesn't exist yet, which is where an early beta is cut from.
#
# The database is emptied by the test suite. Exit: the test command's own, or 1 if setup failed.
set -euo pipefail
die() { echo "plugin-beta-tests: $*" >&2; exit 1; }
[ $# -ge 3 ] || die "need a version, a plugin directory and a command"
TO="$1"; SRC="$2"; shift 2
[[ "$TO" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?(-(beta|RC)[0-9]+)?$ ]] || die "'$TO' is not a WordPress version"
CORE="${WP_AUDIT_CORE_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/wp-audit-core}/$TO/wordpress"
[ -f "$CORE/wp-settings.php" ] || die "WordPress $TO is not in $CORE; run release-focus.sh first"
: "${WP_AUDIT_DB_HOST:?}" "${WP_AUDIT_DB_NAME:?}" "${WP_AUDIT_DB_USER:?}"
work="$(mktemp -d)"
branch="$(grep -oE '^[0-9]+\.[0-9]+' <<<"$TO")"
get() { curl -sSfL --max-time 120 -o "$work/develop.tar.gz" "https://codeload.github.com/WordPress/wordpress-develop/tar.gz/refs/heads/$1" 2>/dev/null; }
lib="$branch"; get "$lib" || { lib=trunk; get "$lib"; } || die "could not download the WordPress test library"
echo "plugin-beta-tests: WordPress $TO with the test library from $lib"
mkdir "$work/develop" "$work/wordpress"
tar -xzf "$work/develop.tar.gz" -C "$work/develop" --strip-components=1
cp -R "$CORE/." "$work/wordpress/"
export WP_TESTS_DIR="$work/develop/tests/phpunit" WP_CORE_DIR="$work/wordpress"
WP_CORE="$work/wordpress/" php -r '
	$c = file_get_contents( $argv[1] );
	$set = array( "DB_NAME" => "WP_AUDIT_DB_NAME", "DB_USER" => "WP_AUDIT_DB_USER", "DB_PASSWORD" => "WP_AUDIT_DB_PASS", "DB_HOST" => "WP_AUDIT_DB_HOST", "ABSPATH" => "WP_CORE" );
	foreach ( $set as $name => $env ) {
		$line = "define( " . var_export( $name, true ) . ", " . var_export( (string) getenv( $env ), true ) . " );";
		$c = preg_replace_callback( "/^define\( \x27$name\x27,.*\);/m", fn() => $line, $c, 1, $n );
		$n || exit( 1 );
	}
	file_put_contents( $argv[2], $c );
' "$work/develop/wp-tests-config-sample.php" "$WP_TESTS_DIR/wp-tests-config.php" || die "could not write wp-tests-config.php"
rc=0; (cd "$SRC" && "$@") || rc=$?
rm -rf "$work"
exit "$rc"
