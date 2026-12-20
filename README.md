# navq95_setup

Setup scripts and documentation for an NXP MR-NavQ95 board (i.MX 95, Ubuntu 24.04). Everything done on the board is recorded here.

- [Quick start](#quick-start)
- [Repository contents](#repository-contents)
- [Board access](#board-access)
- [Audio output](#audio-output)
- [References](#references)

## Quick start

From a Windows host, in this folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -SetupKey
```

Leave out `-SetupKey` once key login works. Use `-Board` and `-User` for another board or account, and `-Action status` or `-Action uninstall` for the other actions.

From a Linux host, in this folder:

```bash
./deploy.sh -k             # first run: adds your SSH public key (ssh-copy-id), then installs
./deploy.sh                # install
./deploy.sh status         # or: uninstall
./deploy.sh -b otherboard -u otheruser status
```

On the board itself, in `~/navq95_setup`:

```bash
bash install.sh            # install
bash install.sh status
bash install.sh uninstall
bash test-audio.sh         # audible 440 Hz tone, left then right
```

Run the installer as the normal user. It asks for the `sudo` password when it changes system files, and it is safe to run again.

## Repository contents

| Path | Purpose |
| --- | --- |
| `deploy.ps1` | Windows host: copy to the board and run the installer |
| `deploy.sh` | Linux host: same as `deploy.ps1` |
| `install.sh` | Board: runs every script in `modules/` |
| `modules/10-audio.sh` | Audio output fix |
| `modules/20-audio-dirs.sh` | Creates `~/audio/audiofiles` on the board; uninstall removes it only if empty |
| `modules/30-boot-audio.sh` | Boot sound script and systemd service |
| `files/audio/` | ALSA UCM snippet used by the audio module |
| `files/boot-audio/` | `bootup.sh`, `audio-bootup.service` and MP3 files to ship |
| `test-audio.sh` | Speaker test (`--alsa` bypasses PipeWire) |

To add a step, create `modules/NN-name.sh` that accepts `install`, `status` and `uninstall`, and document it in this file.

## Board access

Recorded 2026-12-20.

| Item | Value |
| --- | --- |
| Host name | `compcom08` |
| OS | Ubuntu 24.04.5 LTS |
| Kernel | 6.18.37-2.1.0-g523537a55390 |
| Account | `user` (member of `sudo`, `audio`) |
| Access | SSH with public key; `sudo` requires the password |

`deploy.ps1 -SetupKey` adds your public key. To do it by hand on a Windows host (asks once for the account password):

```powershell
Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub | ssh user@compcom08 "umask 077; mkdir -p ~/.ssh; tr -d '\r' >> ~/.ssh/authorized_keys"
```

`tr -d '\r'` removes the Windows line ending added by the PowerShell pipe.

## Audio output

Recorded 2026-12-20.

### Hardware

| Item | Value |
| --- | --- |
| Codec | WM8962B on the IO board |
| Data / control bus | SAI2 / I2C4 |
| Speakers | J2, JST-PH 4 pin: 1 L+, 2 L-, 3 R-, 4 R+ (no ground pin), 2 x 1 W |
| Headset | J12, 3.5 mm TRRS (CTIA), underside of the IO board |
| ALSA card | `wm8962-audio-navq95` (id `wm8962audionavq`) |

Hardware data is taken from `pinout.yaml` and the hardware manual, not checked against the schematic.

### Problem

PipeWire 1.6.8 listed only `Dummy Output` as a sink, so application audio was silent. ALSA had the card with a playback device.

Cause: `/usr/share/alsa/ucm2/NXP/iMX95/MR-NAVQ95/HiFi.conf` defines only the two capture devices (`Mic`, `Headset`), no playback device.

### Diagnosis

```bash
cat /proc/asound/cards
aplay -l
wpctl status
amixer -c 0 scontents
alsaucm -c hw:0 set _verb HiFi list _devices
speaker-test -D plughw:0,0 -c 2 -t sine -f 440 -l 1   # plays a tone
```

### Fix

`modules/10-audio.sh` appends two devices to the profile and restarts `pipewire`, `pipewire-pulse` and `wireplumber`:

- `Speaker` (priority 500)
- `Headphones` (priority 1000, tied to the `Headphone Jack` detection)

The original file is kept as `HiFi.conf.orig`. An image reflash removes the change.

### Audio services run per login

PipeWire and WirePlumber are user services, and lingering is off for `user`. They start at login and stop after the last session ends. Right after an SSH login `wpctl status` can show `Dummy Output` for a few seconds. A program that must play sound without anyone logged in would need `sudo loginctl enable-linger user` (not applied).

### Test results

| Test | Result |
| --- | --- |
| Speakers on J2, ALSA direct, left and right | Audible on both channels |
| Extended profile loaded from a temporary copy | PipeWire shows `Built-in Audio Speaker`; digital microphone still listed |
| Installer on a copy of the UCM tree | Install, repeated install and uninstall work; uninstall restores the original byte for byte |
| Permanent install on the board (`deploy.ps1`) | Done; `Built-in Audio Speaker` is the default sink |
| Sound through PipeWire after install (`test-audio.sh`) | Audible on both channels |
| Persistence across a reboot | Not yet tested |
| Headphones on J12 | Not yet tested |
| Microphones | Not tested |

### Open point

The missing playback devices should be reported to the NXP Robotics SDK.

## Audio project

All audio files used by the project are **MP3** files in `/home/user/audio/audiofiles`.

```text
/home/user/audio/
├── audiofiles/
│   └── bootup.mp3      played at boot
└── bootup.sh
```

`modules/20-audio-dirs.sh` creates the directories.

### Boot sound

`modules/30-boot-audio.sh` installs `bootup.sh`, writes `audio-bootup.service` to `~/audio`, moves it to `/etc/systemd/system/` and enables it. It needs the `sudo` password on the first install.

- The service runs once at boot as `user`, without anyone logging in.
- `bootup.sh` waits up to 30 s for the sound card, switches the speaker on and plays the file with `mpg123` directly through ALSA (PipeWire only runs after a login).
- Without `bootup.mp3` it does nothing and reports that in the journal.

To add the sound, either put `bootup.mp3` into `files/boot-audio/audiofiles/` before deploying (files already on the board are not overwritten), or copy it to the board:

```bash
scp bootup.mp3 user@compcom08:audio/audiofiles/
```

#### The shipped `bootup.mp3`

It says "compcom08 boot up ready" in a tinny computer voice (4.5 s, 48 kHz stereo, 128 kbit/s). It is generated by:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\make-bootup-mp3.ps1
```

The script speaks the text with an English Windows voice (here Microsoft David), then applies a robot and tin-can effect and encodes the MP3 with `ffmpeg` on the board. Use `-Text` for another sentence. The installer does not overwrite an existing file on the board, so copy a regenerated file with `scp`.

Check after a reboot:

```bash
systemctl status audio-bootup.service
journalctl -b -u audio-bootup.service
```

Tested without sound output in a temporary folder: install, repeated install, decoding a generated MP3 to the ALSA `null` device, unit verification and uninstall. **Not yet tested:** installation into systemd and playback at boot.

## References

- [NavQ95 documentation](https://nxp-robotics.github.io/robotics-docs/platforms/mr-navq95/index.html)
- [NXP Robotics SDK](https://github.com/NXP-Robotics/robotics-sdk)
- [MR-NAVQ95 design files](https://github.com/NXP-Robotics/MR-NAVQ95)
