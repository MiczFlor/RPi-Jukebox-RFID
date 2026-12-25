<?php
namespace JukeBox\Api;

use PHPUnit\Framework\Attributes\PreserveGlobalState;
use PHPUnit\Framework\Attributes\RunTestsInSeparateProcesses;
use PHPUnit\Framework\TestCase;

#[RunTestsInSeparateProcesses]
#[PreserveGlobalState(false)]
class AudioFileValidationTest extends TestCase {
    private string $tmpRoot;

    protected function setUp(): void {
        require_once __DIR__ . '/../../../htdocs/api/common.php';
        $this->tmpRoot = sys_get_temp_dir() . '/phoniebox-audio-test-' . bin2hex(random_bytes(4));
        mkdir($this->tmpRoot . '/Album One', 0755, true);
        mkdir($this->tmpRoot . '/סיפורים', 0755, true);
        file_put_contents($this->tmpRoot . '/Album One/01 Track.mp3', 'fake-mp3');
        file_put_contents($this->tmpRoot . "/Album One/O'Reilly's Song.mp3", 'fake-mp3');
        file_put_contents($this->tmpRoot . '/סיפורים/שיר.mp3', 'fake-mp3');
    }

    protected function tearDown(): void {
        @unlink($this->tmpRoot . '/Album One/01 Track.mp3');
        @unlink($this->tmpRoot . "/Album One/O'Reilly's Song.mp3");
        @unlink($this->tmpRoot . '/סיפורים/שיר.mp3');
        @rmdir($this->tmpRoot . '/Album One');
        @rmdir($this->tmpRoot . '/סיפורים');
        @rmdir($this->tmpRoot);
    }

    public function testAcceptsValidAbsoluteAndRelativeAudioFiles(): void {
        $abs = $this->tmpRoot . '/Album One/01 Track.mp3';
        $this->assertSame(realpath($abs), validateAudioFile($abs, $this->tmpRoot));
        $this->assertSame(realpath($abs), validateAudioFile('Album One/01 Track.mp3', $this->tmpRoot));

        $utf8 = $this->tmpRoot . '/סיפורים/שיר.mp3';
        $this->assertSame(realpath($utf8), validateAudioFile($utf8, $this->tmpRoot));

        $quote = $this->tmpRoot . "/Album One/O'Reilly's Song.mp3";
        $this->assertSame(realpath($quote), validateAudioFile($quote, $this->tmpRoot));
    }

    public function testRejectsTraversalInjectionAndNonFiles(): void {
        $this->assertFalse(validateAudioFile('/etc/passwd', $this->tmpRoot));
        $this->assertFalse(validateAudioFile('../../../etc/passwd', $this->tmpRoot));
        $this->assertFalse(validateAudioFile($this->tmpRoot . '/Album One', $this->tmpRoot));
        $this->assertFalse(validateAudioFile("foo';id;'", $this->tmpRoot));
        $this->assertFalse(validateAudioFile("Album One/01 Track.mp3\0.jpg", $this->tmpRoot));
        $this->assertFalse(validateAudioFile('', $this->tmpRoot));
    }

    public function testEscapeShellArgUtf8PreservesUtf8AndNeutralizesQuotes(): void {
        $this->assertSame("'שיר.mp3'", escapeShellArgUtf8('שיר.mp3'));
        $this->assertSame("'a'\\''$(id)'", escapeShellArgUtf8("a'$(id)"));
    }
}
