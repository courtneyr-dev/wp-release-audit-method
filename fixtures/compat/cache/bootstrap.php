<?php
// Loads the fixture plugin into the WordPress test library, for prove.py.
require_once getenv( 'WP_TESTS_DIR' ) . '/includes/functions.php';
tests_add_filter( 'muplugins_loaded', fn() => require __DIR__ . '/cache.php' );
require getenv( 'WP_TESTS_DIR' ) . '/includes/bootstrap.php';
