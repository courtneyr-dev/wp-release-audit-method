<?php
/**
 * Work out what a WordPress build changed, and which of those changes a plugin or theme touches.
 *
 * This automates steps 2 and 3 of plugin-theme-authors/release-diff-method.md. The change list
 * comes from the two packages, not from dev notes, so it exists the hour Beta 1 is packaged and
 * includes changes nobody wrote a note about. Read the dev notes as well: they say WHY.
 *
 *   php scripts/release-focus.php <old-core> <new-core> [--format=markdown|json] [<extension-dir>...]
 *
 * scripts/release-focus.sh downloads the two builds and calls this.
 *
 * Every file is tokenized or read as text. Nothing from core or from an extension is executed.
 *
 * Exit: 0  no extension touches a changed surface (or no extension was given)
 *       4  at least one extension has tests to run
 *       1  error
 */

const HOOK_CALLS   = [ 'do_action' => 0, 'apply_filters' => 0, 'do_action_ref_array' => 1, 'apply_filters_ref_array' => 1, 'do_action_deprecated' => 2, 'apply_filters_deprecated' => 2 ];
const HOOK_LISTENS = [ 'add_action', 'add_filter', 'remove_action', 'remove_filter', 'has_action', 'has_filter', 'did_action', 'doing_action', 'doing_filter' ];
const ASSET_CALLS  = [ 'wp_enqueue_script', 'wp_register_script', 'wp_enqueue_style', 'wp_register_style' ];
const SKIP_DIRS    = [ 'vendor', 'node_modules', 'tests', 'test', 'docs', '.git', 'storybook-static', 'coverage' ];

function fail( string $why ): never {
	fwrite( STDERR, "release-focus: $why\n" );
	exit( 1 );
}

/** Tokens that carry meaning: no whitespace, comments or docblocks. */
function tokens( string $code ): array {
	return array_values( array_filter( PhpToken::tokenize( $code ), fn( $t ) => ! $t->isIgnorable() ) );
}

function text( array $toks ): string {
	return implode( ' ', array_map( fn( $t ) => $t->text, $toks ) );
}

/** Core rewrites "$this->x()" as "static::x()" in bulk. Same method, same result: hash them alike. */
function body_hash( array $body ): string {
	return md5( preg_replace( '/(\$this ->|self ::|static ::) (?=\w+ \()/', '', text( $body ) ) );
}

/** Index of the bracket closing the one at $i. */
function closing( array $t, int $i ): int {
	$depth = 0;
	for ( $n = count( $t ); $i < $n; $i++ ) {
		if ( in_array( $t[ $i ]->text, [ '(', '[', '{', '${', '#[' ], true ) ) {
			++$depth;
		} elseif ( in_array( $t[ $i ]->text, [ ')', ']', '}' ], true ) && 0 === --$depth ) {
			return $i;
		}
	}
	return $n - 1;
}

/** Split the tokens between an opening bracket at $i and its close on top-level commas. */
function arguments( array $t, int $i ): array {
	$end  = closing( $t, $i );
	$args = [];
	$cur  = [];
	for ( $j = $i + 1; $j < $end; $j++ ) {
		if ( ',' === $t[ $j ]->text ) {
			$args[] = $cur;
			$cur    = [];
			continue;
		}
		if ( in_array( $t[ $j ]->text, [ '(', '[', '{', '${', '#[' ], true ) ) {
			$stop = closing( $t, $j );
			array_push( $cur, ...array_slice( $t, $j, $stop - $j + 1 ) );
			$j = $stop;
			continue;
		}
		$cur[] = $t[ $j ];
	}
	if ( $cur ) {
		$args[] = $cur;
	}
	return $args;
}

/** A string expression as a name, with every variable part turned into "*". */
function name_of( array $arg ): string {
	$out = '';
	foreach ( $arg as $tok ) {
		if ( $tok->is( T_CONSTANT_ENCAPSED_STRING ) ) {
			$out .= substr( $tok->text, 1, -1 );
		} elseif ( $tok->is( T_ENCAPSED_AND_WHITESPACE ) ) {
			$out .= $tok->text;
		} elseif ( ! in_array( $tok->text, [ '.', '"', '{', '}', '${' ], true ) ) {
			$out .= '*';
		}
	}
	return preg_replace( '/\*+/', '*', $out );
}

/** Element count of a literal array expression, or null when it isn't one. */
function array_size( array $arg ): ?int {
	foreach ( $arg as $i => $tok ) {
		if ( in_array( $tok->text, [ '[', '(' ], true ) ) {
			return count( arguments( $arg, $i ) );
		}
	}
	return null;
}

function files( string $dir, string $ext, array $skip = [] ): array {
	$walk = new RecursiveIteratorIterator(
		new RecursiveCallbackFilterIterator(
			new RecursiveDirectoryIterator( $dir, FilesystemIterator::SKIP_DOTS ),
			fn( $f ) => ! ( $f->isDir() && ( $f->isLink() || in_array( $f->getFilename(), $skip, true ) ) )
		)
	);
	$out  = [];
	foreach ( $walk as $f ) {
		if ( preg_match( "/\\.($ext)$/", $f->getFilename() ) ) {
			$out[] = $f->getPathname();
		}
	}
	sort( $out );
	return $out;
}

/**
 * Functions, methods and constants declared in a file, each with parameters and a body hash.
 * $visit runs for every token outside declarations' headers, with the enclosing name.
 */
