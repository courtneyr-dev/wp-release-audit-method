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
