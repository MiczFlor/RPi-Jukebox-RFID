<?php
namespace JukeBox;

require_once 'htdocs/utils/AtJob.php';
use JukeBox\Utils\AtJob;

use PHPUnit\Framework\TestCase;

class AtJobTest extends TestCase {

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
        $this->assertSame(12, AtJob::remainingMinutes('12:12:00', '12:00:00'));
    }

    public function testRemainingMinutesAcrossMidnight() {
        $this->assertSame(45, AtJob::remainingMinutes('00:30:00', '23:45:00'));
    }

    public function testRemainingMinutesIsCappedAtSixty() {
        $this->assertSame(60, AtJob::remainingMinutes('13:30:00', '12:00:00'));
    }

    public function testNoScheduledJobKeepsEmptyResult() {
        $this->assertNull(AtJob::remainingMinutes('', '12:00:00'));
        $this->assertNull(AtJob::remainingMinutes(null, '12:00:00'));
    }

    public function testUnknownLocalNowReturnsNull() {
        $this->assertNull(AtJob::remainingMinutes('12:12:00', ''));
        $this->assertNull(AtJob::remainingMinutes('12:12:00', null));
    }

    public function testJobAtCurrentTimeIsZero() {
        $this->assertSame(0, AtJob::remainingMinutes('12:00:00', '12:00:00'));
    }

    public function testJobInOneMinute() {
        $this->assertSame(1, AtJob::remainingMinutes('12:01:00', '12:00:00'));
    }

    public function testTimeWithoutSeconds() {
        $this->assertSame(5, AtJob::remainingMinutes('12:05', '12:00:00'));
    }
}
