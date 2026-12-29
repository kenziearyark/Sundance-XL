# Hardware Compatibility Matrix (Sundance-XL)

States follow the project standard (no feature is marked tested/functional based on compilation or emulation alone):
- `Not investigated`
- `Investigated`
- `Implemented`
- `Builds successfully`
- `Boots successfully`
- `Tested on real hardware`
- `Fully functional`

## Target Devices

| Device | Board | BDID | Priority | Kernel Group | Boot Chain (iBSS/iBEC/DT) | Patched Kernel (stage1-3) | SSHRD (`16A366`) | RootFS (6.1.3 iPad) | Real Hardware |
|---|---|---|---|---|---|---|---|---|---|
| `iPad4,1` (iPad Air Wi-Fi) | `J71AP` | `0x10` | **P1 (Wi-Fi)** | `j71` | Builds successfully | Builds successfully | Builds successfully | Builds successfully | Not tested (no device attached) |
| `iPad4,4` (iPad mini 2 Wi-Fi) | `J85AP` | `0x0a` | **P1 (Wi-Fi)** | `j85` | Builds successfully | Builds successfully | Builds successfully | Builds successfully | Not tested (no device attached) |
| `iPad4,7` (iPad mini 3 Wi-Fi) | `J85mAP` | `0x32` | **P1 (Wi-Fi)** | `j85m` | Builds successfully | Builds successfully | Builds successfully | Builds successfully | Not tested (no device attached) |
| `iPad4,2` (iPad Air Cellular) | `J72AP` | `0x12` | P2 (Cell.) | `j71` | Builds successfully | Builds successfully | Implemented | Implemented (baseband deferred) | Not tested (no device attached) |
| `iPad4,3` (iPad Air China Cell.) | `J73AP` | `0x14` | P2 (Cell.) | `j71` | Builds successfully | Builds successfully | Implemented | Implemented (baseband deferred) | Not tested (no device attached) |
| `iPad4,5` (iPad mini 2 Cellular) | `J86AP` | `0x0c` | P2 (Cell.) | `j85` | Builds successfully | Builds successfully | Builds successfully | Builds successfully (Wi-Fi-first; baseband deferred) | DFU verified (`05ac:1227`, `BDID:0x0c`); `gaster pwn` reached `Stage: PATCH` once on AMD Ryzen `xhci_hcd`, blocked before SSHRD boot |
| `iPad4,6` (iPad mini 2 China Cell.) | `J87AP` | `0x0e` | P2 (Cell.) | `j85` | Builds successfully | Builds successfully | Implemented | Implemented (baseband deferred) | Not tested (no device attached) |
| `iPad4,8` (iPad mini 3 Cellular) | `J86mAP` | `0x34` | P2 (Cell.) | `j85m` | Builds successfully | Builds successfully | Implemented | Implemented (baseband deferred) | Not tested (no device attached) |
| `iPad4,9` (iPad mini 3 China Cell.) | `J87mAP` | `0x36` | P2 (Cell.) | `j85m` | Builds successfully | Builds successfully | Implemented | Implemented (baseband deferred) | Not tested (no device attached) |
| `iPhone6,1` (iPhone 5s GSM, ref.) | `N51AP` | `0x00` | Upstream | `n51` | Builds successfully (upstream) | Builds successfully (upstream) | Builds successfully (upstream) | Builds successfully (upstream) | See `docs/STATUS.md` |

> [!NOTE]
> All `Builds successfully` entries above reflect code-level, `img4tool`/signature, DSC idempotency, LaunchDaemon/symlink, tar/manifest, and Unicorn-emulation checks on Linux. No physical A7 iPad has booted the SSH ramdisk or iOS 6.1.3 yet.

## Subsystem Breakdown (A7 iPads)

