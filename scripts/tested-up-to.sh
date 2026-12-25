#!/bin/bash
# Compare each plugin's "Tested up to" against the CURRENT stable WordPress release.
#
# The current release is looked up on every run from api.wordpress.org's version-check
# endpoint, never written into this file, so the check stays correct the day a new major
# ships. Only major.minor counts: WordPress.org treats "Tested up to: 7.2" as covering
# 7.2.1, and a plugin that declares a version newer than stable (common during a beta)
# counts as current.
#
# "Tested up to" is the author's declaration, not a test result. A plugin that's behind
# can still work. What this tells you is which parts of your toolkit nobody has vouched
# for on the release you're testing, so a failure there gets checked against the plugin
# before it gets reported against core.
#
#   bash scripts/tested-up-to.sh                      # the debugging toolkit, the default
#   bash scripts/tested-up-to.sh akismet jetpack      # any WordPress.org slugs
#   wp plugin list --field=name | bash scripts/tested-up-to.sh -   # every plugin on a site
#
# Output: one line per slug, CURRENT, BEHIND or UNKNOWN, then a summary line.
#
# Exit codes:
#   0  every slug declares the current major.minor or newer
#   4  at least one slug is BEHIND or UNKNOWN (not on WordPress.org, or no field)
#   1  error (current release could not be resolved)
#
# Test seams, so check-repo.py can calibrate this without the network:
#   WP_AUDIT_STABLE           pin the current-release answer, skip the API call
#   WP_AUDIT_PLUGIN_INFO_DIR  read <slug>.json from this directory instead of the API

set -uo pipefail

TOOLKIT="query-monitor health-check debug-bar user-switching test-reports create-block-theme wordpress-importer"

slugs=()
if [ "$#" -eq 0 ]; then
  read -r -a slugs <<< "$TOOLKIT"
elif [ "$1" = "-" ]; then
  while read -r s; do [ -n "$s" ] && slugs+=("$s"); done
else
  slugs=("$@")
fi

fetch() { curl -sSfgL --max-time 30 "$1" 2>/dev/null; }
majmin() { printf '%s\n' "$1" | grep -oE '^[0-9]+\.[0-9]+'; }

stable="${WP_AUDIT_STABLE:-}"
if [ -z "$stable" ]; then
  stable="$(fetch "https://api.wordpress.org/core/version-check/1.7/" \
    | grep -oE '"current":"[0-9][^"]*"' | head -1 | sed 's/.*:"//; s/"//')" || stable=""
fi
target="$(majmin "$stable")"
if [ -z "$target" ]; then
  echo "tested-up-to: could not resolve the current WordPress release" >&2
  exit 1
fi

echo "current stable: $stable (comparing major.minor $target)"
behind=0; unknown=0; current=0
for slug in "${slugs[@]}"; do
  if [ -n "${WP_AUDIT_PLUGIN_INFO_DIR:-}" ]; then
    info="$(cat "$WP_AUDIT_PLUGIN_INFO_DIR/$slug.json" 2>/dev/null)" || info=""
  else
    info="$(fetch "https://api.wordpress.org/plugins/info/1.2/?action=plugin_information&request[slug]=$slug&request[fields][sections]=0")" || info=""
  fi
  tested="$(printf '%s' "$info" | grep -oE '"tested":"[^"]*"' | head -1 | sed 's/.*:"//; s/"//')"
  updated="$(printf '%s' "$info" | grep -oE '"last_updated":"[0-9-]{10}' | head -1 | sed 's/.*:"//')"
  have="$(majmin "$tested")"
  if [ -z "$have" ]; then
    printf '   UNKNOWN  %-28s no "Tested up to" on WordPress.org\n' "$slug"
    unknown=$((unknown + 1))
    continue
  fi
  highest="$(printf '%s\n%s\n' "$have" "$target" | sort -V | tail -1)"
  if [ "$have" = "$target" ] || [ "$highest" = "$have" ]; then
    printf '   CURRENT  %-28s tested %-8s updated %s\n' "$slug" "$tested" "${updated:-?}"
    current=$((current + 1))
  else
    printf '   BEHIND   %-28s tested %-8s updated %s (current is %s)\n' "$slug" "$tested" "${updated:-?}" "$target"
    behind=$((behind + 1))
  fi
done

echo "summary: $current current, $behind behind, $unknown unknown, against WordPress $target"
[ "$behind" -eq 0 ] && [ "$unknown" -eq 0 ] && exit 0
exit 4