function declarations( array $t, ?callable $visit = null ): array {
	$out   = [];
	$class = [];
	$fn    = [];
	$depth = 0;
	for ( $i = 0, $n = count( $t ); $i < $n; $i++ ) {
		$tok = $t[ $i ];
		if ( in_array( $tok->text, [ '{', '${' ], true ) ) {
			++$depth;
		} elseif ( '}' === $tok->text ) {
			--$depth;
			if ( $class && end( $class )[1] === $depth ) {
				array_pop( $class );
			}
			if ( $fn && end( $fn )[1] === $depth ) {
				array_pop( $fn );
			}
		}
		$prev = $t[ $i - 1 ] ?? null;
		$next = $t[ $i + 1 ] ?? null;
		if ( $tok->is( [ T_CLASS, T_INTERFACE, T_TRAIT, T_ENUM ] ) && $next?->is( T_STRING ) && ! $prev?->is( T_DOUBLE_COLON ) ) {
			$parent = '';
			for ( $j = $i + 2; $j < $n && '{' !== $t[ $j ]->text; $j++ ) {
				if ( $t[ $j ]->is( T_EXTENDS ) ) {
					$parent = ltrim( $t[ $j + 1 ]->text, '\\' );
				}
			}
			$class[]            = [ $next->text, $depth ];
			$out[ $next->text ] = [ 'kind' => 'class', 'parent' => $parent, 'line' => $tok->line ];
			$i                  = $j - 1;
			continue;
		}
		if ( $tok->is( T_CONST ) && $class && ! $fn ) {
			$end  = $i;
			while ( $end < $n && ';' !== $t[ $end ]->text ) {
				$end = in_array( $t[ $end ]->text, [ '(', '[' ], true ) ? closing( $t, $end ) + 1 : $end + 1;
			}
			$body = array_slice( $t, $i + 1, $end - $i - 1 );
			$eq   = array_search( '=', array_map( fn( $x ) => $x->text, $body ), true );
			if ( $eq ) {
				$out[ end( $class )[0] . '::' . $body[ $eq - 1 ]->text ] = [ 'kind' => 'constant', 'hash' => md5( text( $body ) ), 'line' => $tok->line ];
			}
			$i = $end;
			continue;
		}
		if ( $tok->is( T_FUNCTION ) ) {
			$j = $i + 1;
			if ( '&' === ( $t[ $j ]->text ?? '' ) ) {
				++$j;
			}
			// A named declaration. Reserved words are legal method names, so test the shape, not the type.
			if ( '(' !== ( $t[ $j ]->text ?? '' ) && '(' === ( $t[ $j + 1 ]->text ?? '' ) ) {
				$name   = $class ? end( $class )[0] . '::' . $t[ $j ]->text : $t[ $j ]->text;
				$params = [];
				foreach ( arguments( $t, $j + 1 ) as $p ) {
					$s        = text( $p );
					$params[] = [
						'name'     => preg_match( '/\$\w+/', $s, $m ) ? $m[0] : $s,
						'default'  => str_contains( $s, '=' ) ? trim( explode( '=', $s, 2 )[1] ) : null,
						'variadic' => str_contains( $s, '...' ),
						'text'     => trim( explode( '=', $s, 2 )[0] ),
					];
				}
				$k = closing( $t, $j + 1 ) + 1;
				while ( $k < $n && ! in_array( $t[ $k ]->text, [ '{', ';' ], true ) ) {
					++$k;
				}
				$body = ( $t[ $k ]->text ?? ';' ) === '{' ? array_slice( $t, $k, closing( $t, $k ) - $k + 1 ) : [];
				$private = false;
				for ( $b = $i - 1; $b >= 0 && $t[ $b ]->is( [ T_PUBLIC, T_PROTECTED, T_PRIVATE, T_STATIC, T_FINAL, T_ABSTRACT ] ); $b-- ) {
					$private = $private || $t[ $b ]->is( T_PRIVATE );
				}
				$out[ $name ] = [ 'kind' => $class ? 'method' : 'function', 'params' => $params, 'hash' => body_hash( $body ), 'private' => $private, 'line' => $tok->line ];
				if ( $body ) {
					$fn[] = [ $name, $depth ];
				}
				$i = $k - 1;
				continue;
			}
		}
		if ( $visit ) {
			$visit( $t, $i, $fn ? end( $fn )[0] : '', $class ? end( $class )[0] : '' );
		}
	}
	return $out;
}

/** "wp-includes/html-api/x.php" → "html-api"; "wp-includes/post.php" → "post". */
function area( string $file ): string {
	$p = explode( '/', $file );
	if ( 'wp-admin' === $p[0] ) {
		return 'admin screens';
	}
	if ( 'rest-api' === ( $p[1] ?? '' ) ) {
		return 'REST API';
	}
	if ( count( $p ) > 2 ) {
		return $p[1];
	}
	return preg_replace( '/^class-(wp-)?|\.php$/', '', $p[1] ?? $file );
}

