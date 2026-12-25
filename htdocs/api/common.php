<?php
namespace JukeBox\Api;

function execAndEcho($command) {
    $output = execScript($command);
    $result = implode('\n', $output); 
    echo $result;
    if($debugLoggingConf['DEBUG_WebApp_API'] == "TRUE") {
        file_put_contents("../../logs/debug.log", "\n  # function execAndEcho: " . $result , FILE_APPEND | LOCK_EX);
    }
}

function execScript($command) {
    $absoluteCommand = realpath(dirname(__FILE__) .'/../../scripts') ."/{$command}";
    return execSuccessfully($absoluteCommand);
}

function execScriptWithoutCheck($command) {
    global $debugLoggingConf;
    if($debugLoggingConf['DEBUG_WebApp_API'] == "TRUE") {
        file_put_contents("../../logs/debug.log", "\n  # function execScriptWithoutCheck: " . $command , FILE_APPEND | LOCK_EX);
    }
    $absoluteCommand = realpath(dirname(__FILE__) .'/../../scripts') ."/{$command}";
    exec("sudo ".$absoluteCommand);
}

function execSuccessfully($command) {    
    global $debugLoggingConf;
    if($debugLoggingConf['DEBUG_WebApp_API'] == "TRUE") {
        file_put_contents("../../logs/debug.log", "\n  # function execSuccessfully: " . $command , FILE_APPEND | LOCK_EX);
    }

    exec("sudo ".$command, $output, $rc);
    if ($rc != 0) {
        $formattedOutput = implode('\n', $output);
        echo "Execution failed\nCommand: {$command}\nOutput: {$formattedOutput}\nRC: .${rc}";
        http_response_code(500);
        exit();
    }  
    return $output;
}

/**
 * Validates that $file is a real regular file inside Audio_Folders_Path.
 * Accepts either an absolute path inside Audio_Folders_Path or a path relative
 * to Audio_Folders_Path. Returns the canonical realpath on success, or false.
 */
function validateAudioFile($file, $audioRootPath = null) {
    if (!is_string($file) || $file === '' || strpos($file, "\0") !== false) {
        return false;
    }
    if ($audioRootPath === null) {
        $audioRootPath = trim((string)@file_get_contents(dirname(__FILE__) . '/../../settings/Audio_Folders_Path'));
    }
    $audioRoot = realpath((string)$audioRootPath);
    if ($audioRoot === false) {
        return false;
    }
    $trimmed = rtrim($file, "\r\n");
    if ($trimmed === '') {
        return false;
    }
    $candidate = (substr($trimmed, 0, 1) === DIRECTORY_SEPARATOR)
        ? $trimmed
        : ($audioRoot . DIRECTORY_SEPARATOR . $trimmed);
    $resolved = realpath($candidate);
    if ($resolved === false || !is_file($resolved)) {
        return false;
    }
    if (strpos($resolved, $audioRoot . DIRECTORY_SEPARATOR) !== 0) {
        return false;
    }
    return $resolved;
}

/**
 * Locale-independent POSIX single-quote shell escaping that preserves UTF-8
 * (unlike PHP's escapeshellarg(), which strips non-ASCII bytes under C locale).
 */
function escapeShellArgUtf8($arg) {
    return "'" . str_replace("'", "'\\''", (string)$arg) . "'";
}

function execMPDCommand($command) {    
    $socket = socket_create(AF_INET, SOCK_STREAM, SOL_TCP);
    $stream = socket_connect($socket,"localhost" ,6600);
    socket_write($socket, $command, strlen($command));
    socket_shutdown ($socket,1);
    $output = array();
    while ($out = socket_read($socket, 2048)) {
         $outputTemp .= $out;
    }
    $output = array_merge($output,explode("\n", $outputTemp));
    socket_close($socket);
    return $output;
}

?>
