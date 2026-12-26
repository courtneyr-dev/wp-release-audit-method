<?php
/**
 * Plugin Name: Abilities fixture
 * Description: The three abilities the starter test lists. FAULT=<name> breaks one thing, so the test can be seen failing.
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
				'show_in_rest' => 'lost-rest' !== $fault,
				'annotations'  => 'readonly' === $fault ? array() : array( 'readonly' => true ),
			),
		);
		if ( 'properties' === $fault ) {
			$list['input_schema']['properties'] = array();
		}
		if ( 'properties-object' === $fault ) {
			$list['input_schema']['properties'] = new stdClass();
		}
		wp_register_ability( 'myplugin/list-items', $list );
		if ( 'unlisted' === $fault ) {
			wp_register_ability( 'myplugin/new-ability', $list );
		}

		wp_register_ability(
			'myplugin/read-log',
			array(
				'label'               => 'Read the log',
				'description'         => 'Returns the last line of the log. Not for REST.',
				'category'            => 'myplugin',
				'output_schema'       => array( 'type' => 'string' ),
				'permission_callback' => fn() => current_user_can( 'manage_options' ),
				'execute_callback'    => fn() => 'Nothing happened.',
				'meta'                => array(
					'show_in_rest' => 'leaked' === $fault,
					'annotations'  => array( 'readonly' => true ),
				),
			)
		);

		// Inputs can be named after JSON Schema keywords. The value under each one's own 'default' is
		// data, where an empty list is fine.
		$named = array();
		foreach ( array( 'default', 'enum', 'examples' ) as $name ) {
			$named[ $name ] = array(
				'type'       => 'object',
				'properties' => "named-$name" === $fault ? array() : array( 'note' => array( 'type' => 'string' ) ),
				'default'    => array( 'properties' => array() ),
			);
		}

		wp_register_ability(
			'myplugin/rename-item',
			array(
				'label'               => 'Rename an item',
				'description'         => 'Changes the title of one item.',
				'category'            => 'myplugin',
				'input_schema'        => array(
					'type'                 => 'object',
					'properties'           => $named + array(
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
					// Says no when asked, then yes when run.
					if ( 'changes-its-mind' === $fault ) {
						static $asked = array();
						$seen = isset( $asked[ get_current_user_id() ] );
						$asked[ get_current_user_id() ] = true;
						return $seen || current_user_can( 'edit_post', $input['id'] );
					}
					// Asks about the site, not about this item.
					if ( in_array( $fault, array( 'in-callback', 'late-403' ), true ) ) {
						return current_user_can( 'edit_posts' );
					}
					return current_user_can( 'edit_post', $input['id'] );
				},
				'execute_callback'    => function ( $input ) use ( $fault ) {
					// prove.sh reads this to see whether the write ran for someone it should refuse.
					fwrite( STDERR, 'RAN rename-item for ' . ( current_user_can( 'edit_post', $input['id'] ) ? 'its author' : 'someone else' ) . "\n" );
					if ( 'in-callback' === $fault && ! current_user_can( 'edit_post', $input['id'] ) ) {
						return array( 'success' => false, 'message' => 'You cannot edit this item.' );
					}
					if ( 'late-403' === $fault && ! current_user_can( 'edit_post', $input['id'] ) ) {
						return new WP_Error( 'cannot_edit', 'You cannot edit this item.', array( 'status' => 403 ) );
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

// Refuses, but answers 200 with the refusal in the body.
if ( 'refused-as-200' === getenv( 'FAULT' ) ) {
	add_filter(
		'rest_request_after_callbacks',
		fn( $response, $handler, $request ) => is_wp_error( $response ) && str_ends_with( $request->get_route(), 'rename-item/run' )
			? new WP_REST_Response( array( 'success' => false, 'message' => $response->get_error_message() ) )
			: $response,
		10,
		3
	);
}

// Core's own output check can be switched off, which leaves only the test's.
if ( 'output-hidden' === getenv( 'FAULT' ) ) {
	add_filter( 'wp_ability_validate_output', '__return_true' );
}
