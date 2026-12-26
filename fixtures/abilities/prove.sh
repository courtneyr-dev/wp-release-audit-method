#!/usr/bin/env bash
# Show that the starter test-abilities.php passes on the corrected fixture and that each fault fails
# the test meant to catch it. Run it through the script that sets up the WordPress test library:
#
#   WP_AUDIT_DB_HOST=... WP_AUDIT_DB_NAME=... WP_AUDIT_DB_USER=... WP_AUDIT_DB_PASS=... \
#   WP_TESTS_PHPUNIT_POLYFILLS_PATH=/path/to/vendor/yoast/phpunit-polyfills PHPUNIT=/path/to/vendor/bin/phpunit \
#     bash scripts/plugin-beta-tests.sh 7.1.5 fixtures/abilities bash prove.sh
set -uo pipefail
cd "$(dirname "$0")" || exit 1
tests=../../plugin-theme-authors/starter-tests/phpunit
bad=0
try() { # fault, the test that has to fail (empty: none may), text its message has to hold
	local out rc=0 failed
	out="$(FAULT="$1" "${PHPUNIT:-phpunit}" --no-configuration --do-not-cache-result --bootstrap bootstrap.php --test-suffix test-abilities.php "$tests" 2>&1)" || rc=$?
	# No fault may let the write run for someone it should refuse, not even the ones the test catches.
	if grep -qF 'RAN rename-item for someone else' <<<"$out"; then
		echo "BAD  ${1:-corrected plugin}: the write ran for someone it should refuse"; bad=1
	fi
	failed="$(grep -oE '^[0-9]+\) Test_Abilities::[a-z_0-9]+' <<<"$out" | sed 's/.*:://' | sort -u | paste -sd' ' -)"
	if [ -z "$2" ] && [ "$rc" = 0 ] && grep -q '^OK (' <<<"$out" && grep -qF 'RAN rename-item for its author' <<<"$out"; then
		echo "ok   corrected plugin: $(grep '^OK (' <<<"$out")"
	elif [ -n "$2" ] && [ "$rc" != 0 ] && [[ " $failed " == *" $2 "* ]] && grep -qF -- "$3" <<<"$out"; then
		echo "ok   $1: failed $failed"
	else
		echo "BAD  ${1:-corrected plugin}: exit $rc, failed '${failed}', wanted '$2' saying '$3'"; tail -40 <<<"$out"; bad=1
	fi
}
try '' '' ''
try unlisted test_every_ability_has_a_case 'myplugin/new-ability'
try readonly test_says_whether_it_only_reads "'readonly' annotation is wrong or missing"
try properties test_schemas_are_valid_json_schema 'input.properties'
try properties-object test_schemas_are_valid_json_schema 'input.properties'
try named-default test_schemas_are_valid_json_schema 'input.properties.default.properties'
try named-enum test_schemas_are_valid_json_schema 'input.properties.enum.properties'
try named-examples test_schemas_are_valid_json_schema 'input.properties.examples.properties'
try lost-rest test_is_in_rest_only_if_it_should_be 'myplugin/list-items should be in REST'
try leaked test_is_in_rest_only_if_it_should_be 'myplugin/read-log should not be in REST'
try denied test_runs_for_someone_allowed_and_matches_its_output_schema 'should run for editor'
try output test_runs_for_someone_allowed_and_matches_its_output_schema 'has invalid output'
try output-hidden test_runs_for_someone_allowed_and_matches_its_output_schema 'output[0] is not of type string'
try open test_refuses_everyone_else_with_403 'told this subscriber yes'
try in-callback test_refuses_everyone_else_with_403 'told this author yes'
try late-403 test_refuses_everyone_else_with_403 'told this author yes'
try changes-its-mind test_refuses_everyone_else_with_403 'told this subscriber no, then let them in'
try refused-as-200 test_refuses_everyone_else_with_403 'told this subscriber no, but answered 200'
exit "$bad"
