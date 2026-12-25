<?php
demo_same( 1 );
demo_comment_only( 1 );
demo_removed();
demo_deprecated();
demo_required( 1 );
demo_optional( 1 );
demo_default();
demo_body( 1 );
function demo_own_name() {}
demo_own_name();
class Mine extends Demo_Base {
	public function overridden( $a ) { return $a; }
}
( new Mine() )->called();
( new Mine() )->kept();
( new Mine() )->secret();
add_action( 'demo_hook_same', 'x' );
add_action( 'demo_hook_removed', 'x' );
add_action( 'demo_hook_fewer', 'x', 10, 2 );
add_action( 'demo_save_recipe', 'x', 10, 1 );
$html = '<!-- wp:quote --><!-- /wp:quote --><!-- wp:code -->';