// ── What a core build contains ───────────────────────────────────────────────
function core_surface( string $root ): array {
	$root = is_dir( "$root/wordpress/wp-includes" ) ? "$root/wordpress" : rtrim( $root, '/' );
	if ( ! is_file( "$root/wp-includes/version.php" ) ) {
		fail( "$root is not a WordPress build (no wp-includes/version.php)" );
	}
	$s = [ 'code' => [], 'hook' => [], 'block' => [], 'package' => [], 'route' => [], 'handle' => [], 'option' => [] ];
	$v = file_get_contents( "$root/wp-includes/version.php" );
	$s['version']    = preg_match( '/\$wp_version\s*=\s*\'([^\']+)/', $v, $m ) ? $m[1] : 'unknown';
	$s['db_version'] = preg_match( '/\$wp_db_version\s*=\s*(\d+)/', $v, $m ) ? $m[1] : '0';

	foreach ( [ 'wp-includes', 'wp-admin' ] as $top ) {
		if ( ! is_dir( "$root/$top" ) ) {
			continue;
		}
		foreach ( files( "$root/$top", 'php' ) as $path ) {
			$file       = substr( $path, strlen( $root ) + 1 );
			$deprecated = [];
			$rest       = [];
			$visit      = function ( $t, $i, $fn, $class ) use ( &$s, &$deprecated, &$rest, $file ) {
				$tok = $t[ $i ];
				if ( $tok->is( T_VARIABLE ) && '$this' === $tok->text && $class && '=' === ( $t[ $i + 3 ]->text ?? '' )
					&& in_array( $t[ $i + 2 ]->text, [ 'rest_base', 'namespace' ], true ) && $t[ $i + 4 ]->is( T_CONSTANT_ENCAPSED_STRING ) ) {
					$rest[ $class ][ $t[ $i + 2 ]->text ] = substr( $t[ $i + 4 ]->text, 1, -1 );
				}
				if ( 'populate_options' === $fn && $tok->is( T_CONSTANT_ENCAPSED_STRING ) && '=>' === ( $t[ $i + 1 ]->text ?? '' ) ) {
					$value = '';
					for ( $j = $i + 2; $j < count( $t ) && ! in_array( $t[ $j ]->text, [ ',', ')', ']' ], true ); $j++ ) {
						$value .= $t[ $j ]->text;
						if ( '(' === $t[ $j ]->text || '[' === $t[ $j ]->text ) {
							$end    = closing( $t, $j );
							$value .= text( array_slice( $t, $j + 1, $end - $j ) );
							$j      = $end;
						}
					}
					$s['option'][ substr( $tok->text, 1, -1 ) ] = [ 'value' => $value, 'file' => $file ];
				}
				if ( '(' !== ( $t[ $i + 1 ]->text ?? '' ) || ! $tok->is( T_STRING ) ) {
					return;
				}
				if ( isset( HOOK_CALLS[ $tok->text ] ) ) {
					$a = arguments( $t, $i + 1 );
					if ( ! $a ) {
						return;
					}
					$name = name_of( $a[0] );
					if ( strlen( str_replace( '*', '', $name ) ) < 4 ) {
						return;
					}
					$count = HOOK_CALLS[ $tok->text ] ? ( isset( $a[1] ) ? array_size( $a[1] ) : null ) : count( $a ) - 1;
					$h     = &$s['hook'][ $name ];
					$h   ??= [ 'args' => [], 'deprecated' => true, 'file' => $file ];
					if ( null !== $count ) {
						$h['args'][ $count ] = true;
					}
					$h['deprecated'] = $h['deprecated'] && 2 === HOOK_CALLS[ $tok->text ];
				} elseif ( '_deprecated_function' === $tok->text && $fn ) {
					$a = arguments( $t, $i + 1 );
					if ( isset( $a[1] ) && preg_match( '/__(FUNCTION|METHOD)__/', text( $a[0] ) ) ) {
						$deprecated[ $fn ] = [ name_of( $a[1] ), isset( $a[2] ) ? name_of( $a[2] ) : '' ];
					}
				} elseif ( 'add' === $tok->text && str_ends_with( $file, 'script-loader.php' ) && in_array( $t[ $i - 2 ]->text ?? '', [ '$scripts', '$styles' ], true ) ) {
					$a    = arguments( $t, $i + 1 );
					$name = name_of( $a[0] );
					if ( ! str_contains( $name, '*' ) ) {
						$s['handle'][ $name ] = [ 'hash' => md5( implode( '|', array_map( 'text', array_slice( $a, 1 ) ) ) ), 'file' => $file ];
					}
				}
			};
			foreach ( declarations( tokens( file_get_contents( $path ) ), $visit ) as $name => $d ) {
				$d['file']       = $file;
				$d['deprecated'] = $deprecated[ $name ] ?? null;
				// Compat shims declare the same name more than once. Keep the first.
				$s['code'][ $name ] ??= $d;
			}
			foreach ( $rest as $class => $r ) {
				if ( isset( $r['rest_base'] ) ) {
					$s['route'][ '/' . ( $r['namespace'] ?? 'wp/v2' ) . '/' . $r['rest_base'] ] = $class;
				}
			}
		}
	}
	foreach ( glob( "$root/wp-includes/blocks/*/block.json" ) as $json ) {
		$b = json_decode( file_get_contents( $json ), true );
		if ( isset( $b['name'] ) ) {
			$css = dirname( $json ) . '/style.css';
			$s['block'][ $b['name'] ] = [
				'attributes' => $b['attributes'] ?? [],
				'supports'   => $b['supports'] ?? [],
				'styles'     => is_file( $css ) ? md5_file( $css ) : '',
				'file'       => 'wp-includes/blocks/' . basename( dirname( $json ) ),
			];
		}
	}
	$list = "$root/wp-includes/assets/script-loader-packages.php";
	if ( is_file( $list ) ) {
		preg_match_all( "/'([\\w-]+)(?:\\.min)?\\.js'\\s*=>\\s*array\\((.*?)'version'\\s*=>\\s*'([^']+)'/s", file_get_contents( $list ), $m, PREG_SET_ORDER );
		foreach ( $m as $p ) {
			preg_match_all( "/'([\\w-]+)'(?!\\s*=>)/", $p[2], $deps );
			$s['package'][ $p[1] ] = [ 'deps' => $deps[1], 'version' => $p[3] ];
		}
	}
	foreach ( [ 'code', 'hook' ] as $must ) {
		if ( ! $s[ $must ] ) {
			fail( "found no {$must} entries in $root; refusing to report an empty change list" );
		}
	}
	return $s;
}

