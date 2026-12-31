# navq95_setup

Setup scripts and documentation for an NXP MR-NavQ95 board (i.MX 95, Ubuntu 24.04). Everything done on the board is recorded here.

- [Quick start](#quick-start)
- [Repository contents](#repository-contents)
- [Board access](#board-access)
- [TLS certificate](#tls-certificate)
- [Audio output](#audio-output)
- [Audio project](#audio-project)
- [Audio levels](#audio-levels)
- [ROS 2 setup](#ros-2-setup)
- [ROS 2 installation check](#ros-2-installation-check)
- [ROS 2 workspace](#ros-2-workspace)
- [MAVROS](#mavros)
- [M7 to A55 network without a T1 device](#m7-to-a55-network-without-a-t1-device)
- [Web interface](#web-interface)
- [VPN](#vpn)
- [References](#references)
- [Contributors](#contributors)
- [License](#license)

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

Tested on one board (`compcom08`) with the image it came with. **Not tested:** the installation on a freshly flashed board, the headphone output and the microphones.

## Repository contents

| Path | Purpose |
| --- | --- |
| `deploy.ps1` | Windows host: copy to the board and run the installer |
| `deploy.sh` | Linux host: same as `deploy.ps1` |
| `install.sh` | Board: runs every script in `modules/` |
| `modules/10-audio.sh` | Audio output fix |
| `modules/15-certificate.sh` | [TLS certificate](#tls-certificate) of the board |
| `modules/20-audio-dirs.sh` | Creates `~/audio/audiofiles` on the board; uninstall removes it only if empty |
| `modules/30-boot-audio.sh` | Boot sound script and systemd service |
| `modules/25-audio-config.sh`, `files/audio-config/` | Common [audio levels](#audio-levels) |
| `files/audio/` | ALSA UCM snippet used by the audio module |
| `files/boot-audio/` | `bootup.sh`, `audio-bootup.service` and MP3 files to ship |
| `modules/35-ros2.sh`, `files/ros2/` | [ROS 2 setup](#ros-2-setup) with Zenoh |
| `modules/40-ros2-ws.sh` | Creates the [ROS 2 workspace](#ros-2-workspace) |
| `modules/45-mavros.sh`, `files/mavros/` | [MAVROS](#mavros) for PX4 |
| `modules/55-log-upload.sh`, `files/log-upload/` | [PX4 log upload](#px4-log-upload) to a Flight Review server |
| `modules/60-web.sh`, `files/web/` | [Web interface](#web-interface) on HTTPS |
| `modules/70-vpn.sh`, `files/vpn/` | [VPN](#vpn) client (WireGuard) |
| `modules/75-mavlink-vpn.sh` | [MAVLink over the VPN](#mavlink-over-the-vpn) |
| `modules/78-zenoh-vpn.sh` | [ROS 2 topics over the VPN](#ros-2-topics-over-the-vpn) (Zenoh) |
| `test-audio.sh` | Speaker test (`--alsa` bypasses PipeWire) |
| `docs/` | Further documentation; pictures and videos in `docs/media/` |
| `tools/make-bootup-mp3.ps1`, `tools/make-siren-mp3.sh` | Create the shipped sounds |
| `tools/m7link.sh` | [Network link to the M7 without a T1 device](#m7-to-a55-network-without-a-t1-device), not run by the installer |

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

## TLS certificate

`modules/15-certificate.sh` creates a self-signed certificate and key (ECDSA P-256, valid 825 days) for the host name and the addresses of the board at that moment, in `~/.config/navq95/tls/` (mode 0700). The [web interface](#web-interface) and MediaMTX use it.

```bash
bash modules/15-certificate.sh status    # path, SHA-256 fingerprint, end date
```

Compare the fingerprint with the one the browser shows. An existing certificate is kept. For a new one (new address, expiry) delete the folder and run `bash modules/15-certificate.sh install`; it restarts the services that use it.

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

### Speakers used

Set of two mini speakers, brand Medrialife: 3 W, 4 Ohm, JST PH2.0 connector ([product page](https://www.amazon.de/dp/B0GKVWKKBV)). Data as stated by the seller. J2 delivers 2 x 1 W according to the hardware data above, less than the rating of the speakers.

**The connectors have to be prepared before installation,** because each plug of this set is made for a single connection, while J2 is one 4 pin JST-PH connector for both speakers. See [IO J2 SPKR in the NXP documentation](https://nxp-robotics.github.io/robotics-docs/platforms/mr-navq95/user-manual/hardware.html#io-j2-spkr); it names a set with a ready made 4 pin plug (Adafruit 1669) as fitting directly. Three steps:

1. Grind down the sides of the two plugs that face each other, so that they fit next to each other.
2. Remove the locking noses of the plugs.
3. Repin so that the wires are red, black, black, red from pin 1 to pin 4 (`+ - - +`).

| J2 pin | Signal |
| --- | --- |
| 1 | L+ |
| 2 | L- |
| 3 | R- |
| 4 | R+ |

![Two prepared speaker plugs in J2 of the IO board](docs/media/navq95-j2-speaker-plugs.jpg)

The prepared plugs in J2. The "4" next to the connector marks pin 4.

J2 has no ground pin: each speaker goes between its own minus and plus pin, never to ground. The right channel has the reverse order of the left one, so two plugs with the same wire order give one speaker reversed polarity. That does not harm the outputs, but the channels then play out of phase.

Checked 2026-12-21 against the design files (netlist of the IO board `97013_A1` and `pinout.yaml`): the table above is correct, `+ - - +`. The figure `io-J2.svg` in the online documentation differs for the left channel (pin 1 "Left -", pin 2 "Left +"). Not measured on the board.

With these speakers, low tones crackle. Signal tones from 1000 Hz up sound clean, which is why `siren.mp3` starts there.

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
| Persistence across a reboot | Boot announcement heard |
| Headphones on J12 | Not yet tested |
| Microphones | Not tested |

### Open point

The missing playback devices should be reported to the NXP Robotics SDK.

## Audio project

All audio files used by the project are **MP3** files in `/home/user/audio/audiofiles`.

```text
/home/user/audio/
├── audiofiles/
│   ├── bootup.mp3      played at boot
│   └── siren.mp3       rising and falling tone, 16 s
├── apply-levels.sh
├── audio.conf           levels for all outputs
├── play.sh              plays MP3 files at a volume in percent
├── say.sh               text to speech
└── bootup.sh
```

`modules/20-audio-dirs.sh` creates the directories.

### Boot sound

`modules/30-boot-audio.sh` installs `bootup.sh`, writes `audio-bootup.service` to `~/audio`, moves it to `/etc/systemd/system/` and enables it. It needs the `sudo` password on the first install.

- The service runs once at boot as `user`, without anyone logging in.
- `bootup.sh` waits up to 30 s for the sound card, switches the speaker on and plays the file through `play.sh` (directly on ALSA, since PipeWire only runs after a login).
- It uses the common [audio levels](#audio-levels).
- Without `bootup.mp3` it does nothing and reports that in the journal.

To add the sound, either put `bootup.mp3` into `files/boot-audio/audiofiles/` before deploying (files already on the board are not overwritten), or copy it to the board:

```bash
scp bootup.mp3 user@compcom08:audio/audiofiles/
```

#### The siren `siren.mp3`

A tone that rises and falls between 1000 and 2000 Hz, four times 4 s. The installer copies it like the other shipped MP3 files. It is computed by `ffmpeg` (`tools/make-siren-mp3.sh`, run on the board).

```bash
bash ~/audio/play.sh siren.mp3
```

#### The shipped `bootup.mp3`

It says "NavQ95 boot up ready" in a tinny computer voice (4.0 s, 48 kHz stereo, 128 kbit/s). It is generated by:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\make-bootup-mp3.ps1
```

The script speaks the text with eSpeak NG on the board, using `VOICE` from `~/audio/audio.conf` on the board (the shipped file was made with `en-gb+robosoft`; the default in this repository is `en-us`), then applies a robot and tin-can effect and encodes the MP3 with `ffmpeg`. Use `-Text` for another sentence. The installer does not overwrite an existing file on the board, so copy a regenerated file with `scp`.

Check after a reboot:

```bash
systemctl status audio-bootup.service
journalctl -b -u audio-bootup.service
```

Tested without sound output in a temporary folder: install, repeated install, decoding a generated MP3 to the ALSA `null` device, unit verification and uninstall. The service is installed and enabled on `compcom08`; the announcement was heard at boot.

#### Video: boot sound on the board

[![Video: the board playing its boot sound over the two speakers](docs/media/navq95-bootup-preview.jpg)](docs/media/navq95-bootup.mp4)

Click the picture to open the video (5 s, 5 MB).

## Audio levels

**All audio outputs use the same levels**, set in one file on the board: **`/home/user/audio/audio.conf`** (default in the repository: `files/audio-config/audio.conf`).

```bash
OUTPUT_LEVEL=127     # speaker and headphone volume
DIGITAL_LEVEL=104    # level before the DAC
DEFAULT_VOLUME=100   # playback volume in percent
VOICE=en-us          # voice for say.sh
```

| Value | ALSA controls | 0 dB | Current | Range |
| --- | --- | --- | --- | --- |
| `OUTPUT_LEVEL` | `Speaker Volume`, `Headphone Volume` | 121 | 127 = +6 dB | 0 to 127, 1 dB per step near the top |
| `DIGITAL_LEVEL` | `Digital Playback Volume` | 96 | 104 = +6 dB | 0 to 127, 0.75 dB per step |

After editing the file on the board, apply it:

```bash
bash ~/audio/apply-levels.sh
```

The installer keeps an existing `audio.conf`, so values changed on the board survive a new deploy. To go back to the repository default, delete the file and deploy again.

> **Headphones:** these levels are very loud. Do not wear headphones before checking the volume, or lower `OUTPUT_LEVEL` first.

A `DIGITAL_LEVEL` above 96 clips material that already uses the full scale, such as loud music or the test tone. Use 96 if you hear distortion.

How it works:

- `apply-levels.sh` sets the codec mixer. `bootup.sh` runs it at every boot, `test-audio.sh` before the tone.
- The UCM profile gives PipeWire no hardware mixer element, so PipeWire and application volume controls only attenuate in software (100 % = the level from `audio.conf`).
- `modules/25-audio-config.sh` installs the files, sets the PipeWire output to 100 % and adds `~/.config/wireplumber/main.lua.d/51-navq95-volume.lua` so that new outputs start at 100 %.

Tested silently with a temporary copy of the profile: a PipeWire volume change left the codec levels untouched. The installed profile was checked: it has no mixer element.

### Playback volume in percent

The levels above set the codec (the reference). On top of them every playback command takes a volume in percent, applied to the audio data, so it does not change the mixer.

| Where | How |
| --- | --- |
| Default | `DEFAULT_VOLUME=100` in `/home/user/audio/audio.conf` |
| Boot sound | constant `BOOT_VOLUME` at the top of `bootup.sh`; empty means default |
| Any MP3 | `bash ~/audio/play.sh -v 60 bootup.mp3` |
| Test tone | `bash ~/navq95_setup/test-audio.sh -v 30` |

100 is the loudest value and plays the file unchanged. The scale is linear: 50 % is -6 dB, 25 % is -12 dB, 10 % is -20 dB.

`play.sh` takes names without a path from `audiofiles/`. It plays through PipeWire after a login and directly through ALSA at boot. New commands that play audio should call `play.sh`.

Set `BOOT_VOLUME` in `files/boot-audio/bootup.sh` and deploy; the installer overwrites `bootup.sh` on the board.

### Text to speech

`say.sh` speaks a text with `espeak-ng` (part of the board image, works offline).

```bash
bash ~/audio/say.sh "System ready"        # DEFAULT_VOLUME from audio.conf
bash ~/audio/say.sh -v 60 "Battery low"   # 60 percent
```

**The voice is set only in `/home/user/audio/audio.conf`** and applies to every call:

```bash
VOICE=en-us
```

A value is a language, optionally with a variant after `+`: `de`, `en-us+f3` (female), `de+m3` (male), `en-us+whisper`, `en-us+robosoft`. All choices are listed under [Available voices](#available-voices). The text should be in the language of the voice. A change takes effect at the next call.

The speech is written as a temporary MP3 to `audiofiles/`, played with `play.sh` and deleted. The boot announcement is a prepared MP3 and is not affected by `VOICE`.

#### Available voices

Read from `espeak-ng 1.51` on `compcom08`. Use a code from the first table as `VOICE`, optionally followed by `+` and a variant, e.g. `VOICE=de+f3`. Most voices have not been listened to.

##### Languages

| Code | Language |
| --- | --- |
| `af` | Afrikaans |
| `am` | Amharic |
| `an` | Aragonese |
| `ar` | Arabic |
| `as` | Assamese |
| `az` | Azerbaijani |
| `ba` | Bashkir |
| `be` | Belarusian |
| `bg` | Bulgarian |
| `bn` | Bengali |
| `bpy` | Bishnupriya Manipuri |
| `bs` | Bosnian |
| `ca` | Catalan |
| `chr-US-Qaaa-x-west` | Cherokee  |
| `cmn` | Chinese (Mandarin, latin as English) |
| `cmn-latn-pinyin` | Chinese (Mandarin, latin as Pinyin) |
| `cs` | Czech |
| `cv` | Chuvash |
| `cy` | Welsh |
| `da` | Danish |
| `de` | German |
| `el` | Greek |
| `en-029` | English (Caribbean) |
| `en-gb` | English (Great Britain) |
| `en-gb-scotland` | English (Scotland) |
| `en-gb-x-gbclan` | English (Lancaster) |
| `en-gb-x-gbcwmd` | English (West Midlands) |
| `en-gb-x-rp` | English (Received Pronunciation) |
| `en-us` | English (America) |
| `en-us-nyc` | English (America, New York City) |
| `eo` | Esperanto |
| `es-419` | Spanish (Latin America) |
| `es` | Spanish (Spain) |
| `et` | Estonian |
| `eu` | Basque |
| `fa-latn` | Persian (Pinglish) |
| `fa` | Persian |
| `fi` | Finnish |
| `fr-be` | French (Belgium) |
| `fr-ch` | French (Switzerland) |
| `fr-fr` | French (France) |
| `ga` | Gaelic (Irish) |
| `gd` | Gaelic (Scottish) |
| `gn` | Guarani |
| `grc` | Greek (Ancient) |
| `gu` | Gujarati |
| `hak` | Hakka Chinese |
| `haw` | Hawaiian |
| `he` | Hebrew |
| `hi` | Hindi |
| `hr` | Croatian |
| `ht` | Haitian Creole |
| `hu` | Hungarian |
| `hy` | Armenian (East Armenia) |
| `hyw` | Armenian (West Armenia) |
| `ia` | Interlingua |
| `id` | Indonesian |
| `io` | Ido |
| `is` | Icelandic |
| `it` | Italian |
| `ja` | Japanese |
| `jbo` | Lojban |
| `ka` | Georgian |
| `kk` | Kazakh |
| `kl` | Greenlandic |
| `kn` | Kannada |
| `kok` | Konkani |
| `ko` | Korean |
| `ku` | Kurdish |
| `ky` | Kyrgyz |
| `la` | Latin |
| `lb` | Luxembourgish |
| `lfn` | Lingua Franca Nova |
| `ltg` | Latgalian |
| `lt` | Lithuanian |
| `lv` | Latvian |
| `mi` | Māori |
| `mk` | Macedonian |
| `ml` | Malayalam |
| `mr` | Marathi |
| `ms` | Malay |
| `mt` | Maltese |
| `my` | Myanmar (Burmese) |
| `nb` | Norwegian Bokmål |
| `nci` | Nahuatl (Classical) |
| `ne` | Nepali |
| `nl` | Dutch |
| `nog` | Nogai |
| `om` | Oromo |
| `or` | Oriya |
| `pap` | Papiamento |
| `pa` | Punjabi |
| `piqd` | Klingon |
| `pl` | Polish |
| `pt-br` | Portuguese (Brazil) |
| `pt` | Portuguese (Portugal) |
| `py` | Pyash |
| `qdb` | Lang Belta |
| `quc` | K'iche' |
| `qu` | Quechua |
| `qya` | Quenya |
| `ro` | Romanian |
| `ru-lv` | Russian (Latvia) |
| `ru` | Russian |
| `sd` | Sindhi |
| `shn` | Shan (Tai Yai) |
| `si` | Sinhala |
| `sjn` | Sindarin |
| `sk` | Slovak |
| `sl` | Slovenian |
| `smj` | Lule Saami |
| `sq` | Albanian |
| `sr` | Serbian |
| `sv` | Swedish |
| `sw` | Swahili |
| `ta` | Tamil |
| `te` | Telugu |
| `th` | Thai |
| `tk` | Turkmen |
| `tn` | Setswana |
| `tr` | Turkish |
| `tt` | Tatar |
| `ug` | Uyghur |
| `uk` | Ukrainian |
| `ur` | Urdu |
| `uz` | Uzbek |
| `vi` | Vietnamese (Northern) |
| `vi-vn-x-central` | Vietnamese (Central) |
| `vi-vn-x-south` | Vietnamese (Southern) |
| `yue` | Chinese (Cantonese) |
| `yue` | Chinese (Cantonese, latin as Jyutping) |

##### Variants

`adam`, `Alex`, `Alicia`, `Andrea`, `Andy`, `anika`, `anikaRobot`, `Annie`, `announcer`, `antonio`, `AnxiousAndy`, `aunty`, `belinda`, `benjamin`, `boris`, `caleb`, `croak`, `david`, `Demonic`, `Denis`, `Diogo`, `ed`, `edward`, `edward2`, `f1`, `f2`, `f3`, `f4`, `f5`, `fast`, `Gene`, `Gene2`, `grandma`, `grandpa`, `gustave`, `Henrique`, `Hugo`, `iven`, `iven2`, `iven3`, `iven4`, `Jacky`, `john`, `kaukovalta`, `klatt`, `klatt2`, `klatt3`, `klatt4`, `klatt5`, `klatt6`, `Lee`, `linda`, `m1`, `m2`, `m3`, `m4`, `m5`, `m6`, `m7`, `m8`, `marcelo`, `Marco`, `Mario`, `max`, `Michael`, `michel`, `miguel`, `Mike`, `Mr serious`, `Nguyen`, `norbert`, `pablo`, `paul`, `pedro`, `quincy`, `RicishayMax`, `RicishayMax2`, `RicishayMax3`, `rob`, `robert`, `robosoft`, `robosoft2`, `robosoft3`, `robosoft4`, `robosoft5`, `robosoft6`, `robosoft7`, `robosoft8`, `sandro`, `shelby`, `steph`, `steph2`, `steph3`, `Storm`, `travis`, `Tweaky`, `UniRobot`, `victor`, `whisper`, `whisperf`, `zac`

`f1` to `f5`, `m1` to `m8` and names such as `anika` or `linda` are all variants and are used the same way: `VOICE=de+f3` or `VOICE=de+anika`.

**Write variant names exactly as listed, they are case sensitive.** An unknown name such as `de+Anika` gives no error; the plain language voice is used.

A variant name that contains a space needs quotes in `audio.conf`.

## ROS 2 setup

`modules/35-ros2.sh`, run by the installer:

1. **Packages (Debian packages, ROS-Base variant):** `ros-jazzy-ros-base`, plus `ros-jazzy-rmw-zenoh-cpp` and `ros-dev-tools`. Missing ones are installed following the [official guide](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html): UTF-8 locale, `universe` and `ros2-apt-source`, `apt update`, `apt upgrade` (asks first), install. This needs internet access on the board. The desktop variant is not installed.
2. **Environment:** `~/.config/navq95/ros2.env.sh` sources ROS and the workspace and sets `RMW_IMPLEMENTATION=rmw_zenoh_cpp` and `ROS_DOMAIN_ID`. `~/.bashrc` loads it in interactive shells. An existing file is kept.
3. **Domain ID:** the trailing digits of the host name without leading zeros (`compcom08` gives `8`). If the name does not end in a number from 0 to 232, the installer asks for the ID; without a terminal it stops with a message. An existing `ros2.env.sh` keeps its ID, so to choose again delete that file and run the installer. The ROS 2 documentation recommends 0 to 101.
4. **Zenoh router:** if `zenoh-router-standalone.service` (from another project) exists, a drop-in only sets its `ROS_DOMAIN_ID`. Otherwise `ros2-zenoh-router.service` is installed.

Uninstall removes the configuration, not the ROS packages.

Scripts and `ssh host command` calls do not read `~/.bashrc` that far; they must source `~/.config/navq95/ros2.env.sh` themselves.

The module has been run on `compcom08`, where ROS 2 was already installed. **Not tested:** the package installation on a fresh image.

## ROS 2 installation check

State of `compcom08` on 2026-12-20, **before** `modules/35-ros2.sh` was run. The module sets up the login shells and gives the router domain `8`.

| Item | Result |
| --- | --- |
| Distribution | Jazzy in `/opt/ros/jazzy`; `ros-jazzy-ros-base` 0.11.0 (no desktop, no demo nodes) |
| Zenoh middleware | `ros-jazzy-rmw-zenoh-cpp` 0.2.13 installed |
| Router | `zenoh-router-standalone.service` enabled and running, listening on port 7447 |
| Publish and subscribe over Zenoh | Works when `RMW_IMPLEMENTATION=rmw_zenoh_cpp` is set (tested in domain 0) |
| Login shells | **Not set up**: ROS is not sourced and `RMW_IMPLEMENTATION` is unset, so the default is `rmw_fastrtps_cpp` |
| `ROS_DOMAIN_ID` of the router | **`08` is invalid** for ROS clients ("not an integral number"); `8` works |

The router launcher `/usr/local/bin/zenoh-router-standalone.sh` takes the domain ID from the trailing digits of the host name and keeps the leading zero. It comes from a separate project and is not changed by this repository.

## ROS 2 workspace

`modules/40-ros2-ws.sh` creates the workspace in the home directory of the installing user. Uninstall removes it only if empty.

```text
/home/user/ros2_ws/
└── src/
```

## MAVROS

ROS 2 access to PX4 is done with MAVROS over MAVLink (decided 2026-12-21; PX4 Zenoh is not pursued for now, see below). `modules/45-mavros.sh` installs `ros-jazzy-mavros`, `ros-jazzy-mavros-extras`, the GeographicLib data (downloaded by the MAVROS script), `~/mavros/mavros.sh` and the service `mavros-bootup.service`, which starts MAVROS at boot and restarts it if it ends.

```bash
systemctl status mavros-bootup          # state
journalctl -u mavros-bootup -f          # log
sudo systemctl stop mavros-bootup       # stop until the next boot
bash ~/mavros/mavros.sh                 # by hand, only while the service is stopped
```

It connects to the UDP server of `mavlink-router` on port 10000 (`udp://:14540@127.0.0.1:10000`); QGroundControl connects over TCP (port 5760). The router configuration is not changed. It needs no network link to the M7.

Tested on `compcom08`: the service starts at boot and `/mavros/state` reports `connected: true`. PX4 was not calibrated, so sensor and attitude values were not checked.

## M7 to A55 network without a T1 device

Status 2026-12-21, board `compcom08`. Not part of the installer.

The NXP design needs a link on a `trx` port: `br0.20` has no carrier otherwise. `tools/m7link.sh` works around that: `tc` redirects the frames of the M7 from `end1` to a virtual interface `m7br0.20` (VLAN 20) and sends the replies back out on `end1`.

| Item | Value |
| --- | --- |
| Linux | `10.0.0.10/24` on `m7br0.20` |
| M7 (PX4) | `10.0.0.2/24`, unchanged |
| Lasts | until `down` or a reboot |

```bash
sudo bash m7link.sh up      # or: down
```

Remove the link before using a T1 device, it takes all M7 frames away from `br0.20`.

**PX4 Zenoh load:** with the default topic list (17 publishers, 26 subscribers) PX4 has 1.7 kB of 416 kB RAM free (148 kB without Zenoh). Its console can then not start commands any more, and only a reboot helps. CPU load could not be measured (22 % without Zenoh). Measured before the PX4 basic setup was done. Do not fly with this configuration; a reduced topic list has not been tested. PX4 publishes in ROS domain 0; the router address is stored in `/px4/zenoh/net.txt`.

## Remote ID

`modules/50-remote-id.sh` builds a transmitter that broadcasts Remote ID over Bluetooth, including the operator ID. It is ARK's [RemoteIDTransmitter](https://github.com/ARK-Electronics/RemoteIDTransmitter) from a [fork with operator ID support](https://github.com/dk7xe/RemoteIDTransmitter/tree/feat/operator-id). The `rid-transmitter` preinstalled on the board image is not changed; upstream does not send the operator ID, and PX4 1.17.0 does not send it over MAVLink.

The installer asks `Enable Direct Remote ID (Bluetooth broadcast at every boot)?`. With yes, the module unpacks the MAVSDK and BlueZ headers into `~/rid-build` (nothing is installed system wide), builds, installs the program to `~/remote-id/`, asks for the manufacturer code, serial number and operator ID, and creates and starts `remote-id-bootup.service`. With no, nothing is built and an existing autostart is removed. Without a terminal the current state is kept; `REMOTE_ID=yes` or `REMOTE_ID=no` answers the question in advance.

Configuration: `~/remote-id/config.toml` (not overwritten, kept on uninstall).

| Key | Meaning |
| --- | --- |
| `manufacturer_code` | Exactly 4 characters of `0-9` and `A-Z` without `O` and `I`; the service does not start otherwise |
| `serial_number` | Serial number of the aircraft, 1 to 15 characters of `0-9` and `A-Z` without `O` and `I`. The installer warns while the placeholder is broadcast. |
| `operator_id` | Operator registration number, public part only. A ground station can replace it at run time. |
| `connection_url` | `tcpout://127.0.0.1:5760`, the TCP server of `mavlink-router` |

After editing the file run `sudo systemctl restart remote-id-bootup`. To change the answer later run `bash modules/50-remote-id.sh install` again.

Check the rules of your country before flying. Neither ARK nor this repository guarantees compliance.

### Test results (2026-12-23)

| Test | Result |
| --- | --- |
| Operator ID from the config file, secret part after `-` removed | Works (test build without Bluetooth) |
| Operator ID from a simulated ground station | Works (test build without Bluetooth); not tested with QGroundControl |
| Broadcast received with the Drone Scanner app | Basic ID and operator ID shown (Bluetooth 4) |
| Position | Empty, GPS had no fix |
| Long range (Coded PHY) reception | Not tested |
| Module with `sudo` replaced by a dummy | Question, input checks and build work |
| Autostart at boot | Service starts after `mavlink-router` (reboot on 2026-12-23) |

### Stall fixed

With `bluetoothd` active, the transmitter logs `Wrong opcode` and `Timed out` messages, sends far fewer Bluetooth commands than its 200 ms loop implies and may not stop on `SIGINT`. The preinstalled, unmodified program showed the same kind of messages. The read of the response blocked without a time limit. The installer now builds a commit with a `poll()` time limit ([branch `fix/response-timeout`](https://github.com/dk7xe/RemoteIDTransmitter/tree/fix/response-timeout)); measured over 5 minutes on 2026-12-23 it sent about 38 HCI commands per second without a restart, and the data was received continuously. About 2 timeouts per second remain in the log.

## Web interface

`modules/60-web.sh` installs a password-protected web page on `https://<board>` (port 443), for example `https://compcom08`. A request with `http://` (port 80) is redirected there.

A menu on the left selects the page; the login page and the menu show the host name.

| Page | Content |
| --- | --- |
| Status (default) | System time, processor load, temperatures and RAM of the board; state of the services of the basic setup and of the ROS 2 applications; all running ROS 2 nodes, those inside a namespace (MAVROS) folded |
| Vision | Live `neutron` stream of [navq95_vision](https://github.com/dk7xe/navq95_vision) and a pull-down menu with the COCO classes for the tracking class; the detection model in use and the model for the next start |
| MediaMTX | A WebRTC player for every stream configured under `paths` in `/usr/local/etc/mediamtx.yml`; recording settings |
| mavlink-router | The settings of `/etc/mavlink-router/main.conf`, parsed, and an editor for the file |
| PX4 status | From MAVROS: connection, arming state, flight mode, GPS fix, battery, sensor health, CPU load and the status texts of PX4 with date and time of reception; RAM of the flight controller |
| Follow-me | Settings and live state of the follow-me node of [navq95_ros2](https://github.com/dk7xe/navq95_ros2) |
| RC switch | Settings and live state of the RC switch node of [navq95_ros2](https://github.com/dk7xe/navq95_ros2) |
| Network | All network interfaces with state, IP addresses and details, and the default routes (IPv4 and IPv6); read only |
| Audio | Default volume in `~/audio/audio.conf` (`25-audio-config.sh`): playback volume, output level and digital level; the levels are applied at once |
| Log upload | Settings and state of the [PX4 log upload](#px4-log-upload) |

The installer asks for the password (at least 8 characters, entered twice). Only its scrypt hash is stored, in `~/web/password.hash` (mode 0600); there is no user name. Run it on the board in a terminal:

```bash
bash modules/60-web.sh install
WEB_PASSWORD_RESET=yes bash modules/60-web.sh install   # new password
```

Without a terminal and without a stored password the service is not installed.

**Certificate.** The page uses the [board certificate](#tls-certificate), so the browser warns on the first visit.

**Tracking class.** The Vision page writes the selection to `/neutron/in/trackingclass`. The menu shows the class `vision_node` really uses (`/neutron/out/trackingclass`), so it also follows changes made by other programs, within about 5 seconds. It selects the highlight colour in the stream and the object class that follow-me follows and announces. This needs a navq95_vision version that publishes `/neutron/out/classes`.

**Detection model.** The Vision page shows the model `vision_node` has loaded (`/neutron/out/model`) and offers the `-smart` YOLOv8 files that are in the model folder of navq95_vision. The choice is written into the `model:` line of `~/.config/navq95/vision.yaml`; it takes effect at the next start of the board or of `vision-bootup` (`sudo systemctl restart vision-bootup`). The page restarts nothing.

**mavlink-router editor.** The web service has no root rights. It writes the new file to `~/web/mavlink/request.conf`; `navq95-mavlink-apply.path` starts a root-owned copy of `mavlink_config.py` (`/usr/local/lib/navq95/`), which checks it, keeps the old file as `main.conf.bak` (the first one also as `main.conf.navq95.orig`), installs the new one and restarts `mavlink-router`. If the router does not start, the old file is restored. Saving is refused while PX4 is armed; if MAVROS reports no state, saving is allowed, so that a broken configuration can be repaired. `Log` folders must be below `/var/log/`. **Who knows the web password can change the MAVLink routing to the flight controller.** `uninstall` removes the helper and keeps the configuration and its backups.

**Follow-me.** The page edits `~/.config/navq95/follow.yaml` of the node `navq95_follow` of navq95_ros2: control on or off, detection, Kalman filter and tracking, speeds, yaw, height limits, camera and announcement (on or off and when again; the spoken text follows the tracking class), each within fixed limits. Comments in the file stay. The node reads the file itself and uses it only while offboard mode is not active. **These settings decide how the vehicle flies: who knows the web password can change them and can switch the control on.**

**RC switch.** The page configures the node `navq95_rc_switch` of navq95_ros2: RC channel (1 to 18; default 11, because PX4 on `compcom08` uses 1 to 10 for sticks and switches, 7 being the kill switch; the page warns about these), 2 way, 3 way or 6 position switch, the PWM thresholds and one action per position (execute a command, play a file from `~/audio/audiofiles`, say a text, set a PX4 flight mode). It writes `~/.config/navq95/rc_switch.json`; the node reads that file and reports on `/rc_switch/status`. **A command entered here runs on the board as the user of the web service: the web password gives access to everything that user can do without `sudo`.**

**RAM of the flight controller.** PX4 sends no memory values over MAVLink. While the PX4 page is open the web service runs `free` on the PX4 console `/dev/ttynsh`, at most every 10 s, never while PX4 is armed and not while another process of the same user has the console open.

**Recording (MediaMTX page).** The recorded files (the newest 500) are listed with date and size and can be downloaded after login; a file that is still being recorded is sent as far as it is written. Enable, streams, directory, retention, segment duration, format, file name, part duration and maximum part size; the defaults are those of MediaMTX 1.23, the directory is `~/recordings` (one subfolder per stream). Note the default retention of **1 day**: older segments are deleted. The web service hands the values to `navq95-mediamtx-apply.service`, which runs a root-owned copy of `mediamtx_record.py`: it changes only marked lines in `/usr/local/etc/mediamtx.yml` (backup `.bak` and `.navq95-record.orig`), creates the folders with the rights of the user and restores the file if MediaMTX does not keep running. MediaMTX reloads the file by itself; running streams stay. MediaMTX writes the recordings as root into folders of the user, so the user can delete them. The MediaMTX playback server is not configured here. `uninstall` keeps the recording settings and the recordings.

**Tested** with a second MediaMTX instance and a test stream (fMP4 and MPEG-TS, recording on and off without a restart) and the web routes against a copy of the configuration. The user confirmed on the board that saving, recording, the file list and the download work. A camera stream of the board needs about 2.7 GB per hour, so check the free space against the retention. **Not tested:** automatic deletion, a full disk.

**PX4 status texts** are collected from the start of the web service (the last 50). PX4 reports some health problems only as events, which MAVROS does not pass on; the sensor health tile covers part of that.

**Video.** The browser gets the stream by WebRTC directly from MediaMTX (`https://<board>:8889/neutron`, video on UDP 8189). For this the installer adds a marked block to `/usr/local/etc/mediamtx.yml` (original kept as `*.navq95-web.orig`) that switches WebRTC to HTTPS with the board certificate; `uninstall` removes it. **WebRTC on port 8889 then answers only over HTTPS.** Some browsers ask to accept the certificate for port 8889 separately: the page has a link for that. If navq95_vision is installed after the web interface, run this step again.

**Configuration.** `~/web/web.conf` (not overwritten, kept on uninstall): `port`, `http_port` (0 switches the redirect off), the groups of services to show and the stream of MediaMTX. Apply with `sudo systemctl restart web-bootup`.

**Operation.**

```bash
systemctl status web-bootup
journalctl -u web-bootup -f     # logins, tracking class and configuration changes
journalctl -u navq95-mavlink-apply   # applied mavlink-router configurations
```

**Security.** The service runs as the normal user; it may only bind the port below 1024 in addition. Sessions last 12 hours and end when the service restarts. After 5 wrong passwords an address is locked for 60 seconds. The page is reachable on every network of the board, a VPN included. **The password protects only this page:** RTSP (8554) and WebRTC (8889) of MediaMTX, also with HTTPS, and the other services of the board stay as open as before.

**Adding pages.** A handler in `files/web/server.py` (`GET_ROUTES` or `POST_ROUTES`), a block `page-<name>` and a menu link in `files/web/static/index.html`, and an entry in `PAGES` in `static/app.js`.

### Test results (2026-12-29)

Tested on `compcom08` with a test instance beside the installed services (port 8443, ROS domain 88, a second MediaMTX with HTTPS on port 18889, a second `vision_node`):

| Test | Result |
| --- | --- |
| Page and API without login | Login page; API answers 401 |
| Wrong and right password, lock after 5 wrong ones, logout | Works |
| Request with a foreign `Origin`, unknown class name | Rejected |
| Service states and ROS 2 node list | Shown |
| Tracking class set by the page and by `ros2 topic pub` | Page shows the class in use |
| MediaMTX with the board certificate | Answers over HTTPS, allows the web page's origin |
| Certificate module on a folder in `/tmp` | Created, shown, removed |

HTTP redirect (port 8080 in a test) and HTTPS with the board certificate from its own folder also work.

Installed on the board (same day, checked over SSH): the service runs on ports 443 and 80, shows the login page, answers 401 without login and redirects HTTP; the installer switched MediaMTX to HTTPS with the board certificate, and MediaMTX allows the origin `https://compcom08`; `vision_node` publishes its classes and tracking class.

Confirmed by the user in a browser: login, the page, the video and the pull-down menu work.

Pages added later the same day, tested with a test instance on port 8443: host name on the login page, MediaMTX stream list, PX4 values from MAVROS, parsed `mavlink-router` configuration, rejection of bad files, and the root helper on copies (install, refusal of a link, restore of the previous file). The layout was checked in a browser with sample data.

The pages were then installed on the board (checked over SSH): the service runs without restarts, `navq95-mavlink-apply.path` is active, the login page shows the host name and every API path answers 401 without login.

Saving the unchanged `mavlink-router` file from the page worked: the root helper installed it and restarted the router, the backups were made, and MAVROS was connected again.

Detection model on the Vision page (2026-12-30): listing the models on the board, writing the choice into a copy of `vision.yaml`, rejection of other names and `/neutron/out/model` read through the web ROS bridge from a test `vision_node` (ROS domain 77); the pull-down and the hint about the restart in a browser with sample data. Not tested: the choice on the installed page followed by a restart.

RC switch page and RAM, tested with a test instance: rejection of invalid settings, writing of the file (test home folder), live RC channels, `free` on the PX4 console; layout checked with sample data. The user confirmed that the MediaMTX and PX4 pages show the right values.

With the installed node: its status reaches the web service, and every action type written by the web code is accepted by the node.

The user confirmed that an action is triggered by the real switch after saving on the page.

**Not tested:** saving a changed `mavlink-router` configuration; restoring the previous file after a failed start of the real router; the refusal while PX4 is armed; PX4 status texts; the MediaMTX page with video; the start of the service after a reboot; `uninstall` of the web interface.

## VPN

`modules/70-vpn.sh` makes the board a WireGuard client (interface `wg0`, service `vpn-bootup.service`). The board kernel has no WireGuard module (`CONFIG_WIREGUARD` is not set), so `wg-quick` uses the userspace program `wireguard-go`. A WireGuard server must already exist; it is not set up by this repository.

```bash
bash modules/70-vpn.sh install
```

The step creates the private key on the board and prints the public key. Add that key as a peer on the server, then enter the board's VPN address, the server's public key and its endpoint (`host:port`). An empty address skips the configuration. The variables `VPN_ADDRESS`, `VPN_SERVER_KEY`, `VPN_ENDPOINT` and `VPN_ALLOWED` (default: the /24 of the IPv4 address and the /64 of the IPv6 address) can be used instead. An existing `/etc/wireguard/wg0.conf` is kept, and one that this installer did not write is not touched. To enter new values, remove the file and run the step again; the key stays.

**IPv6:** enter both addresses separated by a comma (`10.8.0.3/32, fd00:db8::3/128`) for IPv6 inside the tunnel, and `[address]:port` as endpoint to reach the server over IPv6. The board then needs IPv6 on its uplink.

Only traffic for the VPN network goes through the tunnel. **Every service of the board that listens on all addresses (SSH, web interface, MediaMTX and others) is reachable from the other VPN members.** Uninstall removes the service and keeps the configuration and the key.

Tested on `compcom08` (2026-12-29): after installation the service is enabled and active, `wireguard-go` runs, and another VPN member reaches the board (ping, TCP 22, 443, 8554 and 8889). **Not tested:** start after a reboot, `uninstall` on the board.

### MAVLink over the VPN

`modules/75-mavlink-vpn.sh` adds a UDP destination to `mavlink-router`, so the MAVLink stream of the flight controller also reaches a server in the VPN. It asks for the server address (IPv6 in brackets) and the UDP port, or takes them from `MAVLINK_SERVER` and `MAVLINK_PORT`. The server needs a UDP endpoint in server mode on that port.

```bash
MAVLINK_SERVER='[fd00:db8::1]' MAVLINK_PORT=14550 bash modules/75-mavlink-vpn.sh install
```

The block is marked in `/etc/mavlink-router/main.conf`; uninstall removes only that block. The first version of the file is kept as `main.conf.navq95-vpn.orig`.

### ROS 2 topics over the VPN

`modules/78-zenoh-vpn.sh` lets the Zenoh router of the board also connect to a Zenoh router in the VPN. A machine whose own router connects there sees the ROS 2 topics of the board (same `ROS_DOMAIN_ID`, `rmw_zenoh_cpp`). The module asks for the router address (`host:port`), or takes it from `ZENOH_ROUTER`. The address is stored only on the board, in a systemd drop-in of the router service that sets `ZENOH_CONFIG_OVERRIDE`.

```bash
bash ~/navq95_setup/modules/78-zenoh-vpn.sh install
bash ~/navq95_setup/modules/78-zenoh-vpn.sh status
```

- The image on `/neutron/out/image/compressed` is about 160 kB per frame. On the VPN link it is limited to 2 messages per second (`ZENOH_IMAGE_HZ`); the local rate does not change.
- No Zenoh access control is configured: a machine connected to that router can also publish to the board, including flight setpoints. Use only a VPN whose members you trust.
- The module restarts the router. Do this on the ground, not in flight.

## PX4 log upload

`modules/55-log-upload.sh` installs `log-upload-bootup.service`, which uploads the ULog files of PX4 to a [Flight Review](https://github.com/PX4/flight_review) server. It does nothing until it is enabled on the web page "Log upload".

```bash
bash modules/55-log-upload.sh install     # status, uninstall
bash modules/60-web.sh install            # the page with the settings
```

| Setting | Default | Meaning |
| --- | --- | --- |
| Log upload enabled | off | |
| After boot / at disarm | both on | When logs are searched. Uploads only run while PX4 is disarmed; after boot means the first time the service sees PX4 disarmed after its start; enabling the upload or changing the log directory searches again |
| Log server | empty | `http://` or `https://` address of Flight Review |
| Certificate fingerprint | empty | SHA-256 of a self-signed server certificate; only this certificate is accepted then. Without it the certificate is verified as usual |
| Description, feedback | `{date} {filename}`, empty | `{date}`, `{time}` (of the log) and `{filename}` are replaced |
| Email | empty | Passed to the server |
| Access | shared by link | *public* uploads a public flight report, *shared by link* a log that only its link shows |
| Log directory | `/px4/log` | PX4 on the board writes here; searched with all subfolders |
| Backup directory | `~/PX4_log_backup` | Uploaded logs are moved to `<backup>/<day of upload>/` |
| State topic | `/mavros/state` | `mavros_msgs/State` or, if `px4_msgs` is installed, `px4_msgs/VehicleStatus` |

A log is sent only when it has kept its size for 10 s and no process has it open. The upload counts as successful when the server returns a log id **and** its download of that log has the same size; only then the file is moved. A failed upload is tried again after 1, 2, 4, 8 and then every 15 minutes. Arming PX4 stops a running upload. The settings are stored in `~/.config/navq95/log_upload.json`.

**Tested** on `compcom08` against a Flight Review instance with copies of a real log and a simulated `mavros_msgs/State`: nothing is sent while disabled, armed or without state; both access settings; the upload after disarm from settings saved on the web page; retry while the server is unreachable; backup without overwriting; the certificate fingerprint check. **Not tested:** a real flight, the upload after a real reboot, HTTPS uploads to Flight Review, large logs, an upload stopped by arming.

## References

- [NavQ95 documentation](https://nxp-robotics.github.io/robotics-docs/platforms/mr-navq95/index.html)
- [NXP Robotics SDK](https://github.com/NXP-Robotics/robotics-sdk)
- [MR-NAVQ95 design files](https://github.com/NXP-Robotics/MR-NAVQ95)

## Contributors

- dk7xe - Gerald Peklar (author, copyright holder)
- Claude (Anthropic), AI assistant: co-wrote scripts and documentation

## License

BSD 3-Clause, see [LICENSE](LICENSE). Sources used and the licenses of the tools are listed in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
