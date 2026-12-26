<?php
function demo_same( $a ) { return $a; }
/** A docblock and a comment. The behavior is the same. */
function demo_comment_only( $a ) {
	// Explain.
	return $a;
}
function demo_deprecated() { _deprecated_function( __FUNCTION__, '9.1.0', 'demo_new()' ); return 1; }
function demo_required( $a, $b ) { return $a; }
function demo_optional( $a, $b = 1 ) { return $a; }
function demo_default( $a = false ) { return $a; }
function demo_body( $a ) { return $a + 1; }
function demo_own_name() { return 2; }
function demo_new() {}
class Demo_Base {
	public function kept() { return static::helper(); }
	public function overridden( $a, $b ) { return $a; }
	public function called() { return 2; }
	private function secret() { return 2; }
}
do_action( 'demo_hook_same', $a );
do_action( 'demo_hook_fewer', $a );
do_action( "demo_save_{$type}", $a );
do_action( 'demo_hook_new', $a );