// ── What changed between two builds ──────────────────────────────────────────
function change( array &$out, string $type, string $name, string $level, string $what, string $area ): void {
	$out[ $type ][ $name ][] = [ 'level' => $level, 'what' => $what, 'area' => $area ];
}

function params_change( array $old, array $new ): ?array {
	if ( $old === $new ) {
		return null;
	}
	foreach ( $old as $i => $p ) {
		if ( ! isset( $new[ $i ] ) ) {
			return [ 'break', "no longer takes {$p['name']}" ];
		}
		if ( $p['text'] !== $new[ $i ]['text'] && $p['name'] !== $new[ $i ]['name'] ) {
			return [ 'break', 'parameter ' . ( $i + 1 ) . " is now {$new[$i]['name']}, was {$p['name']}" ];
		}
		if ( null !== $p['default'] && null === $new[ $i ]['default'] && ! $new[ $i ]['variadic'] ) {
			return [ 'break', "{$p['name']} is now required" ];
		}
		if ( $p['default'] !== $new[ $i ]['default'] && null !== $p['default'] ) {
			return [ 'differ', "default for {$p['name']} is now {$new[$i]['default']}, was {$p['default']}" ];
		}
	}
	foreach ( array_slice( $new, count( $old ) ) as $p ) {
		if ( null === $p['default'] && ! $p['variadic'] ) {
			return [ 'break', "new required parameter {$p['name']}" ];
		}
	}
	return count( $new ) > count( $old )
		? [ 'differ', 'new optional parameter ' . implode( ', ', array_column( array_slice( $new, count( $old ) ), 'name' ) ) ]
		: [ 'differ', 'parameter types changed' ];
}

