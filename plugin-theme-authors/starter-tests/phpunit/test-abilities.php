<?php
/**
 * Abilities API: who can run each ability, and whether it answers the way it says it does.
 *
 * AI clients and the REST API act on what an ability declares. When a declaration is wrong, PHP
 * callers rarely notice: a refused write that answers 200 looks like it worked, and a read that
 * doesn't say it's a read makes a client ask for permission first.
 *
 * EDIT: PREFIX and cases(). If an ability calls another site, answer for it in set_up() with the
 * pre_http_request filter. If your plugin registers no abilities, delete this file.
 */

class Test_Abilities extends WP_UnitTestCase {

	/** EDIT: what your ability names start with. */
	const PREFIX = 'myplugin/';

	/**
	 * EDIT: one entry for every ability you register.
	 *
	 * rest     True when REST clients can run it, false when only PHP can.
	 * reads    True when it changes nothing on the site.
	 * allowed  A role that may run it.
	 * refused  Roles that may not. For an ability that works on one person's content, list the same
	 *          role again: each user here is a new one, so 'author' means a different author.
	 *          An ability anyone may run has array( 'anyone' ), and is run signed out instead.
	 * input    Leave out if it takes none. Gets the allowed user's ID and returns the input.
	 */
	public static function cases() {
		return array(
			'myplugin/list-items'  => array(
				'rest'    => true,
				'reads'   => true,
				'allowed' => 'editor',
				'refused' => array( 'subscriber' ),
			),
			'myplugin/read-log'    => array(
				'rest'    => false,
				'reads'   => true,
				'allowed' => 'administrator',
				'refused' => array( 'editor' ),
			),
			'myplugin/rename-item' => array(
				'rest'    => true,
				'reads'   => false,
				'allowed' => 'author',
				'refused' => array( 'subscriber', 'author' ),
				'input'   => function ( $user_id ) {
					return array(
						'id'    => self::factory()->post->create( array( 'post_author' => $user_id ) ),
						'title' => 'New name',
					);
				},
			),
		);
	}

	public function set_up() {
		parent::set_up();
		if ( ! function_exists( 'wp_get_abilities' ) ) {
			$this->markTestSkipped( 'The Abilities API arrived in WordPress 6.9.' );
		}
	}

	public static function names() {
		$names = array_keys( self::cases() );
		return array_combine( $names, array_map( fn( $name ) => array( $name ), $names ) );
	}

	public function test_every_ability_has_a_case() {
		$registered = array_filter( array_keys( wp_get_abilities() ), fn( $name ) => ! str_starts_with( $name, 'core/' ) );
		$this->assertEqualsCanonicalizing(
			array_keys( self::cases() ),
			array_values( array_filter( $registered, fn( $name ) => str_starts_with( $name, self::PREFIX ) ) ),
			'cases() and the registered abilities differ. A new ability needs a case, and one that is gone breaks whoever called it. Registered, apart from core\'s: ' . ( implode( ', ', $registered ) ?: 'none' ) . '.'
		);
	}

	/** @dataProvider names */
	public function test_is_in_rest_only_if_it_should_be( $name ) {
		$this->assertArrayHasKey( 'rest', self::cases()[ $name ], "$name: say whether REST clients can run it." );
		wp_set_current_user( $this->user( 'administrator' ) );
		$rest = self::cases()[ $name ]['rest'];
		$this->assertSame(
			$rest ? 200 : 404,
			rest_do_request( "/wp-abilities/v1/abilities/$name" )->get_status(),
			"$name should " . ( $rest ? '' : 'not ' ) . "be in REST. Check 'show_in_rest' in its meta."
		);
	}

	/** @dataProvider names */
	public function test_says_whether_it_only_reads( $name ) {
		$annotations = $this->ability( $name )->get_meta_item( 'annotations' );
		$this->assertSame(
			self::cases()[ $name ]['reads'],
			! empty( $annotations['readonly'] ),
			"$name: the 'readonly' annotation is wrong or missing. Core picks GET or POST from it, and AI clients decide from it whether to ask first."
		);
	}

	/** @dataProvider names */
	public function test_schemas_are_valid_json_schema( $name ) {
		$ability = $this->ability( $name );
		$this->assertNotEmpty( $ability->get_output_schema(), "$name has no output schema, so nothing checks what it returns." );
		foreach ( array( 'input' => $ability->get_input_schema(), 'output' => $ability->get_output_schema() ) as $which => $schema ) {
			$this->assertSame(
				array(),
				self::bad_properties( $schema, $which ),
				"$name: leave 'properties' out when there are none. An empty array() becomes [], which strict clients reject. With new stdClass(), a client that sends any property gets a fatal error from core instead of a 400."
			);
		}
	}

