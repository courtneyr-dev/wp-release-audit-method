<?php
/**
 * X-SERIAL-01 — parse->serialize fixed-point test.
 * Throwaway sites only: it publishes 8 posts, then deletes them.
 * Run with `wp eval-file scripts/x-serial-01-fixed-point.php`.
 * Gate: if re-saving unchanged content mutates bytes, every byte-diff assertion elsewhere is noise.
 */

function xs_report( $label, $ok, $detail = '' ) {
	printf( "%-52s %s %s\n", $label, $ok ? 'IDENTICAL' : 'MUTATED  ', $detail );
}

echo "== build: " . get_bloginfo( 'version' ) . " | PHP " . PHP_VERSION . " | theme " . get_stylesheet() . "\n\n";

// ---------- Leg 1: pure parse -> serialize over the stored corpus ----------
$posts = get_posts( array(
	'post_type'      => array( 'post', 'page' ),
	'posts_per_page' => -1,
	'post_status'    => array( 'publish', 'draft', 'private', 'future' ),
) );

echo "== LEG 1: parse_blocks() -> serialize_blocks() over stored corpus (" . count( $posts ) . " posts)\n";
$mutated = array();
$blockful = 0;
foreach ( $posts as $p ) {
	if ( ! has_blocks( $p->post_content ) ) {
		continue;
	}
	$blockful++;
	$round = serialize_blocks( parse_blocks( $p->post_content ) );
	if ( $round !== $p->post_content ) {
		$mutated[] = array(
			'id'    => $p->ID,
			'title' => $p->post_title,
			'in'    => strlen( $p->post_content ),
			'out'   => strlen( $round ),
		);
	}
}
echo "block-containing posts: $blockful | mutated by round-trip: " . count( $mutated ) . "\n";
foreach ( array_slice( $mutated, 0, 12 ) as $m ) {
	echo "  MUTATED #{$m['id']} ({$m['in']}->{$m['out']} bytes) {$m['title']}\n";
}
echo "\n";

// ---------- Leg 2: encoding matrix through wp_update_post (no edit) ----------
echo "== LEG 2: wp_update_post() re-save with UNCHANGED content, by encoding class\n";
$cases = array(
	'ASCII'        => '<!-- wp:paragraph --><p>Plain ascii content.</p><!-- /wp:paragraph -->',
	'multibyte'    => '<!-- wp:paragraph --><p>Ünïcödé — naïve café résumé, ß and ø.</p><!-- /wp:paragraph -->',
	'emoji'        => '<!-- wp:paragraph --><p>Emoji: 🧪🔬👩‍💻 family 👨‍👩‍👧‍👦 flag 🏴󠁧󠁢󠁳󠁣󠁴󠁿</p><!-- /wp:paragraph -->',
	'RTL'          => '<!-- wp:paragraph --><p>عربى نص تجريبى — עברית טקסט</p><!-- /wp:paragraph -->',
	'nested/attrs' => '<!-- wp:group {"layout":{"type":"constrained"},"style":{"spacing":{"padding":{"top":"2rem"}}}} --><div class="wp-block-group"><!-- wp:paragraph {"dropCap":true,"fontSize":"large"} --><p class="has-large-font-size">Nested with attrs.</p><!-- /wp:paragraph --></div><!-- /wp:group -->',
	'deprecated'   => '<!-- wp:paragraph {"align":"center","customTextColor":"#ff0000"} --><p style="color:#ff0000" class="has-text-align-center">Deprecated attribute shape.</p><!-- /wp:paragraph -->',
	'html-entity'  => '<!-- wp:paragraph --><p>Ampersand &amp; entity &lt;tag&gt; &nbsp; &#8212; dash</p><!-- /wp:paragraph -->',
	'raw-freeform' => 'Classic freeform content with <strong>html</strong> and no block delimiters.',
);

$ids = array();
foreach ( $cases as $name => $content ) {
	$id = wp_insert_post( array(
		'post_title'   => 'XSERIAL ' . $name,
		'post_content' => $content,
		'post_status'  => 'publish',
		'post_type'    => 'post',
	) );
	$ids[ $name ] = $id;

	$stored_after_insert = get_post( $id )->post_content;
	$insert_ok           = ( $stored_after_insert === $content );

	// Re-save the EXACT stored bytes, no edit.
	wp_update_post( array( 'ID' => $id, 'post_content' => $stored_after_insert ) );
	clean_post_cache( $id );
	$after_resave = get_post( $id )->post_content;

	xs_report(
		"  $name (insert)",
		$insert_ok,
		$insert_ok ? '' : '[' . strlen( $content ) . '->' . strlen( $stored_after_insert ) . ' bytes]'
	);
	xs_report(
		"  $name (re-save unchanged)",
		$after_resave === $stored_after_insert,
		$after_resave === $stored_after_insert ? '' : '[' . strlen( $stored_after_insert ) . '->' . strlen( $after_resave ) . ' bytes]'
	);
}
echo "\n";

// ---------- Leg 3: REST re-save (different sanitization pipeline) ----------
echo "== LEG 3: REST wp/v2/posts re-save with UNCHANGED content\n";
$admin = get_users( array( 'role' => 'administrator', 'number' => 1 ) );
wp_set_current_user( $admin[0]->ID );
foreach ( $ids as $name => $id ) {
	$before = get_post( $id )->post_content;
	$req    = new WP_REST_Request( 'POST', '/wp/v2/posts/' . $id );
	$req->set_param( 'content', $before );
	$res = rest_do_request( $req );
	if ( $res->is_error() ) {
		xs_report( "  $name (REST)", false, 'REST ERROR ' . $res->as_error()->get_error_code() );
		continue;
	}
	clean_post_cache( $id );
	$after = get_post( $id )->post_content;
	xs_report( "  $name (REST re-save)", $after === $before, $after === $before ? '' : '[' . strlen( $before ) . '->' . strlen( $after ) . ' bytes]' );
}
echo "\n";

// ---------- Controls ----------
echo "== CONTROLS\n";
$cid       = $ids['ASCII'];
$ctl_before = get_post( $cid )->post_content;
wp_update_post( array( 'ID' => $cid, 'post_content' => $ctl_before . '<!-- wp:paragraph --><p>edited</p><!-- /wp:paragraph -->' ) );
clean_post_cache( $cid );
$ctl_after = get_post( $cid )->post_content;
echo "  POSITIVE control (deliberate edit MUST differ): " . ( $ctl_after !== $ctl_before ? 'PASS (differs)' : 'FAIL (no change detected - test is blind)' ) . "\n";

$nid        = $ids['nested/attrs'];
$neg_before = get_post( $nid )->post_content;
wp_update_post( array( 'ID' => $nid, 'post_content' => $neg_before ) );
clean_post_cache( $nid );
$neg_after = get_post( $nid )->post_content;
echo "  NEGATIVE control (untouched MUST be identical): " . ( $neg_after === $neg_before ? 'PASS (identical)' : 'FAIL (mutated)' ) . "\n";

// ---------- Cleanup ----------
foreach ( $ids as $id ) {
	wp_delete_post( $id, true );
}
echo "\ncleanup: " . count( $ids ) . " fixture posts force-deleted\n";
