<?php
/**
 * Plugin Name: PHP floor fixture, sound
 * Description: Correct on PHP 5.6. Every line here once raised a false alarm. The floor is in readme.txt.
 */

// Classes that another plugin supplies.
if ( defined( 'WP_CLI' ) ) {
	WP_CLI::add_command( 'compat-floor', 'Compat_Floor_Command' );
}
class Compat_Floor_Gateway extends WC_Payment_Gateway {}

// Not about PHP: an action whose callback returns something.
add_action( 'init', function () {
	return true;
} );

// WordPress supplies these on older PHP.
var_dump( str_contains( 'a', 'b' ), array_is_list( array() ), array_any( array(), 'is_int' ) );

// Guards.
echo function_exists( 'mb_trim' ) ? mb_trim( ' a ' ) : trim( ' a ' );
if ( PHP_VERSION_ID >= 80400 ) {
	echo mb_trim( ' a ' ); // @phpstan-ignore function.notFound
}

// Naming a class that may not exist.
function compat_floor_close( $image ) {
	try {
		return $image instanceof GdImage || is_resource( $image );
	} catch ( ValueError $e ) {
		return false;
	}
}

// PHPStan words its error about this comment differently on PHP 7 and 8.
function compat_floor_posts( WP_Post ...$posts ) {
	/**
	 * Filters the posts.
	 *
	 * @param WP_Post $posts The posts.
	 */
	return apply_filters( 'compat_floor_posts', $posts );
}
