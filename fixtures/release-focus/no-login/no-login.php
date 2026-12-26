<?php
/**
 * Plugin Name: No Login
 * Description: Test fixture. Empties the password box as the form is sent, so the upgrade test can't sign in and has to say why.
 */
add_action(
	'login_footer',
	function () {
		echo '<script>document.getElementById( "wp-submit" ).addEventListener( "click", () => { document.getElementById( "user_pass" ).value = ""; } );</script>';
	}
);
