# Creates files\boot-audio\audiofiles\bootup.mp3: an eSpeak NG voice with a tinny
# robot effect. Speech, effect and MP3 encoding run on the board (no extra
# software needed on the host). The voice is VOICE from ~/audio/audio.conf.
param(
    [string]$Text = "Comp com zero eight. Boot up ready.",
    [string]$Board = "compcom08",
    [string]$User = "user"
)

$ErrorActionPreference = "Stop"
# Keep a byte order mark out of anything piped to ssh.
$OutputEncoding = New-Object System.Text.ASCIIEncoding
$target = "$User@$Board"
$out = Join-Path $PSScriptRoot "..\files\boot-audio\audiofiles\bootup.mp3"

function Assert-Exit($step) {
    if ($LASTEXITCODE -ne 0) { throw "$step failed (exit code $LASTEXITCODE)" }
}

# Base64 keeps quotes and umlauts in the text intact on the way to the board.
$encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Text))

# afftfilt removes the phase (monotone robot voice), the band limit and the
# short echoes make it sound like a tin can.
$filter = "aresample=48000,afftfilt=real='hypot(re,im)':imag='0':win_size=512:overlap=0.75," +
          "highpass=f=350,lowpass=f=3800,aecho=0.8:0.8:6|11:0.5|0.35," +
          "loudnorm=I=-16:TP=-1.5,aresample=48000,apad=pad_dur=0.3"

$remote = @"
set -euo pipefail
. ~/audio/audio.conf
echo "Voice: `$VOICE"
echo $encoded | base64 -d \
  | espeak-ng -v "`$VOICE" -s 135 --stdin --stdout \
  | ffmpeg -loglevel error -y -i pipe:0 -af "$filter" -ac 2 -c:a libmp3lame -b:a 128k /tmp/navq95-bootup.mp3
"@
# Sent on stdin so that Windows PowerShell does not mangle the quotes.
$remote | ssh $target "tr -d '\r' | bash"
Assert-Exit "Speech synthesis on the board"

scp -q "${target}:/tmp/navq95-bootup.mp3" $out
Assert-Exit "Copying the MP3 back"
ssh $target "rm /tmp/navq95-bootup.mp3"
Write-Host "Written: $out"
