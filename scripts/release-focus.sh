#!/usr/bin/env bash
# What did this WordPress build change, and which of it does my plugin or theme touch?
#
#   bash scripts/release-focus.sh ~/code/my-plugin              # current stable → newest Beta/RC
#   bash scripts/release-focus.sh --from=7.1.5 --to=7.2-beta1 ~/code/my-plugin
#   bash scripts/release-focus.sh --format=json ~/code/my-plugin
#
# With no --from, "from" is whatever WordPress.org serves as current today. With no --to, "to" is
# the newest packaged Beta or RC. No version is written down here.
#
# Exit codes:
#   0  nothing you use changed          4  there are changed things to test
#   2  no Beta or RC is out             3  one is announced but not packaged yet
#   1  error
set -uo pipefail
cd_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FROM=""; TO=""; ARGS=()
for a in "$@"; do
  case "$a" in
    --from=*) FROM="${a#*=}" ;;
    --to=*)   TO="${a#*=}" ;;
    *)        ARGS+=("$a") ;;
  esac
done
die() { echo "release-focus: $*" >&2; exit 1; }

if [ -z "$TO" ]; then
  TO="$(bash "$cd_dir/check-latest-release.sh")" || exit $?
fi
if [ -z "$FROM" ]; then
  FROM="$(curl -sSfL --max-time 30 https://api.wordpress.org/core/version-check/1.7/ \
    | grep -oE '"current":"[0-9][^"]*"' | head -1 | cut -d'"' -f4)"
  [ -n "$FROM" ] || die "could not read the current release from api.wordpress.org"
fi

# The upgrade test runs PHP from here, so it must be a folder only you can write to. Not /tmp.
CACHE="${WP_AUDIT_CORE_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/wp-audit-core}"
mkdir -p "$CACHE" || die "cannot create $CACHE"
[ -O "$CACHE" ] && [ ! -L "$CACHE" ] && chmod go-w "$CACHE" || die "$CACHE belongs to someone else or is a link"
fetch() {
  local v="$1" url tmp
  case "$v" in
    *-beta*|*-RC*) url="https://wordpress.org/wordpress-$v.zip" ;;
    *)             url="https://downloads.wordpress.org/release/wordpress-$v.zip" ;;
  esac
  [[ "$v" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?(-(beta|RC)[0-9]+)?$ ]] || die "'$v' is not a WordPress version"
  [ -f "$CACHE/$v/wordpress/wp-includes/version.php" ] && return 0
  tmp="$(mktemp -d "$CACHE/.get.XXXXXX")" || die "cannot write to $CACHE"
  curl -sSfL --max-time 120 -o "$tmp/wp.zip" "$url" || { rm -rf "$tmp"; die "could not download $url"; }
  unzip -q "$tmp/wp.zip" -d "$tmp/$v" || { rm -rf "$tmp"; die "could not unpack $url"; }
  # A parallel run may have finished first. Its copy is the same build.
  mv "$tmp/$v" "$CACHE/$v" 2>/dev/null || true
  rm -rf "$tmp"
}
fetch "$FROM"; fetch "$TO"
exec php "$cd_dir/release-focus.php" "$CACHE/$FROM" "$CACHE/$TO" ${ARGS[@]+"${ARGS[@]}"}
