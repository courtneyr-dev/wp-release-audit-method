<?php
/**
 * Plugin Name: Breaks On Upgrade
 * Description: Test fixture. Works on WordPress 7.1 and fails five ways on 7.2, so plugin-beta-site.sh can prove it notices.
 */

function breaks_is_new() {
	return version_compare( $GLOBALS['wp_version'], '7.2-alpha', '>=' );
}

add_action( 'admin_menu', function () {
	add_menu_page( 'Breaks', 'Breaks', 'manage_options', 'breaks-fatal', function () {
		if ( breaks_is_new() ) {
			breaks_function_core_removed();
		}
		echo '<p>Fine.</p>';
	} );
	// Same trouble before and after. This one must NOT be reported.
	add_submenu_page( 'breaks-fatal', 'Always', 'Always', 'manage_options', 'breaks-always', function () {
		echo '<script>console.error( "breaks: always noisy" );</script>';
	} );
	if ( ! breaks_is_new() ) {
		add_submenu_page( 'breaks-fatal', 'Gone', 'Gone', 'manage_options', 'breaks-gone', '__return_empty_string' );
	}
} );

add_action( 'wp_footer', function () {
	if ( breaks_is_new() ) {
		echo '<script>console.error( "breaks: front end" );</script>';
		_deprecated_function( 'breaks_old_api', '7.2.0' );
	}
} );

add_action( 'enqueue_block_editor_assets', function () {
	wp_register_script( 'breaks', false, [ 'wp-blocks', 'wp-element' ], '1', true );
	wp_enqueue_script( 'breaks' );
	$tag = breaks_is_new() ? 'section' : 'div';
	wp_add_inline_script( 'breaks', "wp.blocks.registerBlockType( 'breaks/box', { apiVersion: 3, title: 'Box', category: 'text', edit: () => wp.element.createElement( 'div', null, 'Box' ), save: () => wp.element.createElement( '$tag', null, 'Box' ) } );" );
} );
