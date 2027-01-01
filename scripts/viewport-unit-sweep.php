<?php
/**
 * VIEW-2 end-to-end on a REAL theme.json file (no filters, no mocking).
 * Theme vp-test-theme declares settings.viewport = { mobile: 30em, tablet: 500px }.
 * Precondition is asserted before any verdict is read.
 *
 * Make the theme first, in wp-content/themes/vp-test-theme on a throwaway site: a style.css with a
 * Theme Name, an empty templates/index.html, and a theme.json holding
 * {"version":3,"settings":{"viewport":{"mobile":"30em","tablet":"500px"}}}
 * Then: wp eval-file scripts/viewport-unit-sweep.php. It switches themes and switches back.
 */

$orig = get_stylesheet();
echo "== build " . get_bloginfo( 'version' ) . " | starting theme: $orig\n\n";

switch_theme( 'vp-test-theme' );
WP_Theme_JSON_Resolver::clean_cached_data();
wp_cache_flush();

echo "== PRECONDITION (a verdict below is void unless these pass)\n";
$active = get_stylesheet();
echo "  active theme: $active " . ( 'vp-test-theme' === $active ? 'OK' : 'FAIL' ) . "\n";

$raw = json_decode( file_get_contents( get_stylesheet_directory() . '/theme.json' ), true );
echo "  theme.json on disk declares: " . wp_json_encode( $raw['settings']['viewport'] ) . "\n";

$settings = wp_get_global_settings( array( 'viewport' ) );
$vp       = ( is_array( $settings ) && isset( $settings['mobile'] ) ) ? array( 'mobile' => $settings['mobile'], 'tablet' => $settings['tablet'] ?? null ) : null;
echo "  resolved settings.viewport: " . wp_json_encode( $vp ) . "\n";

$precondition_ok = ( 'vp-test-theme' === $active && $vp && '30em' === $vp['mobile'] );
echo "  PRECONDITION: " . ( $precondition_ok ? 'PASS — authored values reached the resolver' : 'FAIL — authored values did NOT reach the resolver; everything below is void' ) . "\n\n";

echo "== emitted media queries from the real pipeline\n";
$queries = WP_Theme_JSON::get_viewport_media_queries( $settings, array( 'include_desktop' => true ) );
foreach ( $queries as $k => $q ) {
	echo sprintf( "  %-10s %s\n", $k, $q );
}
echo "\n";

echo "== does the emitted @tablet band invert by reader root font size?\n";
$tq = $queries['@tablet'] ?? '';
if ( preg_match_all( '/(\d*\.?\d+)(px|em|rem)/', $tq, $m, PREG_SET_ORDER ) && count( $m ) >= 2 ) {
	echo "  query: $tq\n";
	foreach ( array( 9, 12, 16, 18, 20, 24 ) as $r ) {
		$lo = ( 'px' === $m[0][2] ) ? (float) $m[0][1] : (float) $m[0][1] * $r;
		$hi = ( 'px' === $m[1][2] ) ? (float) $m[1][1] : (float) $m[1][1] * $r;
		echo sprintf( "    root=%2dpx: (%6.1fpx < width <= %6.1fpx) => %s\n", $r, $lo, $hi, $lo < $hi ? sprintf( 'matches a %.0fpx band', $hi - $lo ) : 'NEVER MATCHES' );
	}
}
echo "\n";

echo "== does a stored blockVisibility hide actually reach rendered CSS?\n";
$block_markup = '<!-- wp:paragraph {"metadata":{"blockVisibility":{"viewport":{"tablet":false}}}} --><p>hide me on tablet</p><!-- /wp:paragraph -->';
$blocks       = parse_blocks( $block_markup );
echo "  stored metadata: " . wp_json_encode( $blocks[0]['attrs']['metadata']['blockVisibility']['viewport'] ) . "\n";
$rendered = do_blocks( $block_markup );
echo "  rendered html: " . trim( preg_replace( '/\s+/', ' ', $rendered ) ) . "\n";

// The visibility CSS lands in the style engine store, not inline.
$store = WP_Style_Engine_CSS_Rules_Store::get_store( 'block-supports' );
$css   = WP_Style_Engine::compile_stylesheet_from_css_rules( $store->get_all_rules(), array( 'prettify' => false ) );
echo "  block-supports CSS emitted: " . ( $css ? $css : '(none)' ) . "\n";
$has_tablet_rule = ( false !== strpos( $css, '500px' ) || false !== strpos( $css, '30em' ) );
echo "  contains an authored breakpoint value: " . ( $has_tablet_rule ? 'YES' : 'no' ) . "\n\n";

echo "== full global stylesheet check (what the browser actually receives)\n";
$sheet = wp_get_global_stylesheet();
foreach ( array( '30em', '500px', '480px', '782px' ) as $needle ) {
	echo sprintf( "  contains %-7s : %s\n", $needle, false !== strpos( $sheet, $needle ) ? 'yes' : 'no' );
}
echo "\n";

echo "== silence check with a working control\n";
$fired = array();
add_action( 'doing_it_wrong_run', function ( $fn ) use ( &$fired ) { $fired[] = $fn; } );
WP_Theme_JSON_Resolver::clean_cached_data();
wp_get_global_settings( array( 'viewport' ) );
WP_Theme_JSON::get_viewport_media_queries( $settings, array( 'include_desktop' => true ) );
echo "  _doing_it_wrong fired during viewport resolution: " . ( $fired ? implode( ', ', $fired ) : 'NONE' ) . "\n";
_doing_it_wrong( 'view2_control', 'deliberate control', '7.1' );
echo "  control probe: " . ( in_array( 'view2_control', $fired, true ) ? 'fired (silence result trustworthy)' : 'DID NOT FIRE (silence result meaningless)' ) . "\n\n";

switch_theme( $orig );
WP_Theme_JSON_Resolver::clean_cached_data();
wp_cache_flush();
echo "restored theme: " . get_stylesheet() . "\n";