function changes( array $a, array $b ): array {
	$out = [ 'code' => [], 'hook' => [], 'block' => [], 'package' => [], 'handle' => [], 'option' => [], 'db' => [] ];
	foreach ( $a['code'] as $n => $old ) {
		if ( ! empty( $old['private'] ) ) {
			continue;
		}
		$area = area( $old['file'] );
		$new  = $b['code'][ $n ] ?? null;
		if ( ! $new ) {
			change( $out, 'code', $n, 'break', "{$old['kind']} removed", $area );
			continue;
		}
		if ( $new['deprecated'] && ! $old['deprecated'] ) {
			change( $out, 'code', $n, 'break', 'deprecated' . ( $new['deprecated'][1] ? ", use {$new['deprecated'][1]}" : '' ), $area );
			continue;
		}
		$p = isset( $old['params'], $new['params'] ) ? params_change( $old['params'], $new['params'] ) : null;
		if ( $p ) {
			change( $out, 'code', $n, $p[0], $p[1], $area );
		}
		if ( ( $old['hash'] ?? '' ) !== ( $new['hash'] ?? '' ) && ! ( $p && 'break' === $p[0] ) ) {
			change( $out, 'code', $n, 'differ', 'constant' === $old['kind'] ? 'value changed' : 'code inside changed', $area );
		}
	}
	foreach ( $b['code'] as $n => $new ) {
		if ( ! isset( $a['code'][ $n ] ) && empty( $new['private'] ) ) {
			change( $out, 'code', $n, 'new', "new {$new['kind']}", area( $new['file'] ) );
		}
	}
	foreach ( $a['hook'] as $n => $old ) {
		$area = area( $old['file'] );
		$new  = $b['hook'][ $n ] ?? null;
		if ( ! $new ) {
			change( $out, 'hook', $n, 'break', 'hook removed', $area );
		} elseif ( $new['deprecated'] && ! $old['deprecated'] ) {
			change( $out, 'hook', $n, 'break', 'hook deprecated', $area );
		} elseif ( $old['args'] && $new['args'] && $old['args'] !== $new['args'] ) {
			$was = min( array_keys( $old['args'] ) );
			$now = min( array_keys( $new['args'] ) );
			if ( $was !== $now || max( array_keys( $old['args'] ) ) !== max( array_keys( $new['args'] ) ) ) {
				change( $out, 'hook', $n, $now < $was ? 'break' : 'differ', "passes $now arguments, was $was", $area );
			}
		}
	}
	foreach ( array_diff_key( $b['hook'], $a['hook'] ) as $n => $new ) {
		change( $out, 'hook', $n, 'new', 'new hook', area( $new['file'] ) );
	}
	foreach ( $a['block'] as $n => $old ) {
		$new = $b['block'][ $n ] ?? null;
		if ( ! $new ) {
			change( $out, 'block', $n, 'break', 'block removed', 'blocks' );
			continue;
		}
		foreach ( $old['attributes'] as $k => $def ) {
			if ( ! isset( $new['attributes'][ $k ] ) ) {
				change( $out, 'block', $n, 'break', "attribute $k removed", 'blocks' );
			} elseif ( $def !== $new['attributes'][ $k ] ) {
				change( $out, 'block', $n, 'differ', "attribute $k changed", 'blocks' );
			}
		}
		foreach ( array_diff_key( $new['attributes'], $old['attributes'] ) as $k => $_ ) {
			change( $out, 'block', $n, 'differ', "new attribute $k", 'blocks' );
		}
		if ( $old['supports'] !== $new['supports'] ) {
			$keys = array_filter( array_keys( $old['supports'] + $new['supports'] ), fn( $k ) => ( $old['supports'][ $k ] ?? null ) !== ( $new['supports'][ $k ] ?? null ) );
			change( $out, 'block', $n, 'differ', 'supports changed: ' . implode( ', ', $keys ), 'blocks' );
		}
		if ( $old['styles'] !== $new['styles'] ) {
			change( $out, 'block', $n, 'differ', 'front-end styles changed', 'blocks' );
		}
	}
	foreach ( array_diff_key( $b['block'], $a['block'] ) as $n => $_ ) {
		change( $out, 'block', $n, 'new', 'new block', 'blocks' );
	}
	// A block's PHP lives in functions named after it, so its render changes belong to the block too.
	foreach ( $out['code'] as $fn => $list ) {
		if ( preg_match( '/^render_block_core_(\w+)$/', $fn, $m ) && isset( $a['block'][ 'core/' . strtr( $m[1], '_', '-' ) ] ) ) {
			change( $out, 'block', 'core/' . strtr( $m[1], '_', '-' ), 'differ', 'rendered HTML code changed', 'blocks' );
		}
	}
	foreach ( $a['package'] as $n => $old ) {
		$new = $b['package'][ $n ] ?? null;
		if ( ! $new ) {
			change( $out, 'package', $n, 'break', 'package no longer shipped', 'editor packages' );
		} elseif ( $gone = array_diff( $old['deps'], $new['deps'] ) ) {
			change( $out, 'package', $n, 'differ', 'no longer loads ' . implode( ', ', $gone ), 'editor packages' );
		} elseif ( $old['version'] !== $new['version'] ) {
			change( $out, 'package', $n, 'moved', 'package rebuilt with changes', 'editor packages' );
		}
	}
	foreach ( array_diff_key( $b['package'], $a['package'] ) as $n => $_ ) {
		change( $out, 'package', $n, 'new', 'new package', 'editor packages' );
	}
	foreach ( [ 'handle' => 'hash', 'option' => 'value' ] as $type => $key ) {
		foreach ( $a[ $type ] as $n => $old ) {
			$new = $b[ $type ][ $n ] ?? null;
			if ( ! $new ) {
				change( $out, $type, $n, 'break', "$type removed", $type . 's' );
			} elseif ( $old[ $key ] !== $new[ $key ] ) {
				change( $out, $type, $n, 'differ', 'option' === $type ? 'default value changed' : 'registration changed', $type . 's' );
			}
		}
		foreach ( array_diff_key( $b[ $type ], $a[ $type ] ) as $n => $_ ) {
			change( $out, $type, $n, 'new', "new $type", $type . 's' );
		}
	}
	if ( $a['db_version'] !== $b['db_version'] ) {
		change( $out, 'db', 'database', 'differ', "database version {$a['db_version']} → {$b['db_version']}", 'database' );
	}
	return $out;
}

