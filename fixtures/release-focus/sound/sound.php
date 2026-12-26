<?php
/**
 * Plugin Name: Sound
 * Description: Control for the upgrade test. Works the same on 7.1.5 and 7.2-beta1.
 * Version: 1.0.0
 */
add_action(
	'admin_menu',
	function () {
		add_menu_page(
			'Sound',
			'Sound',
			'manage_options',
			'sound',
			function () {
				echo '<div class="wrap"><h1>Sound</h1></div>';
			}
		);
	}
);

// WordPress moves focus to the username box 200 ms into the login page. This makes it land at the worst
// moment every time: just before a password is typed in. A sound plugin still has to get tested.
add_action(
	'login_footer',
	function () {
		echo '<script>document.getElementById( "user_pass" ).addEventListener( "focus", () => setTimeout( () => document.getElementById( "user_login" ).select() ), { once: true } );</script>';
	}
);
