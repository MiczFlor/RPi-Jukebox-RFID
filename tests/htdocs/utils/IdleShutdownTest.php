<?php
namespace JukeBox;

require_once 'htdocs/utils/IdleShutdown.php';
use JukeBox\Utils\IdleShutdown;

use PHPUnit\Framework\TestCase;

class IdleShutdownTest extends TestCase {

    private $tz;

    public function setUp(): void {
        $this->tz = date_default_timezone_get();
        // PHP falls back to UTC when date.timezone is not set
        date_default_timezone_set('UTC');
    }

    public function tearDown(): void {
        date_default_timezone_set($this->tz);
    }

    public function testRemainingMinutesUsesSystemLocalTimeNotPhpTimezone() {
        // System time zone Europe/Zurich (UTC+1): atq and date print local time,
        // while PHP runs in UTC. The job is 12 minutes ahead.
        $this->assertSame(12, IdleShutdown::remainingMinutes('12:12:00', '12:00:00'));
    }

    public function testRemainingMinutesAcrossMidnight() {
        $this->assertSame(45, IdleShutdown::remainingMinutes('00:30:00', '23:45:00'));
    }

    public function testRemainingMinutesIsCappedAtSixty() {
        $this->assertSame(60, IdleShutdown::remainingMinutes('13:30:00', '12:00:00'));
    }

    public function testNoScheduledJobKeepsEmptyResult() {
        $this->assertNull(IdleShutdown::remainingMinutes('', '12:00:00'));
        $this->assertNull(IdleShutdown::remainingMinutes(null, '12:00:00'));
    }
}