// ── What an extension touches ────────────────────────────────────────────────
function extension_surface( string $dir ): array {
	if ( ! is_dir( $dir ) ) {
		fail( "$dir is not a directory" );
	}
	$use = [ 'code' => [], 'hook' => [], 'block' => [], 'package' => [], 'handle' => [], 'option' => [], 'route' => [], 'db' => [] ];
	$own = [];
	$add = function ( string $type, string $name, string $where, array $more = [] ) use ( &$use ) {
		$use[ $type ][ $name ]['at'][ $where ] = true;
		foreach ( $more as $k => $v ) {
			$use[ $type ][ $name ][ $k ] = max( $use[ $type ][ $name ][ $k ] ?? $v, $v );
		}
	};
	$n = 0;
	foreach ( files( $dir, 'php|jsx?|tsx?|mjs|html|json', SKIP_DIRS ) as $path ) {
		$file = ltrim( substr( $path, strlen( rtrim( $dir, '/' ) ) ), '/' );
		if ( preg_match( '/\.min\.js$|(package|composer)(-lock)?\.json$|tsconfig/', $file ) ) {
			continue;
		}
		$code     = file_get_contents( $path );
		$is_build = (bool) preg_match( '#(^|/)(build|dist)/#', $file );
		$is_php   = str_ends_with( $file, '.php' );
		if ( $is_build && ! $is_php && ! str_ends_with( $file, 'block.json' ) ) {
			continue;
		}
		++$n;
		foreach ( explode( "\n", $code ) as $ln => $line ) {
			$at = "$file:" . ( $ln + 1 );
			if ( preg_match_all( '~(?<![\w@/-])core/([a-z][a-z0-9-]*)|<!-- wp:([a-z][a-z0-9-]*)(?![\w/-])~', $line, $m, PREG_SET_ORDER ) ) {
				foreach ( $m as $x ) {
					$add( 'block', 'core/' . ( ( $x[2] ?? '' ) ?: $x[1] ), $at );
				}
			}
			if ( preg_match_all( '~/(?:wp|wp-[a-z-]+)/v\d+/[a-z][a-z-]*~', $line, $m ) ) {
				foreach ( $m[0] as $x ) {
					$add( 'route', $x, $at );
				}
			}
			if ( preg_match_all( '~@wordpress/([a-z0-9-]+)~', $line, $m ) && ! $is_php ) {
				foreach ( $m[1] as $x ) {
					$add( 'package', $x, $at );
				}
			}
			if ( ! $is_php && preg_match_all( '~(?<![\w.$])wp\.([a-z][A-Za-z]+)~', $line, $m ) ) {
				foreach ( $m[1] as $x ) {
					$add( 'package', strtolower( preg_replace( '/([A-Z])/', '-$1', $x ) ), $at );
				}
			}
		}
		if ( basename( $file ) === 'theme.json' ) {
			foreach ( [ 'VALID_SETTINGS', 'VALID_STYLES', 'PROPERTIES_METADATA', 'PRESETS_METADATA' ] as $c ) {
				$add( 'code', "WP_Theme_JSON::$c", $file );
			}
		}
		if ( ! $is_php ) {
			continue;
		}
		$t = tokens( $code );
		if ( str_ends_with( $file, '.asset.php' ) ) {
			foreach ( $t as $tok ) {
				if ( $tok->is( T_CONSTANT_ENCAPSED_STRING ) && preg_match( '/^.wp-([a-z0-9-]+).$/', $tok->text, $m ) ) {
					$add( 'package', $m[1], $file );
				}
			}
			continue;
		}
		$visit = function ( $t, $i ) use ( $add, $file ) {
			$tok  = $t[ $i ];
			$at   = "$file:{$tok->line}";
			$prev = $t[ $i - 1 ] ?? null;
			$next = $t[ $i + 1 ]->text ?? '';
			if ( $tok->is( T_VARIABLE ) && '$wpdb' === $tok->text && '->' === $next ) {
				$add( 'db', 'database', $at );
			}
			if ( ! $tok->is( [ T_STRING, T_NAME_FULLY_QUALIFIED ] ) ) {
				return;
			}
			$name = ltrim( $tok->text, '\\' );
			if ( $prev?->is( [ T_OBJECT_OPERATOR, T_NULLSAFE_OBJECT_OPERATOR ] ) ) {
				if ( '(' === $next ) {
					$add( 'code', "->$name", $at );
				}
				return;
			}
			if ( $prev?->is( T_DOUBLE_COLON ) ) {
				$add( 'code', ltrim( $t[ $i - 2 ]->text, '\\' ) . "::$name", $at );
				return;
			}
			if ( '(' !== $next || $prev?->is( T_NEW ) ) {
				$add( 'code', $name, $at );
				return;
			}
			$add( 'code', "$name()", $at );
			if ( in_array( $name, HOOK_LISTENS, true ) ) {
				$a = arguments( $t, $i + 1 );
				if ( $a ) {
					$listens = in_array( $name, [ 'add_action', 'add_filter' ], true );
					$accepts = $listens ? (int) ( isset( $a[3] ) ? text( $a[3] ) : 1 ) : 0;
					$add( 'hook', name_of( $a[0] ), $at, [ 'accepts' => $accepts ] );
				}
			} elseif ( in_array( $name, ASSET_CALLS, true ) ) {
				foreach ( arguments( $t, $i + 1 ) as $k => $arg ) {
					foreach ( 1 === $k ? [] : $arg as $x ) {
						if ( $x->is( T_CONSTANT_ENCAPSED_STRING ) ) {
							$h = substr( $x->text, 1, -1 );
							$add( 'handle', $h, $at );
							if ( str_starts_with( $h, 'wp-' ) ) {
								$add( 'package', substr( $h, 3 ), $at );
							}
						}
					}
				}
			} elseif ( in_array( $name, [ 'get_option', 'update_option', 'add_option', 'delete_option' ], true ) ) {
				$a = arguments( $t, $i + 1 );
				if ( $a ) {
					$add( 'option', name_of( $a[0] ), $at );
				}
			}
		};
		foreach ( declarations( $t, $visit ) as $name => $d ) {
			$own[ $name ] = $d + [ 'at' => "$file:{$d['line']}" ];
			if ( ! empty( $d['parent'] ) ) {
				$add( 'code', $d['parent'], "$file:{$d['line']}" );
			}
		}
	}
	if ( ! $n ) {
		fail( "no source files under $dir" );
	}
	$tests = [];
	foreach ( [ 'tests', 'test' ] as $sub ) {
		foreach ( is_dir( "$dir/$sub" ) ? files( "$dir/$sub", 'php|[jt]sx?|mjs', [ 'node_modules', 'vendor' ] ) : [] as $path ) {
			$tests[ ltrim( substr( $path, strlen( rtrim( $dir, '/' ) ) ), '/' ) ] = file_get_contents( $path );
		}
	}
	return [ 'use' => $use, 'own' => $own, 'files' => $n, 'tests' => $tests ];
}

