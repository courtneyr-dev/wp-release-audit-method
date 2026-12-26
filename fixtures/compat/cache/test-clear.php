<?php
class Test_Clear extends WP_UnitTestCase {
	public function test_clearing_removes_a_saved_lookup() {
		set_transient( compat_fixture_key( 'one' ), 'saved', HOUR_IN_SECONDS );
		$this->assertSame( 'saved', get_transient( compat_fixture_key( 'one' ) ) );
		compat_fixture_clear();
		$this->assertFalse( get_transient( compat_fixture_key( 'one' ) ), 'The lookup is still served after clearing.' );
	}
}