| Subsystem | iPad Air (`J71`/`J72`/`J73`) | iPad mini 2 (`J85`/`J86`/`J87`) | iPad mini 3 (`J85m`/`J86m`/`J87m`) | Notes |
|---|---|---|---|---|
| Kernel & 4K userland | Builds successfully | Builds successfully | Builds successfully | Core kernel byte-identical to `n51`; stage1-3 audited (`0` suspicious) & Unicorn-verified (`j85` split cave fixed) |
| Boot chain (`iBSS`/`iBEC`/`DT`) | Builds successfully (all 3) | Builds successfully (all 3) | Builds successfully (all 3) | All 9 boards verified `img4tool` OK; `radar_20804515=0 -use_hwpagesize`, `rd=md0`/`rd=disk0s2`, strict `CPID`+`BDID`+`MODEL` check |
| SSH ramdisk (`16A366`) | Builds successfully (`J71`) | Builds successfully (`J85`, `J86`) | Builds successfully (`J85m`) | 7 IMG4s each verified `img4tool` OK; `iBEC.check`=`nand-readonly=1`, `iBEC.install`=`nand-enable-reformat=1` |
| POSIX shell & OpenSSH | Builds successfully (`J71`) | Builds successfully (`J85`, `J86`) | Builds successfully (`J85m`) | `bash`, `sh`, coreutils, `sshd`, `sshd-keygen-wrapper`, `sftp-server`, `pam.d/sshd` extracted from `skeuse-overlay.tar` |
| Display (2048x1536 eDP) | Implemented | Implemented | Implemented | `lcd,edp`, `artwork-device-idiom=pad`, `IOMFB sMethods[8]` patched per kernel group |
| Multitouch | Builds successfully (`J71`) | Builds successfully (`J85`, `J86`) | Builds successfully (`J85m`) | `J71`/`J85`/`J86`/`J85m.mtprops` staged with `DisablePowerForUILock=True` + `libA5sTouch.dylib` |
| GPU (A7 `AGXGLDriver` / GLES2) | Builds successfully | Builds successfully | Builds successfully | `AGXGLDriver` (1284 refs OK), `libGPUSupportMercur1` (9 refs OK), `a5s_glcd`, `AGXCompilerCore` |
| Hardware Video (VXD393/VXE380) | Builds successfully | Builds successfully | Builds successfully | `H264H6`/`MP4VH6`/`H264H4.videoencoder` + `H264H4`/`MP4VH4` front doors |
| Wi-Fi (`BCM4324B5`) | Builds successfully (`syrah`) | Builds successfully (`vidal`, `seyval`) | Builds successfully (`villardA`) | `wifi/4324b5` (19 Air/mini 2, 9 mini 3), patched `wifiFirmwareLoaderLegacy` (`[0x5858, 0x58b8]`), `a5s_wifi_link`/`dhcp` |
| Bluetooth (`BCM4324B5`) | Builds successfully (`Syrah`; `j72`/`j73`=`Dureza`) | Builds successfully (`Vidal`; `j86`/`j87`=`Seyval`) | Builds successfully (`Vidal`; `j86m`/`j87m`=`Seyval`) | Resolved dynamically via `extract_bluetool_hcd.py` with pinned SHA-256 hashes; defaults to `MUR` pending hardware check |
| Audio (`cs42l81` + amps) | Builds successfully (`J71` 47 files) | Builds successfully (`J85`/`J86` 47 files) | Builds successfully (`J85m` 47 files) | `VirtualAudio` `P103` -> `J71`/`J85`/`J86`/`J85m`; Air: `cs42l81` (+MAX98711 on `j71`); mini: `cs42l81` + 2x `cs35l19` |
| Cameras (`H6ISP`, no torch) | Builds successfully (`J71`) | Builds successfully (`J85`, `J86`) | Builds successfully (`J85m`) | `OV5690` (`6221`/`6222`), `OV9760`, `OV9762`, `adc-athena.bin`, 720p cap, exact DT `sensor-type` |
| M7 Oscar (accel/gyro/compass) | Builds successfully | Builds successfully | Builds successfully | `uart4` + `CoreMotionOscarFirmware.image` + `a5s_oscar`; `CompassPlugIn.plugin` removed |
| ALS / Prox (`ct819` / `ad7147a`) | Investigated | Investigated | Investigated | Dual bus on Air (`i2c0`/`i2c3`), single on mini (`i2c3`); needs real hardware test |
| Buttons & Smart Cover Hall sensor | Investigated | Investigated | Investigated | `hall-effect-sensor=True` in caps; needs real hardware test |
| Battery / Charger (`d2089` / `k48`) | Investigated | Investigated | Investigated | Needs real hardware verification |
| Sleep / Wake | Investigated | Investigated | Investigated | Needs real hardware verification |
| USB & SSH / IPA install | Builds successfully | Builds successfully | Builds successfully | `libA5sInstall`, `libA5sLockbot`, `libSkeuSELockdownShim`, `sshd`; needs real hardware test |
| Safari (`skeuse_webd2`) | Builds successfully | Builds successfully | Builds successfully | `skeuse_webd2`, `skeuse_tlsd`, `libA5sSafari`, `MobileSafari` `LSEnvironment`; `libSkeuSESafari.c` has `320x460`/`640x920` zero-bounds fallback to check on hardware |
| Global `libSkeuSECompat.dylib` | Deferred | Deferred | Deferred | `com.skeuse.substrate.plist` intentionally deferred until hardware test (`skeuse_model5.c` spoofs `iPhone5,1`/`N41AP`) |
| Touch ID (`Mesa`) | N/A | N/A | Investigated | `spi3` Mesa present only on `J85m`/`J86m`/`J87m` |
| Cellular (Baseband) | N/A (`J71`), Investigated (`J72`/`J73`) | N/A (`J85`), Investigated (`J86`/`J87`) | N/A (`J85m`), Investigated (`J86m`/`J87m`) | Deferred until Wi-Fi-first boot succeeds |

## Known Limitations & Security Notice

- **Tethered boot only:** Every power-off requires DFU + `gaster pwn` + computer to boot (untethered is not possible).
- **Weak security:** Code signing enforcement is disabled (`cs_enforcement_disable=1`, `amfi_get_out_of_my_way=1`), sandbox hooks are bypassed, and the SEP-less `AppleKeyStore` stub only obfuscates keychain items. Default `root`/`mobile` password matches legacy iOS (`alpine`). Do not store real accounts or sensitive data.
- **GUI:** `gui/ios6gui.py` still targets upstream `iPhone6,1` paths; use `DEVICE=<model>` CLI commands (see `device/ipad/README.md`).
- **No physical iPad booted yet:** Real-hardware DFU testing was attempted on `iPad4,5` (`J86AP`, `BDID:0x0c`), zero bytes written to the device. Blocked by `gaster pwn` `Stage: SETUP` timing on AMD Ryzen 9 5900HX `xhci_hcd` (awaiting a plain USB 2.0 hub or Intel Linux live USB / Mac host + reliable USB-A→Lightning cable). See [docs/WORKLOG.md](WORKLOG.md).
