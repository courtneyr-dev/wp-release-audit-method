<?php
/**
 * Plugin Name: PHP floor fixture, planted
 * Description: Says it runs on PHP 8.2 and uses three things that arrived in 8.3 and 8.4.
 * Requires PHP: 8.2
 */

class Compat_Floor_Planted {
	const string NAME = 'planted';
}
echo mb_trim( ' a ' );
var_dump( json_validate( '{}' ) );
