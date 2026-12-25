<?php
namespace JukeBox\Api;

/**
 * Starts to play a single song in a new playlist.
 */
include('../common.php');

/*
* debug? Conf file line:
* DEBUG_WebApp_API="TRUE"
*/
$debugLoggingConf = @parse_ini_file("../../../settings/debugLogging.conf");
if (!empty($debugLoggingConf['DEBUG_WebApp_API']) && $debugLoggingConf['DEBUG_WebApp_API'] == "TRUE") {
    file_put_contents("../../../logs/debug.log", "\n# WebApp API # " . __FILE__, FILE_APPEND | LOCK_EX);
    file_put_contents("../../../logs/debug.log", "\n  # \$_SERVER['REQUEST_METHOD']: " . $_SERVER['REQUEST_METHOD'], FILE_APPEND | LOCK_EX);
}

if ($_SERVER['REQUEST_METHOD'] !== 'PUT') {
    http_response_code(405);
    header('Allow: PUT');
    exit;
}

$raw = file_get_contents('php://input');
$resolved = validateAudioFile($raw);
if ($resolved === false) {
    http_response_code(400);
    echo "Invalid file value";
    exit;
}

if (!empty($debugLoggingConf['DEBUG_WebApp_API']) && $debugLoggingConf['DEBUG_WebApp_API'] == "TRUE") {
    file_put_contents("../../../logs/debug.log", "\n  # \$file: " . $resolved, FILE_APPEND | LOCK_EX);
}

$fileSafe = escapeShellArgUtf8($resolved);
// This script always returns with returncode 1, so we cannot check that the returncode is 0
execScriptWithoutCheck("playout_controls.sh -c=playsinglefile -v={$fileSafe}");
?>
