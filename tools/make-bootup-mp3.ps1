# Creates files\boot-audio\audiofiles\bootup.mp3: an English Windows voice with a
# tinny robot effect. Speech is made on the Windows host, the effect and MP3
# encoding run with ffmpeg on the board (no extra software needed on the host).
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
$wav = Join-Path $env:TEMP "navq95-bootup.wav"

function Assert-Exit($step) {
    if ($LASTEXITCODE -ne 0) { throw "$step failed (exit code $LASTEXITCODE)" }
}

Add-Type -AssemblyName System.Speech
$speech = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voice = $speech.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like "en-*" } | Select-Object -First 1
if (-not $voice) { throw "No English Windows voice installed." }
$speech.SelectVoice($voice.VoiceInfo.Name)
$speech.Rate = -1
$speech.SetOutputToWaveFile($wav)
$speech.Speak($Text)
$speech.Dispose()
Write-Host "Voice: $($voice.VoiceInfo.Name)"

scp -q $wav "${target}:/tmp/navq95-bootup.wav"
Assert-Exit "Copying speech to the board"

# afftfilt removes the phase (monotone robot voice), the band limit and the
# short echoes make it sound like a tin can.
$filter = "aresample=48000,afftfilt=real='hypot(re,im)':imag='0':win_size=512:overlap=0.75," +
          "highpass=f=350,lowpass=f=3800,aecho=0.8:0.8:6|11:0.5|0.35," +
          "loudnorm=I=-16:TP=-1.5,aresample=48000,apad=pad_dur=0.3"
$remote = "ffmpeg -loglevel error -y -i /tmp/navq95-bootup.wav -af `"$filter`" -ac 2 -c:a libmp3lame -b:a 128k /tmp/navq95-bootup.mp3"
# Sent on stdin so that Windows PowerShell does not mangle the quotes.
$remote | ssh $target "tr -d '\r' | bash"
Assert-Exit "ffmpeg on the board"

scp -q "${target}:/tmp/navq95-bootup.mp3" $out
Assert-Exit "Copying the MP3 back"
ssh $target "rm /tmp/navq95-bootup.wav /tmp/navq95-bootup.mp3"
Remove-Item $wav
Write-Host "Written: $out"
