<?php
/**
 * Plugin Name: PHP floor fixture, sound
 * Description: The same work on PHP 8.2, asking first where a function may be missing.
 * Requires PHP: 8.2
 */

class Compat_Floor_Sound {
	const NAME = 'sound';
}
echo function_exists( 'mb_trim' ) ? mb_trim( ' a ' ) : trim( ' a ' );