/** Does a core hook name, which may hold wildcards, cover a name an extension listens to? */
function hook_matches( string $core, string $used ): bool {
	if ( $core === $used ) {
		return true;
	}
	if ( ! str_contains( $core, '*' ) || strlen( str_replace( '*', '', $used ) ) < 4 ) {
		return false;
	}
	$re = '/^' . str_replace( '\*', '.+', preg_quote( $core, '/' ) ) . '$/';
	return (bool) preg_match( $re, $used );
}

/**
 * Test files that name the changed thing itself. Naming it isn't proof the test checks it, so the
 * report calls these "tests that mention it". An empty list is the useful half: nothing does.
 */
function tests_for( array $hit, array $tests ): array {
	$name = preg_replace( '/ \(from .*/', '', $hit['name'] );
	$name = str_contains( $name, '::' ) ? substr( $name, strpos( $name, '::' ) + 2 ) : $name;
	$also = 'block' === $hit['type'] ? 'wp:' . substr( $name, 5 ) : $name;
	$re   = '~(?<![\w-])(' . preg_quote( $name, '~' ) . '|' . preg_quote( $also, '~' ) . ')(?![\w-])~';
	return array_keys( array_filter( $tests, fn( $code ) => (bool) preg_match( $re, $code ) ) );
}

function hits( array $changed, array $ext, array $old, array $new ): array {
	$use = $ext['use'];
	$out = [];
	$hit = function ( string $type, string $name, array $list, array $at, ?string $level = null ) use ( &$out ) {
		foreach ( $list as $c ) {
			if ( 'new' !== $c['level'] ) {
				$out[] = [ 'type' => $type, 'name' => $name, 'level' => $level ?? $c['level'], 'what' => $c['what'], 'area' => $c['area'], 'at' => array_keys( $at ) ];
			}
		}
	};
	$own_names = $ext['own'];
	$classes   = [];
	foreach ( $changed['code'] as $name => $list ) {
		if ( ! str_contains( $name, '::' ) ) {
			$is_class = 'class' === ( $old['code'][ $name ]['kind'] ?? '' );
			$key      = $is_class ? $name : "$name()";
			if ( isset( $use['code'][ $key ] ) && ! isset( $own_names[ $name ] ) ) {
				$hit( $is_class ? 'class' : 'function', $name, $list, $use['code'][ $key ]['at'] );
			}
			continue;
		}
		[ $class, $member ] = explode( '::', $name, 2 );
		if ( isset( $use['code'][ $name ] ) ) {
			$hit( 'method', $name, $list, $use['code'][ $name ]['at'] );
			continue;
		}
		foreach ( $own_names as $mine => $d ) {
			if ( 'class' === $d['kind'] && ( $d['parent'] ?? '' ) === $class && isset( $own_names[ "$mine::$member" ] ) ) {
				$hit( 'overridden method', $name, $list, [ $own_names[ "$mine::$member" ]['at'] => true ] );
				continue 2;
			}
		}
		// The type of $x in $x->method() isn't known, so require the class to be named as well.
		if ( isset( $use['code'][ $class ], $use['code'][ "->$member" ] ) && ! isset( $own_names[ $class ] ) ) {
			$hit( 'method', $name, $list, $use['code'][ "->$member" ]['at'] );
		}
	}
	foreach ( $use['hook'] as $used => $u ) {
		$found = isset( $old['hook'][ $used ] ) ? [ $used ] : array_filter( array_keys( $old['hook'] ), fn( $h ) => hook_matches( (string) $h, $used ) );
		foreach ( $found as $h ) {
			foreach ( $changed['hook'][ $h ] ?? [] as $c ) {
				if ( 'break' === $c['level'] && str_starts_with( $c['what'], 'passes' ) && min( array_keys( $new['hook'][ $h ]['args'] ) ) >= $u['accepts'] ) {
					$c['level'] = 'differ';
				}
				$hit( 'hook', $used === $h ? $h : "$used (from $h)", [ $c ], $u['at'] );
			}
		}
	}
	foreach ( [ 'block', 'package', 'handle', 'option', 'db' ] as $type ) {
		foreach ( array_intersect_key( $changed[ $type ], $use[ $type ] ) as $name => $list ) {
			$hit( $type, $name, $list, $use[ $type ][ $name ]['at'] );
		}
	}
	foreach ( $use['route'] as $route => $u ) {
		$class = $old['route'][ $route ] ?? null;
		if ( ! $class ) {
			continue;
		}
		$methods = array_filter( array_keys( $changed['code'] ), fn( $n ) => str_starts_with( (string) $n, "$class::" ) && 'new' !== $changed['code'][ $n ][0]['level'] );
		if ( $methods ) {
			$short = array_map( fn( $m ) => substr( $m, strlen( $class ) + 2 ), array_slice( $methods, 0, 4 ) );
			$hit( 'REST route', $route, [ [ 'level' => 'differ', 'what' => 'code behind it changed: ' . implode( ', ', $short ), 'area' => 'REST API' ] ], $u['at'] );
		}
	}
	$rank   = [ 'break' => 0, 'differ' => 1, 'moved' => 2 ];
	$merged = [];
	foreach ( $out as $h ) {
		$m = &$merged[ $h['type'] . ' ' . $h['name'] ];
		if ( $m ) {
			$m['what'] .= in_array( $h['what'], explode( '; ', $m['what'] ), true ) ? '' : "; {$h['what']}";
			$m['level'] = $rank[ $h['level'] ] < $rank[ $m['level'] ] ? $h['level'] : $m['level'];
		} else {
			$m = $h;
		}
		unset( $m );
	}
	$out = array_values( $merged );
	foreach ( $out as &$h ) {
		$h['tests'] = tests_for( $h, $ext['tests'] );
	}
	unset( $h );
	usort( $out, fn( $x, $y ) => [ $rank[ $x['level'] ], $x['area'], $x['name'] ] <=> [ $rank[ $y['level'] ], $y['area'], $y['name'] ] );
	return $out;
}

