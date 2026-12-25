<?php
/**
 * Wi-Fi network settings panel.
 * - Uses proc_open() argv arrays (no shell interpolation of user input).
 * - Supports both NetworkManager and dhcpcd/wpa_supplicant via inc.networkHelper.sh.
 * - Never reads or renders stored Wi-Fi passwords into HTML.
 * - Preserves existing saved networks and allows safely adding a new WPA-PSK profile.
 */

function pb_wifi_run(array $argv): array {
    $spec = [
        0 => ['pipe', 'r'],
        1 => ['pipe', 'w'],
        2 => ['pipe', 'w'],
    ];
    $proc = @proc_open($argv, $spec, $pipes);
    if (!is_resource($proc)) {
        return [1, '', 'Failed to launch process'];
    }
    fclose($pipes[0]);
    $stdout = stream_get_contents($pipes[1]);
    $stderr = stream_get_contents($pipes[2]);
    fclose($pipes[1]);
    fclose($pipes[2]);
    $rc = proc_close($proc);
    return [$rc, (string)$stdout, (string)$stderr];
}

function pb_wifi_valid_text(string $val, int $minLen, int $maxLen): bool {
    $len = strlen($val);
    if ($len < $minLen || $len > $maxLen) {
        return false;
    }
    if (preg_match('/[\x00-\x1F\x7F]/', $val) === 1) {
        return false;
    }
    return true;
}

$wifiNotice = '';
$wifiError = '';
$helperScript = realpath(rtrim((string)($conf['scripts_abs'] ?? ''), '/') . '/helperscripts/inc.networkHelper.sh');

if (isset($_POST['submitWifi']) && $_POST['submitWifi'] === 'submit') {
    $newSsid = isset($_POST['WIFIssid_new']) ? trim((string)$_POST['WIFIssid_new']) : '';
    $newPass = isset($_POST['WIFIpass_new']) ? (string)$_POST['WIFIpass_new'] : '';
    $newPrioRaw = isset($_POST['WIFIprio_new']) ? trim((string)$_POST['WIFIprio_new']) : '0';

    if ($newSsid === '' && $newPass === '') {
        $wifiError = 'Enter an SSID and password (8-63 characters) to add a Wi-Fi network.';
    } elseif (!pb_wifi_valid_text($newSsid, 1, 32) || $newSsid[0] === '-') {
        $wifiError = 'Invalid SSID (1-32 printable characters, cannot start with "-").';
    } elseif (!pb_wifi_valid_text($newPass, 8, 63)) {
        $wifiError = 'Invalid password (must be 8-63 printable characters).';
    } elseif (!ctype_digit($newPrioRaw) || (int)$newPrioRaw < 0 || (int)$newPrioRaw > 100) {
        $wifiError = 'Priority must be an integer between 0 and 100.';
    } elseif ($helperScript === false) {
        $wifiError = 'Network helper script not found.';
    } else {
        $prio = (string)(int)$newPrioRaw;
        // Pass user values strictly as argv positional parameters ($2-$4), never interpolated into the command string.
        list($addRc) = pb_wifi_run([
            'sudo', 'bash', '-c',
            'source "$1" && add_wireless_network wlan0 "$2" "$3" "$4"',
            '_',
            $helperScript,
            $newSsid,
            $newPass,
            $prio,
        ]);
        if ($addRc === 0) {
            $wifiNotice = 'Saved Wi-Fi network "' . $newSsid . '" (priority ' . $prio . ').';
        } else {
            $wifiError = 'Failed to add Wi-Fi network.';
        }
    }
}

// Read active SSID safely (no shell).
$active_essid = '';
list($iwRc, $iwOut) = pb_wifi_run(['iwgetid', '-r']);
if ($iwRc === 0) {
    $active_essid = trim($iwOut);
}

// List configured Wi-Fi profiles (metadata only — never secrets).
$networks = [];

// 1) NetworkManager (no --show-secrets)
list($nmRc, $nmOut) = pb_wifi_run([
    'nmcli', '-t', '-f', 'NAME,TYPE,ACTIVE,AUTOCONNECT-PRIORITY', 'connection', 'show',
]);
if ($nmRc === 0 && $nmOut !== '') {
    foreach (explode("\n", trim($nmOut)) as $line) {
        if ($line === '') {
            continue;
        }
        $parts = preg_split('/(?<!\\\\):/', $line);
        if (count($parts) < 4 || $parts[1] !== '802-11-wireless') {
            continue;
        }
        $name = str_replace('\\:', ':', $parts[0]);
        $isActive = ($parts[2] === 'yes') || ($active_essid !== '' && $name === $active_essid);
        $prio = is_numeric($parts[3]) ? (int)$parts[3] : 0;
        $networks[$name] = [
            'ssid' => $name,
            'prio' => $prio,
            'active' => $isActive,
        ];
    }
}

// 2) Legacy dhcpcd / wpa_supplicant fallback (reads only ssid and priority, never psk)
if (empty($networks) && is_file('/etc/wpa_supplicant/wpa_supplicant.conf')) {
    list($wpaRc, $wpaOut) = pb_wifi_run([
        'sudo', 'awk',
        '/^network=\{/{in_blk=1; ssid=""; prio=0} in_blk && /ssid=/{s=$0; sub(/^.*ssid="/,"",s); sub(/".*$/,"",s); ssid=s} in_blk && /priority=/{p=$0; sub(/^.*priority=/,"",p); gsub(/[^0-9]/,"",p); prio=p+0} in_blk && /^\}/{if(ssid!="") print ssid "\t" prio; in_blk=0}',
        '/etc/wpa_supplicant/wpa_supplicant.conf',
    ]);
    if ($wpaRc === 0 && $wpaOut !== '') {
        foreach (explode("\n", trim($wpaOut)) as $line) {
            if ($line === '' || strpos($line, "\t") === false) {
                continue;
            }
            list($name, $prioRaw) = explode("\t", $line, 2);
            if ($name === '') {
                continue;
            }
            $networks[$name] = [
                'ssid' => $name,
                'prio' => (int)$prioRaw,
                'active' => ($active_essid !== '' && $name === $active_essid),
            ];
        }
    }
}

