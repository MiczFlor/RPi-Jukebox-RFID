<?php
namespace JukeBox\Utils;

/**
 * Util class for the idle shutdown display
 * @package JukeBox\Utils
 */
class IdleShutdown {

    /**
     * Minutes left until the scheduled idle shutdown, at most 60.
     *
     * Both times must be given as local system time (HH:MM:SS), as printed by
     * `atq` and `date`. They are compared as times of day, so the result does
     * not depend on the PHP time zone (UTC if date.timezone is not set).
     * @param   string|null $shutdowntime   time of the at job, empty if none is scheduled
     * @param   string      $localNow       current local system time
     * @return  int|null                    remaining minutes, null without scheduled job
     */
    public static function remainingMinutes($shutdowntime, $localNow) {
        if ($shutdowntime === null || $shutdowntime === '') {
            return null;
        }
        $seconds = self::secondsOfDay($shutdowntime) - self::secondsOfDay($localNow);
        // a job earlier in the day than now is on the next day (night owls)
        $seconds = ($seconds % 86400 + 86400) % 86400;
        return min(60, (int) round($seconds / 60));
    }

    private static function secondsOfDay($time) {
        list($hours, $minutes, $seconds) = array_map('intval', explode(':', $time . '::'));
        return $hours * 3600 + $minutes * 60 + $seconds;
    }
}