/** The release's own focus areas, busiest first. A removal outweighs an edit. */
function areas( array $changed ): array {
	$out = [];
	foreach ( $changed as $list ) {
		foreach ( $list as $name => $cs ) {
			$c = $cs[0];
			$a = &$out[ $c['area'] ];
			$a ??= [ 'area' => $c['area'], 'break' => 0, 'differ' => 0, 'moved' => 0, 'new' => 0, 'examples' => [] ];
			$levels = array_column( $cs, 'level' );
			$level  = in_array( 'break', $levels, true ) ? 'break' : $c['level'];
			++$a[ $level ];
			if ( in_array( $level, [ 'break', 'new' ], true ) && count( $a['examples'] ) < 3 && ! str_contains( (string) $name, '::' ) ) {
				$a['examples'][] = (string) $name;
			}
			unset( $a );
		}
	}
	usort( $out, fn( $x, $y ) => ( 5 * $y['break'] + 2 * $y['new'] + $y['differ'] ) <=> ( 5 * $x['break'] + 2 * $x['new'] + $x['differ'] ) );
	return $out;
}

// ── Main ─────────────────────────────────────────────────────────────────────
ini_set( 'memory_limit', '1G' );
$format = 'markdown';
$paths  = [];
foreach ( array_slice( $argv, 1 ) as $arg ) {
	if ( str_starts_with( $arg, '--format=' ) ) {
		$format = substr( $arg, 9 );
	} elseif ( str_starts_with( $arg, '--' ) ) {
		fail( "unknown option $arg" );
	} else {
		$paths[] = $arg;
	}
}
if ( count( $paths ) < 2 || ! in_array( $format, [ 'markdown', 'json' ], true ) ) {
	fail( 'usage: release-focus.php <old-core> <new-core> [--format=markdown|json] [<extension-dir>...]' );
}
$old     = core_surface( $paths[0] );
$new     = core_surface( $paths[1] );
$changed = changes( $old, $new );
$report  = [ 'from' => $old['version'], 'to' => $new['version'], 'areas' => areas( $changed ), 'extensions' => [] ];
$exit    = 0;
foreach ( array_slice( $paths, 2 ) as $dir ) {
	$ext  = extension_surface( $dir );
	$hits = hits( $changed, $ext, $old, $new );
	$report['extensions'][ basename( realpath( $dir ) ) ] = [ 'files' => $ext['files'], 'tests' => count( $ext['tests'] ), 'hits' => $hits ];
	$exit = $hits ? 4 : $exit;
}
if ( 'json' === $format ) {
	echo json_encode( $report, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE ), "\n";
	exit( $exit );
}

echo "# Test focus: WordPress {$report['from']} → {$report['to']}\n\n";
echo "## Where this release changed most\n\n";
echo "| Area | Could break | Works differently | New | Includes |\n|---|--:|--:|--:|---|\n";
foreach ( array_slice( $report['areas'], 0, 20 ) as $a ) {
	echo "| {$a['area']} | {$a['break']} | " . ( $a['differ'] + $a['moved'] ) . " | {$a['new']} | " . implode( ', ', array_map( fn( $e ) => "`$e`", $a['examples'] ) ) . " |\n";
}
$label = [ 'break' => 'Test first: could break', 'differ' => 'Test next: works differently', 'moved' => 'Smoke test: editor package rebuilt' ];
foreach ( $report['extensions'] as $name => $e ) {
	echo "\n## $name\n\n";
	if ( ! $e['hits'] ) {
		echo "Read {$e['files']} files. None of them name anything this release changed. Run the smoke tests.\n";
		continue;
	}
	$must = array_filter( $e['hits'], fn( $h ) => 'moved' !== $h['level'] );
	$gaps = array_filter( $must, fn( $h ) => ! $h['tests'] );
	echo count( $must ), ' changed things this code uses. No test file mentions ', count( $gaps ), " of them.\n\n";
	foreach ( $label as $level => $title ) {
		$rows = array_filter( $e['hits'], fn( $h ) => $h['level'] === $level );
		if ( ! $rows ) {
			continue;
		}
		echo "### $title (" . count( $rows ) . ")\n\n";
		if ( 'moved' === $level ) {
			echo implode( ', ', array_map( fn( $h ) => "`{$h['name']}`", $rows ) ), "\n\n";
			continue;
		}
		echo "| What | Change | Used at | Tests that mention it |\n|---|---|---|---|\n";
		foreach ( $rows as $h ) {
			$more = count( $h['at'] ) - 2;
			echo "| {$h['type']} `{$h['name']}` | " . str_replace( '|', '\|', $h['what'] ) . ' | ' . implode( ', ', array_map( fn( $w ) => "`$w`", array_slice( $h['at'], 0, 2 ) ) ) . ( $more > 0 ? " and $more more" : '' ) . ' | ' . ( $h['tests'] ? count( $h['tests'] ) . ' (`' . $h['tests'][0] . '`)' : '**none**' ) . " |\n";
		}
		echo "\n";
	}
}
exit( $exit );
