<?php
function demo_same( $a ) { return $a; }
function demo_comment_only( $a ) { return $a; }
function demo_removed() {}
function demo_deprecated() { return 1; }
function demo_required( $a ) { return $a; }
function demo_optional( $a ) { return $a; }
function demo_default( $a = true ) { return $a; }
function demo_body( $a ) { return $a; }
function demo_own_name() { return 1; }
class Demo_Base {
	public function kept() { return $this->helper(); }
	public function overridden( $a ) { return $a; }
	public function called() { return 1; }
	private function secret() { return 1; }
}
do_action( 'demo_hook_same', $a );
do_action( 'demo_hook_removed', $a );
do_action( 'demo_hook_fewer', $a, $b );
do_action( "demo_save_{$type}", $a, $b );
