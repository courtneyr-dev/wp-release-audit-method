<?php
/**
 * Plugin Name: PHP floor fixture, planted
 * Description: Says it runs on PHP 7.4 and uses things that arrived later, among errors that aren't about PHP.
 * Requires PHP: 7.4
 */

class Compat_Floor_Planted extends WP_CLI_Command {
	/**
	 * A constant with a type arrived in PHP 8.3.
	 */
	const string NAME = 'planted';
}
WP_CLI::log( 'This class belongs to WP-CLI.' );
echo compat_floor_unknown( mb_trim( ' a ' ) );
var_dump( json_validate( '{}' ) );
$compat_floor_map = new WeakMap();
if ( PHP_VERSION_ID >= 80000 ) {
	echo mb_trim( 'This arrived in 8.4, so the version check is wrong.' );
}
echo PDO::COMPAT_FLOOR_UNKNOWN, ReflectionClassConstant::IS_FINAL;
