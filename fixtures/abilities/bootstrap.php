<?php
// Loads the fixture plugin into the WordPress test library, for prove.sh.
require_once getenv( 'WP_TESTS_DIR' ) . '/includes/functions.php';
tests_add_filter( 'muplugins_loaded', fn() => require __DIR__ . '/abilities.php' );
require getenv( 'WP_TESTS_DIR' ) . '/includes/bootstrap.php';