$networkList = array_values($networks);
usort($networkList, function ($a, $b) {
    if ($a['active'] !== $b['active']) {
        return $a['active'] ? -1 : 1;
    }
    return $b['prio'] <=> $a['prio'];
});
?>

<form name="wifi" method="post" action="<?php print htmlspecialchars((string)$_SERVER['PHP_SELF'], ENT_QUOTES, 'UTF-8'); ?>">
    <fieldset>
        <!-- Form Name -->
        <legend><?php print htmlspecialchars((string)($lang['globalWifiNetwork'] ?? 'Wi-Fi Networks'), ENT_QUOTES, 'UTF-8'); ?></legend>
<?php
if ($wifiNotice !== '') {
    print '<div class="alert alert-success">' . htmlspecialchars($wifiNotice, ENT_QUOTES, 'UTF-8') . '</div>';
}
if ($wifiError !== '') {
    print '<div class="alert alert-danger">' . htmlspecialchars($wifiError, ENT_QUOTES, 'UTF-8') . '</div>';
}
if ($active_essid !== '') {
    print '<div class="alert alert-info">'
        . htmlspecialchars((string)($lang['globalSSID'] ?? 'SSID'), ENT_QUOTES, 'UTF-8')
        . ': ' . htmlspecialchars($active_essid, ENT_QUOTES, 'UTF-8')
        . '</div>';
}
?>
        <ul class="list-group">
<?php foreach ($networkList as $net): ?>
            <li class="list-group-item">
                <div class="row">
                    <div class="col-md-6">
                        <strong><?php print htmlspecialchars($net['ssid'], ENT_QUOTES, 'UTF-8'); ?></strong>
                        <?php if ($net['active']): ?>
                            <span class="label label-success">Active</span>
                        <?php endif; ?>
                    </div>
                    <div class="col-md-3">
                        <span class="text-muted"><?php print htmlspecialchars((string)($lang['globalPriority'] ?? 'Priority'), ENT_QUOTES, 'UTF-8'); ?>: <?php print (int)$net['prio']; ?></span>
                    </div>
                    <div class="col-md-3">
                        <span class="text-muted"><?php print htmlspecialchars((string)($lang['globalPassword'] ?? 'Password'), ENT_QUOTES, 'UTF-8'); ?>: ••••••••</span>
                    </div>
                </div>
            </li>
<?php endforeach; ?>
            <li class="list-group-item">
                <div class="row">
                    <!-- Text input-->
                    <div class="form-group">
                        <label class="col-md-4 control-label" for="WIFIssid_new"><?php print htmlspecialchars((string)($lang['globalSSID'] ?? 'SSID'), ENT_QUOTES, 'UTF-8'); ?></label>
                        <div class="col-md-6">
                            <input value="" id="WIFIssid_new" name="WIFIssid_new" placeholder="<?php print htmlspecialchars((string)($lang['settingsWifiSsidPlaceholder'] ?? ''), ENT_QUOTES, 'UTF-8'); ?>" class="form-control input-md" type="text" maxlength="32">
                            <span class="help-block"><?php print htmlspecialchars((string)($lang['settingsWifiSsidHelp'] ?? ''), ENT_QUOTES, 'UTF-8'); ?></span>
                        </div>
                    </div>

                    <!-- Text input-->
                    <div class="form-group">
                        <label class="col-md-4 control-label" for="WIFIpass_new"><?php print htmlspecialchars((string)($lang['globalPassword'] ?? 'Password'), ENT_QUOTES, 'UTF-8'); ?></label>
                        <div class="col-md-6">
                            <input value="" id="WIFIpass_new" name="WIFIpass_new" placeholder="" class="form-control input-md" type="password" minlength="8" maxlength="63" autocomplete="new-password">
                            <span class="help-block"><?php print htmlspecialchars((string)($lang['settingsWifiPassHelp'] ?? ''), ENT_QUOTES, 'UTF-8'); ?></span>
                        </div>
                    </div>

                    <!-- Text input-->
                    <div class="form-group">
                        <label class="col-md-4 control-label" for="WIFIprio_new"><?php print htmlspecialchars((string)($lang['globalPriority'] ?? 'Priority'), ENT_QUOTES, 'UTF-8'); ?></label>
                        <div class="col-md-6">
                            <input value="0" id="WIFIprio_new" name="WIFIprio_new" class="form-control input-md" type="number" min="0" max="100">
                            <span class="help-block"><?php print htmlspecialchars((string)($lang['settingsWifiPrioHelp'] ?? ''), ENT_QUOTES, 'UTF-8'); ?></span>
                        </div>
                    </div>
                </div>
            </li>
        </ul>
    </fieldset>

    <!-- Button -->
    <div class="form-group">
        <label class="col-md-4 control-label" for="submitWifi"></label>
        <div class="col-md-8">
            <button id="submitWifi" name="submitWifi" class="btn btn-success" value="submit"><?php print htmlspecialchars((string)($lang['globalSubmit'] ?? 'Submit'), ENT_QUOTES, 'UTF-8'); ?></button>
            <br clear="all"><br>
        </div>
    </div>
</form>