	/** @dataProvider names */
	public function test_runs_for_someone_allowed_and_matches_its_output_schema( $name ) {
		$case    = self::cases()[ $name ];
		$allowed = $this->user( $case['allowed'] );
		$input   = $this->input( $case, $allowed );

		wp_set_current_user( array( 'anyone' ) === $case['refused'] ? 0 : $allowed );
		$answer = $this->run_ability( $name, $input );
		$this->assertSame( 200, $answer['status'], "$name should run for {$case['allowed']}: " . wp_json_encode( $answer['data'] ) );

		// Checked again here because a filter can switch off core's own check.
		$valid = rest_validate_value_from_schema( $answer['data'], $this->ability( $name )->get_output_schema(), 'output' );
		$this->assertTrue( $valid, "$name: " . ( is_wp_error( $valid ) ? $valid->get_error_message() : '' ) );
	}

	/** @dataProvider names */
	public function test_refuses_everyone_else_with_403( $name ) {
		$case = self::cases()[ $name ];
		$this->assertNotEmpty( $case['refused'], "$name: name a role that may not run it, or say 'anyone' may." );
		if ( array( 'anyone' ) === $case['refused'] ) {
			return;
		}
		$input = $this->input( $case, $this->user( $case['allowed'] ) );
		$role  = '';
		// Core fires this after its own permission check and just before the ability runs.
		add_action(
			'wp_before_execute_ability',
			function ( $running ) use ( $name, &$role ) {
				$this->assertNotSame( $name, $running, "$name told this $role no, then let them in. Stopped before it ran. Does permission_callback remember an earlier answer, or read its input differently over REST?" );
			}
		);
		foreach ( $case['refused'] as $role ) {
			wp_set_current_user( $this->user( $role ) );
			// Ask first. After a yes, running it would really do what this person may not do.
			$this->assertFalse(
				$this->may_run( $name, $input ),
				"$name told this $role yes, so the test didn't run it. Check the capability for the item itself in permission_callback. A check in execute_callback comes too late: clients ask first."
			);
			$answer = $this->run_ability( $name, $input );
			$this->assertSame(
				403,
				$answer['status'],
				"$name told this $role no, but answered {$answer['status']} when run. Clients go by the status, so a refusal has to be a 403. It answered: " . wp_json_encode( $answer['data'] )
			);
		}
	}

	private function ability( $name ) {
		$this->assertTrue( wp_has_ability( $name ), "$name is not registered." );
		return wp_get_ability( $name );
	}

	/** What the ability answers when asked first. Core hands the callback prepared input, so this does too. */
	private function may_run( $name, $input ) {
		$ability = $this->ability( $name );
		$input   = method_exists( $ability, 'prepare_input' ) ? $ability->prepare_input( $input ) : $ability->normalize_input( $input );
		$this->assertNotWPError( $input, "$name can't use the input in its case." );
		return true === $ability->check_permissions( $input );
	}

	private function user( $role ) {
		return self::factory()->user->create( array( 'role' => $role ) );
	}

	private function input( $case, $user_id ) {
		return isset( $case['input'] ) ? $case['input']( $user_id ) : null;
	}

	/** Over REST, as a client would. A case with 'rest' => false runs in PHP, with the same answers. */
	private function run_ability( $name, $input ) {
		$ability     = $this->ability( $name );
		$annotations = $ability->get_meta_item( 'annotations' );

		if ( ! self::cases()[ $name ]['rest'] ) {
			if ( ! $this->may_run( $name, $input ) ) {
				return array( 'status' => 403, 'data' => null );
			}
			$result = $ability->execute( $input );
			return is_wp_error( $result )
				? array( 'status' => 500, 'data' => $result->get_error_message() )
				: array( 'status' => 200, 'data' => $result );
		}

		$method = 'POST';
		if ( ! empty( $annotations['readonly'] ) ) {
			$method = 'GET';
		} elseif ( ! empty( $annotations['destructive'] ) && ! empty( $annotations['idempotent'] ) ) {
			$method = 'DELETE';
		}
		$request = new WP_REST_Request( $method, "/wp-abilities/v1/abilities/$name/run" );
		if ( null !== $input && 'POST' === $method ) {
			$request->set_header( 'Content-Type', 'application/json' );
			$request->set_body( wp_json_encode( array( 'input' => $input ) ) );
		} elseif ( null !== $input ) {
			$request->set_query_params( array( 'input' => $input ) );
		}
		$response = rest_do_request( $request );
		return array( 'status' => $response->get_status(), 'data' => $response->get_data() );
	}

	/**
	 * Where in a schema 'properties' is anything but an array of named properties.
	 *
	 * Inside 'properties' every key is a name the plugin chose, so one called 'default' or 'enum' is
	 * another schema. Anywhere else those keys hold data, which can have empty lists in it.
	 */
	private static function bad_properties( $schema, $path, $keys_are_names = false ) {
		$found = array();
		foreach ( is_array( $schema ) ? $schema : array() as $key => $value ) {
			if ( ! $keys_are_names && in_array( $key, array( 'default', 'enum', 'examples' ), true ) ) {
				continue;
			}
			$is_properties = ! $keys_are_names && 'properties' === $key;
			if ( $is_properties && ( ! is_array( $value ) || wp_is_numeric_array( $value ) ) ) {
				$found[] = "$path.properties";
			}
			$found = array_merge( $found, self::bad_properties( $value, "$path.$key", $is_properties ) );
		}
		return $found;
	}
}
