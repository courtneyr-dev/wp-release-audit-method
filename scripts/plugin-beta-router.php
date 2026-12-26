<?php
// Router for PHP's built-in server: real files as they are, everything else through WordPress.
// The built-in server hands over "/../" as sent, so a path has to resolve to inside the site to count.
$root = realpath( $_SERVER['DOCUMENT_ROOT'] );
$path = (string) parse_url( $_SERVER['REQUEST_URI'], PHP_URL_PATH );
$file = (string) realpath( $root . $path );
if ( $file !== $root && ! str_starts_with( $file, $root . '/' ) ) {
	$file = '';
}
if ( is_dir( $file ) && is_file( rtrim( $file, '/' ) . '/index.php' ) ) {
	$_SERVER['SCRIPT_NAME']     = rtrim( $path, '/' ) . '/index.php';
	$_SERVER['PHP_SELF']        = $_SERVER['SCRIPT_NAME'];
	$_SERVER['SCRIPT_FILENAME'] = rtrim( $file, '/' ) . '/index.php';
	chdir( $file );
	require $_SERVER['SCRIPT_FILENAME'];
	return true;
}
if ( is_file( $file ) ) {
	return false;
}
$_SERVER['SCRIPT_NAME']     = '/index.php';
$_SERVER['PHP_SELF']        = '/index.php';
$_SERVER['SCRIPT_FILENAME'] = $_SERVER['DOCUMENT_ROOT'] . '/index.php';
chdir( $_SERVER['DOCUMENT_ROOT'] );
require $_SERVER['SCRIPT_FILENAME'];
return true;
