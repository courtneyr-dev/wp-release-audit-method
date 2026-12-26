<?php
/**
 * Plugin Name: Object cache fixture
 * Description: Saves a lookup and clears it. FAULT=rows clears it in a way that only works without an object cache.
 * Version: 1.0.0
 */

defined( 'ABSPATH' ) || exit;

function compat_fixture_key( $lookup ) {
	return 'compat_' . get_option( 'compat_version', 1 ) . '_' . md5( $lookup );
}

function compat_fixture_clear() {
	global $wpdb;
	if ( 'rows' === getenv( 'FAULT' ) ) {
		// With an object cache, transients aren't in this table, so it finds none to delete.
		$rows = $wpdb->get_col( "SELECT option_name FROM $wpdb->options WHERE option_name LIKE '\\_transient\\_compat\\_%'" );
		array_map( 'delete_option', $rows );
		return;
	}
	update_option( 'compat_version', get_option( 'compat_version', 1 ) + 1 );
}
