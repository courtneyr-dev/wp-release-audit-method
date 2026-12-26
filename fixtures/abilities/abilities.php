<?php
/**
 * Plugin Name: Abilities fixture
 * Description: The two abilities the starter test lists. FAULT=<name> breaks one thing, so the test can be seen failing.
 * Version: 1.0.0
 * Requires at least: 6.9
 *
 * The names are in prove.sh. With no FAULT it is the corrected plugin.
 */

defined( 'ABSPATH' ) || exit;

add_action(
	'wp_abilities_api_categories_init',
	function () {
		wp_register_ability_category( 'myplugin', array( 'label' => 'My plugin', 'description' => 'Fixture.' ) );
	}
);

add_action(
	'wp_abilities_api_init',
	function () {
		$fault = getenv( 'FAULT' );
		$list  = array(
			'label'               => 'List items',
			'description'         => 'Lists the titles of items.',
			'category'            => 'myplugin',
			'input_schema'        => array(
				'type'                 => 'object',
				'properties'           => 'properties' === $fault ? array() : new stdClass(),
				'additionalProperties' => false,
				'default'              => array(),
			),
			'output_schema'       => array(
				'type'  => 'array',
				'items' => array( 'type' => 'string' ),
			),
			'permission_callback' => fn() => current_user_can( 'denied' === $fault ? 'manage_options' : 'edit_others_posts' ),
			'execute_callback'    => fn() => in_array( $fault, array( 'output', 'output-hidden' ), true ) ? array( array( 'title' => 'One' ) ) : array( 'One', 'Two' ),
			'meta'                => array(
				'show_in_rest' => true,
				'annotations'  => 'readonly' === $fault ? array() : array( 'readonly' => true ),
			),
		);
		wp_register_ability( 'myplugin/list-items', $list );
		if ( 'unlisted' === $fault ) {
			wp_register_ability( 'myplugin/new-ability', $list );
		}

		wp_register_ability(
			'myplugin/rename-item',
			array(
				'label'               => 'Rename an item',
				'description'         => 'Changes the title of one item.',
				'category'            => 'myplugin',
				'input_schema'        => array(
					'type'                 => 'object',
					'properties'           => array(
						'id'    => array( 'type' => 'integer' ),
						'title' => array( 'type' => 'string' ),
					),
					'required'             => array( 'id', 'title' ),
					'additionalProperties' => false,
				),
				'output_schema'       => array(
					'type'       => 'object',
					'properties' => array(
						'success' => array( 'type' => 'boolean' ),
						'message' => array( 'type' => 'string' ),
					),
					'required'   => array( 'success' ),
				),
				'permission_callback' => function ( $input ) use ( $fault ) {
					if ( 'open' === $fault ) {
						return true;
					}
					// Asks about the site, not about this item.
					if ( 'in-callback' === $fault ) {
						return current_user_can( 'edit_posts' );
					}
					return current_user_can( 'edit_post', $input['id'] );
				},
				'execute_callback'    => function ( $input ) use ( $fault ) {
					if ( 'in-callback' === $fault && ! current_user_can( 'edit_post', $input['id'] ) ) {
						return array( 'success' => false, 'message' => 'You cannot edit this item.' );
					}
					return array( 'success' => (bool) wp_update_post( array( 'ID' => $input['id'], 'post_title' => sanitize_text_field( $input['title'] ) ) ) );
				},
				'meta'                => array(
					'show_in_rest' => true,
					'annotations'  => array( 'readonly' => false ),
				),
			)
		);
	}
);

// Core's own output check can be switched off, which leaves only the test's.
if ( 'output-hidden' === getenv( 'FAULT' ) ) {
	add_filter( 'wp_ability_validate_output', '__return_true' );
}
