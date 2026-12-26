// The browser half of plugin-beta-site.sh.
//   visit <url> <focus.json> <out.json> <seed.json>   load every screen, record problems
//   compare <dir> <slug>                              print what the upgrade made worse
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

const [ mode, ...args ] = process.argv.slice( 2 );
const json = ( f ) => JSON.parse( readFileSync( f, 'utf8' ) );

if ( mode === 'compare' ) {
	const [ dir, slug ] = args;
	const before = json( join( dir, 'before.json' ) );
	const after = json( join( dir, 'after.json' ) );
	const lines = ( f ) => readFileSync( join( dir, f ), 'utf8' ).split( '\n' ).filter( Boolean );
	const worse = [];
	for ( const [ page, a ] of Object.entries( after.pages ) ) {
		const b = before.pages[ page ] ?? { status: 0, errors: [] };
		if ( a.status >= 400 && b.status < 400 ) {
			worse.push( `\`${ page }\` now returns ${ a.status }` );
		}
		for ( const e of a.errors.filter( ( x ) => ! b.errors.includes( x ) ) ) {
			worse.push( `\`${ page }\`: ${ e }` );
		}
	}
	for ( const page of Object.keys( before.pages ).filter( ( p ) => ! after.pages[ p ] ) ) {
		worse.push( `\`${ page }\` is no longer in the admin menu` );
	}
	for ( const name of after.invalid.filter( ( n ) => ! before.invalid.includes( n ) ) ) {
		worse.push( `Block \`${ name }\` saved on ${ before.version } is invalid when reopened` );
	}
	const old = new Set( lines( 'before.log' ).map( ( l ) => l.replace( / on line \d+/, '' ) ) );
	const notices = lines( 'after.log' ).filter( ( l ) => ! old.has( l.replace( / on line \d+/, '' ) ) );
	// WordPress's own notices name a core file, so keep them all and say which ones name this code.
	for ( const n of notices ) {
		worse.push( `${ n.includes( `/${ slug }/` ) ? 'From this code' : 'New notice' }: ${ n.slice( 0, 300 ) }` );
	}
	const seen = `Loaded ${ Object.keys( after.pages ).length } screens and reopened ${ after.blocks.length } blocks before and after the upgrade.`;
	console.log( `## Upgrade test\n\n${ seen }\n` );
	if ( after.skipped.length ) {
		console.log( `Not tested, because the editor doesn't offer them in a post: ${ after.skipped.map( ( n ) => `\`${ n }\`` ).join( ', ' ) }.\n` );
	}
	console.log( worse.length ? `**${ worse.length } things got worse:**\n\n${ [ ...new Set( worse ) ].map( ( x ) => `- ${ x.replace( /\n/g, ' ' ) }` ).join( '\n' ) }` : 'Nothing got worse.' );
	process.exit( worse.length ? 4 : 0 );
}

const [ url, focusFile, outFile, seedFile ] = args;
const require = createRequire( join( process.cwd(), 'x.js' ) );
const { chromium } = require( process.env.WP_AUDIT_PLAYWRIGHT || 'playwright' );
const hits = Object.values( json( focusFile ).extensions ).flatMap( ( e ) => e.hits );
const wanted = [ ...new Set( hits.filter( ( h ) => h.type === 'block' ).map( ( h ) => h.name ) ) ];

const browser = await chromium.launch( { channel: process.env.WP_AUDIT_BROWSER_CHANNEL || undefined } );
const page = await ( await browser.newContext( { baseURL: url } ) ).newPage();
let errors = [];
page.on( 'pageerror', ( e ) => errors.push( `script error: ${ e.message.split( '\n' )[ 0 ] }` ) );
page.on( 'console', ( m ) => {
	// Without the internet, embeds and avatars fail on both sides. Script errors are the signal.
	if ( m.type() === 'error' && ! /Failed to load resource|net::ERR/.test( m.text() ) ) {
		errors.push( `console: ${ m.text().split( '\n' )[ 0 ].slice( 0, 200 ) }` );
	}
} );
const out = { version: '', pages: {}, invalid: [], blocks: [], skipped: [] };
async function visit( path ) {
	errors = [];
	const res = await page.goto( path, { waitUntil: 'load', timeout: 30000 } );
	await page.waitForTimeout( 500 );
	if ( await page.getByText( 'There has been a critical error on this website' ).count() ) {
		errors.push( 'critical error message' );
	}
	out.pages[ path.replace( /post=\d+/, 'post=N' ) ] = { status: res?.status() ?? 0, errors: [ ...new Set( errors ) ] };
}
await page.goto( '/wp-login.php' );
await page.fill( '#user_login', 'admin' );
await page.fill( '#user_pass', process.env.WP_AUDIT_PASS );
await Promise.all( [ page.waitForURL( /wp-admin/ ), page.click( '#wp-submit' ) ] );

const editorReady = () => page.waitForFunction( () => window.wp?.data?.select( 'core/block-editor' ) && window.wp.blocks.getBlockTypes().length > 20 && window.wp.data.select( 'core/editor' ).getCurrentPostId(), null, { timeout: 25000 } );
if ( ! existsSync( seedFile ) ) {
	await page.goto( '/wp-admin/post-new.php' );
	await editorReady();
	const seed = await page.evaluate( async ( names ) => {
		const { blocks, data } = window.wp;
		const own = blocks.getBlockTypes().filter( ( b ) => ! b.name.startsWith( 'core/' ) && ! b.parent && ! b.ancestor && b.supports?.inserter !== false ).map( ( b ) => b.name );
		const list = [];
		const skipped = [];
		for ( const name of [ ...names, ...own ] ) {
			const type = blocks.getBlockType( name );
			if ( ! type || type.parent || type.ancestor || type.supports?.inserter === false || name === 'core/block' ) {
				skipped.push( name );
				continue;
			}
			const ex = type.example ?? {};
			const inner = ( ex.innerBlocks ?? [] ).map( function make( b ) {
				return blocks.createBlock( b.name, b.attributes, ( b.innerBlocks ?? [] ).map( make ) );
			} );
			list.push( blocks.createBlock( name, ex.attributes ?? {}, inner ) );
		}
		data.dispatch( 'core/block-editor' ).resetBlocks( list );
		data.dispatch( 'core/editor' ).editPost( { title: 'Beta check', status: 'publish' } );
		await data.dispatch( 'core/editor' ).savePost();
		const ed = data.select( 'core/editor' );
		return { id: ed.getCurrentPostId(), saved: ed.didPostSaveRequestSucceed(), link: ed.getPermalink(), blocks: list.map( ( b ) => b.name ), skipped };
	}, wanted );
	if ( ! seed.saved ) {
		console.error( 'plugin-beta-browser: the seed post did not save, so there is nothing to compare' );
		process.exit( 1 );
	}
	writeFileSync( seedFile, JSON.stringify( seed ) );
}
const seed = json( seedFile );
out.blocks = seed.blocks;
out.skipped = seed.skipped;

await visit( '/wp-admin/index.php' );
const screens = await page.$$eval( '#adminmenu a[href*="page="]', ( as ) => [ ...new Set( as.map( ( a ) => a.href ) ) ] );
for ( const s of screens ) {
	const u = new URL( s );
	await visit( u.pathname + u.search );
}
for ( const p of [ '/', new URL( seed.link ).pathname, '/feed/', '/wp-admin/plugins.php', '/wp-admin/edit.php' ] ) {
	await visit( p );
}
errors = [];
await page.goto( `/wp-admin/post.php?post=${ seed.id }&action=edit` );
await editorReady();
await page.waitForTimeout( 3000 );
const state = await page.evaluate( () => {
	const bad = [];
	( function walk( list ) {
		for ( const b of list ) {
			if ( ! b.isValid || b.name === 'core/missing' ) {
				bad.push( b.name === 'core/missing' ? b.attributes.originalName : b.name );
			}
			walk( b.innerBlocks );
		}
	} )( window.wp.data.select( 'core/block-editor' ).getBlocks() );
	return { bad: [ ...new Set( bad ) ], count: window.wp.data.select( 'core/block-editor' ).getBlockCount() };
} );
if ( seed.blocks.length && ! state.count ) {
	errors.push( 'the saved post opened empty' );
}
out.invalid = state.bad;
out.pages[ 'block editor' ] = { status: 200, errors: [ ...new Set( errors ) ] };
out.version = outFile.endsWith( 'before.json' ) ? json( focusFile ).from : json( focusFile ).to;
writeFileSync( outFile, JSON.stringify( out, null, 2 ) );
await browser.close();
