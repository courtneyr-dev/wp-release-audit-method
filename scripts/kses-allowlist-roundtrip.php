<?php
/**
 * Which inline CSS values survive wp_kses_post()? Run on a throwaway site with
 * `wp eval-file scripts/kses-allowlist-roundtrip.php`, on the previous stable and on the build
 * under test, then compare. A property can be allowed while its usual value is still dropped.
 */
echo "== build " . get_bloginfo('version') . " | PHP " . PHP_VERSION . "\n\n";
echo "== does the canonical value survive wp_kses_post()?\n";
$cases = array(
  'transform: rotate(45deg)'          => 'non-SVG, extremely common',
  'transform: translate(10px, 20px)'  => 'non-SVG',
  'transform: scale(2)'               => 'non-SVG',
  'transform: none'                   => 'CONTROL: function-free value',
  'transform-origin: 50% 50%'         => 'CONTROL: function-free',
  'clip-path: url(#c)'                => 'SVG canonical form',
  'clip-path: inset(10px)'            => 'CSS shape function',
  'mask: url(#m)'                     => 'SVG canonical form',
  'fill: url(#grad1)'                 => 'SVG paint server',
  'fill: #ff0000'                     => 'CONTROL: function-free fill',
  'stroke-width: 2'                   => 'CONTROL: function-free',
  'color: rgb(1 2 3)'                 => 'modern color function',
  'color: var(--wp--preset--color--primary)' => 'CONTROL: var() is on the strip list',
  'width: clamp(1rem, 2vw, 3rem)'     => 'CONTROL: clamp() is on the strip list',
);
$dropped = 0; $kept = 0;
foreach ($cases as $decl => $note) {
  $in  = '<p style="' . $decl . '">x</p>';
  $out = wp_kses_post($in);
  $survives = (false !== strpos($out, explode(':', $decl)[0]));
  printf("  %-42s %s   (%s)\n", $decl, $survives ? 'KEEP' : 'DROP', $note);
  $survives ? $kept++ : $dropped++;
}
echo "\n  kept: $kept  dropped: $dropped\n\n";
echo "== is the property in this build's allowlist?\n";
// Core passes its list through the filter, so read it there. Applying the filter to an empty array
// returns only what plugins add, and every core property looks missing.
$allowed = array();
$capture = function ($list) use (&$allowed) { $allowed = $list; return $list; };
add_filter('safe_style_css', $capture, PHP_INT_MAX);
safecss_filter_attr('color: red');
remove_filter('safe_style_css', $capture, PHP_INT_MAX);
foreach (array('color','transform','transform-origin','clip-path','mask','fill','stroke','marker-start','not-a-property') as $p) {
  printf("  %-16s in allowlist: %s\n", $p, in_array($p, $allowed, true) ? 'YES' : 'no');
}
echo "\n== idempotence control (loss must happen once, not repeatedly)\n";
$x = '<p style="color:#111;transform:rotate(3deg);font-size:14px">m</p>';
$a = wp_kses_post($x); $b = wp_kses_post($a);
echo "  first pass : $a\n  second pass: $b\n  idempotent : " . ($a === $b ? 'YES' : 'NO') . "\n";
