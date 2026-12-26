#!/bin/bash
# List what a WordPress site stores, so two lists show what a plugin or an upgrade left behind.
#
#   bash scripts/state-snapshot.sh --env=ddev ~/wp-test > before.txt
#   # activate, use, deactivate and uninstall the plugin, or upgrade core
#   bash scripts/state-snapshot.sh --env=ddev ~/wp-test --since=before.txt
#
# With --since, + is new and - is gone. Each line is one name: an option, a cron event, a rewrite
# rule, a table, a role's capability, a meta key, a taxonomy or a post type.
#
# Limits: names only, so a changed value doesn't show. Transients are left out because core makes
# and drops them all the time. On multisite it reads the main site only. A new, empty site hides
# leftovers that need real content, so add some first (scripts/seed-test-content.sh).
#
# Exit codes: 0 a complete list, or no difference; 3 differences found; 1 an error. An incomplete
# list is never printed or compared, because it would look like a clean result.

set -uo pipefail

DRIVER="${WP_AUDIT_ENV:-}"
PROJ="."
SINCE=""
for a in "$@"; do
  case "$a" in
    --env=*)   DRIVER="${a#--env=}" ;;
    --since=*) SINCE="${a#--since=}" ;;
    -*)        echo "state-snapshot: unknown option $a" >&2; exit 1 ;;
    *)         PROJ="$a" ;;
  esac
done

# Every site has options, and the list is sorted, so a file without siteurl isn't a whole one.
if [ -n "$SINCE" ] && ! grep -q '^option siteurl$' "$SINCE" 2>/dev/null; then
  echo "state-snapshot: $SINCE isn't a complete snapshot" >&2
  exit 1
fi

# shellcheck source=/dev/null
. "$(cd "$(dirname "$0")" && pwd)/lib-env.sh" || exit 1
env_init "${DRIVER:-wp-env}" "$PROJ" >&2 || exit 1

# One PHP call, so the list is from one moment. The last line says that it got to the end.
# shellcheck disable=SC2016
CODE='
global $wpdb;
$out  = array();
$col  = function ( $sql ) use ( $wpdb ) {
	$rows = $wpdb->get_col( $sql );
	if ( $wpdb->last_error ) { fwrite( STDERR, $wpdb->last_error . "\n" ); exit( 1 ); }
	return $rows;
};
foreach ( $col( "SELECT option_name FROM {$wpdb->options}" ) as $n ) {
	if ( ! preg_match( "/^_(site_)?transient_/", $n ) ) { $out[] = "option $n"; }
}
foreach ( (array) get_option( "cron" ) as $hooks ) {
	foreach ( is_array( $hooks ) ? $hooks : array() as $hook => $events ) {
		foreach ( $events as $e ) { $out[] = "cron $hook " . ( $e["schedule"] ? $e["schedule"] : "once" ); }
	}
}
foreach ( array_filter( (array) get_option( "rewrite_rules" ) ) as $match => $query ) { $out[] = "rewrite $match $query"; }
foreach ( $col( "SHOW TABLES" ) as $n ) { $out[] = "table $n"; }
foreach ( wp_roles()->roles as $role => $data ) {
	foreach ( $data["capabilities"] as $cap => $on ) { $out[] = "capability $role $cap"; }
}
foreach ( array( "post", "user", "term", "comment" ) as $type ) {
	foreach ( $col( "SELECT DISTINCT meta_key FROM " . $wpdb->{$type . "meta"} ) as $n ) { $out[] = "{$type}meta $n"; }
}
foreach ( $col( "SELECT DISTINCT taxonomy FROM {$wpdb->term_taxonomy}" ) as $n ) { $out[] = "taxonomy $n"; }
foreach ( $col( "SELECT DISTINCT post_type FROM {$wpdb->posts}" ) as $n ) { $out[] = "posttype $n"; }
// Core adds these two itself, the first time any plugin is deactivated or updated.
$out = array_diff( $out, array( "option recently_activated", "cron wp_delete_temp_updater_backups weekly" ) );
foreach ( $out as $line ) { echo "state " . str_replace( array( "\r", "\n" ), " ", $line ) . "\n"; }
echo "state-end " . count( $out ) . "\n";
'

RAW="$(env_wp eval "$CODE" | tr -d '\r')" || { echo "state-snapshot: WP-CLI failed, so there is no list" >&2; exit 1; }

# WP-CLI can print PHP notices to stdout, so keep only our own lines, and count them.
LIST="$(printf '%s\n' "$RAW" | sed -n 's/^state //p')"
WANT="$(printf '%s\n' "$RAW" | sed -n 's/^state-end //p')"
GOT="$(printf '%s\n' "$LIST" | grep -c .)"
if [ -z "$WANT" ] || [ "$GOT" != "$WANT" ]; then
  echo "state-snapshot: got $GOT of ${WANT:-an unknown number of} lines, so the list is incomplete" >&2
  exit 1
fi
LIST="$(printf '%s\n' "$LIST" | LC_ALL=C sort -u)"

if [ -z "$SINCE" ]; then
  printf '%s\n' "$LIST"
  exit 0
fi
NEW="$(LC_ALL=C comm -13 "$SINCE" <(printf '%s\n' "$LIST") | sed 's/^/+ /')"
GONE="$(LC_ALL=C comm -23 "$SINCE" <(printf '%s\n' "$LIST") | sed 's/^/- /')"
if [ -z "$NEW$GONE" ]; then
  echo "no difference ($(printf '%s\n' "$LIST" | grep -c .) names)"
  exit 0
fi
printf '%s\n%s\n' "$NEW" "$GONE" | grep .
exit 3
