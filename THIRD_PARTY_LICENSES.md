# Third-party sources and licenses

This repository is licensed under the [BSD 3-Clause License](LICENSE). Checked 2026-12-23; WireGuard entries 2026-12-29.

## Generated audio

`files/boot-audio/audiofiles/bootup.mp3` is speech computed by eSpeak NG (GPL-3.0) and processed with `ffmpeg` (`tools/make-bootup-mp3.ps1`). It contains no eSpeak NG program code; per the [GNU GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html#GPLOutput), the output of a GPL program is in general not covered by the GPL. This is not legal advice. Versions of this file in earlier commits were made with a Microsoft Windows voice and are not covered by the BSD license.

`files/boot-audio/audiofiles/siren.mp3` is computed by `ffmpeg` from a formula (`tools/make-siren-mp3.sh`); no recording is used.

## Sources used to write files in this repository

| Source | License | Used for |
| --- | --- | --- |
| `ucm2/NXP/wm8962.conf` on the board image (NXP BSP) | No license header in the file; origin not verified. It is not part of the upstream [alsa-ucm-conf](https://github.com/alsa-project/alsa-ucm-conf), which is BSD-3-Clause. | `files/audio/navq95-outputs.conf` follows its structure for the speaker and headphone devices |
| [ROS 2 documentation](https://github.com/ros2/ros2_documentation), "Ubuntu (deb packages)", (c) Open Robotics and contributors | CC BY 4.0 | Installation steps in `modules/35-ros2.sh`, adapted into a script |
| `zenoh-router-standalone.service` found on the board, from a separate project | Unknown, no license header seen | `files/ros2/ros2-zenoh-router.service` is a shorter unit with the same ordering and alias |
| [NXP Robotics documentation](https://github.com/NXP-Robotics/robotics-docs) | Apache-2.0 | Hardware and network facts in `README.md` |
| [MR-NAVQ95 design files](https://github.com/NXP-Robotics/MR-NAVQ95) (`pinout.yaml`), (c) NXP | Solderpad Hardware License 2.1 | Connector and codec facts in `README.md` |
| [NXP Robotics SDK](https://github.com/NXP-Robotics/robotics-sdk) | Apache-2.0 | Reference only |
| [ARK RemoteIDTransmitter](https://github.com/ARK-Electronics/RemoteIDTransmitter), (c) ARK Electronics | MIT | `files/remote-id/config.toml` follows its sample file; `modules/50-remote-id.sh` builds a fork of it |

## Software called at run time

These programs and packages are installed on the board and run by the scripts. None of their code is included here, so their licenses do not change the license of this repository.

| Software | License | Source of the statement |
| --- | --- | --- |
| alsa-utils (`amixer`, `speaker-test`) | GPL-2.0, LGPL-2.0+ | Board copyright file |
| mpg123 (`libmpg123`) | LGPL-2.1 | Board copyright file |
| FFmpeg | LGPL-2.1+, MIT (Expat), BSD; builds can include GPL parts | Board copyright file |
| eSpeak NG | GPL-3.0 | Upstream `COPYING` |
| PipeWire | LGPL-2.0+/2.1+, GPL-2.0 parts | Board copyright file |
| WirePlumber | MIT | Board copyright file |
| ROS 2 Jazzy (`ros-jazzy-ros-base`) | Apache-2.0 (meta package; its dependencies have their own licenses) | `package.xml` |
| `rmw_zenoh_cpp` | Apache-2.0, BSD | `package.xml` |
| `zenoh_cpp_vendor` | Apache-2.0 | `package.xml` |
| MAVROS (`ros-jazzy-mavros`, `ros-jazzy-mavros-extras`) | GPL-3.0, LGPL-3.0 or BSD (triple-licensed) | Upstream `LICENSE.md` |
| `ros2-apt-source` | Apache-2.0 | Board copyright file |
| `mavlink-router` | Apache-2.0 | Upstream `LICENSE` |
| WireGuard tools (`wg`, `wg-quick`) | GPL-2.0 | Upstream `COPYING` |
| `wireguard-go` | MIT | Upstream `LICENSE` |
| OpenSSL (`openssl`, creates the web certificate) | Apache-2.0 | Upstream `LICENSE.txt` |
| Python 3 standard library (web server) | PSF-2.0 | Upstream `LICENSE` |
| [PyYAML](https://pyyaml.org/) (`python3-yaml`), (c) Kirill Simonov and Ingy dot Net | MIT License | Imported by the web interface and its MediaMTX helper; installed with ROS 2, not copied |
| GeographicLib tools | MIT (Expat) | Board copyright file |
| MAVSDK 3.12.0 (library on the board image, headers from the release package) | BSD-3-Clause | Upstream `LICENSE.md` |
| BlueZ (`libbluetooth3`, `libbluetooth-dev`) | GPL-2+, LGPL-2.1+ | Board copyright file |
| opendroneid-core-c (submodule of the transmitter) | Apache-2.0 | Upstream `LICENSE` |

`modules/45-mavros.sh` downloads GeographicLib model data (geoid EGM96, gravity EGM96, magnetic EMM2015) with the MAVROS script at install time. The data is not included in this repository; its terms have not been checked.

Standard operating system tools (bash, systemd, OpenSSH, apt and similar) are not listed.
