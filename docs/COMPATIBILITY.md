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
| `iPad4,5` (iPad mini 2 Cellular) | `J86AP` | `0x0c` | P2 (Cell.) | `j85` | Builds successfully | Builds successfully | Boots successfully (`16A366`) | Builds successfully (Wi-Fi-first + JB/Cydia; baseband deferred) | **Boots to iOS 6.1.3 Home Screen!** GPU + landscape rotation + Wi-Fi + M7 Oscar + rear camera + USB SSH + Cydia/dpkg/apt-get verified live |
| `iPad4,6` (iPad mini 2 China Cell.) | `J87AP` | `0x0e` | P2 (Cell.) | `j85` | Builds successfully | Builds successfully | Implemented | Implemented (baseband deferred) | Not tested (no device attached) |
| `iPad4,8` (iPad mini 3 Cellular) | `J86mAP` | `0x34` | P2 (Cell.) | `j85m` | Builds successfully | Builds successfully | Implemented | Implemented (baseband deferred) | Not tested (no device attached) |
| `iPad4,9` (iPad mini 3 China Cell.) | `J87mAP` | `0x36` | P2 (Cell.) | `j85m` | Builds successfully | Builds successfully | Implemented | Implemented (baseband deferred) | Not tested (no device attached) |
| `iPhone6,1` (iPhone 5s GSM, ref.) | `N51AP` | `0x00` | Upstream | `n51` | Builds successfully (upstream) | Builds successfully (upstream) | Builds successfully (upstream) | Builds successfully (upstream) | See `docs/STATUS.md` |

> [!NOTE]
> Live hardware verification currently covers `iPad4,5` (`J86AP`, `BDID:0x0c`, 32 GB) booted via a USB 2.0 extender. All `j71`/`j85`/`j86`/`j85m` staged rootfs images need a full `DEVICE=iPad4,x ./build-rootfs.sh` rebuild before any future reflash so they include the latest `port_rootfs_ipad.py` fixes (`cc_fips_test`, `stdMuxPTPEthValIDA`, `AdditionalLanguages.plist`, `GLEngin1.bundle` symlink), new A7 GPU stack (`a5s_gl_rowbytes.c`, `a5s_ca_flush.c`), `GL_APPLE_tile_order_rot` fix, and automatic Cydia jailbreak bootstrap.

## Subsystem Breakdown (A7 iPads)

| Subsystem | iPad Air (`J71`/`J72`/`J73`) | iPad mini 2 (`J85`/`J86`/`J87`) | iPad mini 3 (`J85m`/`J86m`/`J87m`) | Notes |
|---|---|---|---|---|
| Kernel & 4K userland | Builds successfully | Builds successfully | Builds successfully | Core kernel byte-identical to `n51`; stage1-3 audited (`0` suspicious) & Unicorn-verified (`j85` split cave fixed) |
| Boot chain (`iBSS`/`iBEC`/`DT`) | Builds successfully (all 3) | Builds successfully (all 3) | Builds successfully (all 3) | All 9 boards verified `img4tool` OK; `radar_20804515=0 -use_hwpagesize`, `rd=md0`/`rd=disk0s2`, strict `CPID`+`BDID`+`MODEL` check |
| SSH ramdisk (`16A366`) | Builds successfully (`J71`) | Builds successfully (`J85`, `J86`) | Builds successfully (`J85m`) | 7 IMG4s each verified `img4tool` OK; `iBEC.check`=`nand-readonly=1`, `iBEC.install`=`nand-enable-reformat=1` |
| POSIX shell & OpenSSH | Builds successfully (`J71`) | Builds successfully (`J85`, `J86`) | Builds successfully (`J85m`) | `bash`, `sh`, coreutils, `sshd`, `sshd-keygen-wrapper`, `sftp-server`, `pam.d/sshd` extracted from `skeuse-overlay.tar` |
| Display (2048x1536 eDP) | Implemented | Implemented | Implemented | `lcd,edp`, `artwork-device-idiom=pad`, `IOMFB sMethods[8]` patched per kernel group |
| Multitouch | Builds successfully (`J71`) | Builds successfully (`J85`, `J86`) | Builds successfully (`J85m`) | `J71`/`J85`/`J86`/`J85m.mtprops` staged with `DisablePowerForUILock=True` + `libA5sTouch.dylib` |
| GPU (A7 `AGXGLDriver` / GLES2) | Builds successfully | Tested on real hardware (`J86`) | Builds successfully | Full iOS 10 GLES stack (`OpenGLES`/`OpenGLE1`/`GLEngin1`/`IOAccelerat10`/`AGXGLDriver`/`libGFXShar10`/`libGLProgrammabilit1`) + dynamic `a5s_gl_rowbytes.c` & `a5s_ca_flush.c` + `CA_DISABLED_EXTENSIONS=GL_APPLE_tile_order_rot` (fixes `y=1536` landscape split); `2048x1536` crisp & fast on `iPad4,5` |
| Jailbreak (Cydia 1.1.30 + APT/dpkg) | Builds successfully (needs rebuild) | Tested on real hardware (`J86`) | Builds successfully (needs rebuild) | Auto-bundled by `build-rootfs.sh` via `device/ipad/build_jb_bootstrap.py` + `jb_packages.json` (37 MD5-pinned Telesphoreo debs incl. `rtadvd`); live `firmware.sh`, `uicache`, `apt-get update`, `apt-get install`, `apt-get check` passed on `iPad4,5` |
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
| Apple ID (Anisette + GSA 2FA) | Builds successfully (opt-out `NO_APPLEID=1`) | Tested on real hardware (`J86`: App Store sign-in OK, iCloud `400`) | Builds successfully (opt-out `NO_APPLEID=1`) | `com.sundance.{adid10,akd10,gsad}` + `SundanceAppleID.{dylib,plist}` (`Executables`-only) + pinned Apple Root CA (RFC 5280 AIA chasing) + `fairplayd.P102` `aes_bb8` `stage3` kernel patch. Live `iPad4,5` passed `adi.pb` provisioning, `AKD=OK`, full GrandSlam SRP-6a + 2FA + PET extraction, and **App Store / iTunes & App Stores 2FA sign-in** (after fixing `SignInResponse userName` selector + stripping trailing `/` from `auth.itunes.apple.com/auth/v1/native/fast/`). `Settings -> iCloud` stops at `setup.icloud.com/setup/login_or_create_account` `HTTP 400` (`absinthed` returns `-42052` after `product-id`; `qualify/cert?ver=P3.13.0` certs expired 2014/2019). Free app download & `iMessage`/`FaceTime` (`IMDAppleIDRegistrationCenter`) still pending user testing |
| Global `libSkeuSECompat.dylib` | Deferred | Deferred | Deferred | `com.skeuse.substrate.plist` intentionally deferred until hardware test (`skeuse_model5.c` spoofs `iPhone5,1`/`N41AP`) |
| Touch ID (`Mesa`) | N/A | N/A | Investigated | `spi3` Mesa present only on `J85m`/`J86m`/`J87m` |
| Cellular (Baseband) | N/A (`J71`), Investigated (`J72`/`J73`) | N/A (`J85`), Investigated (`J86`/`J87`) | N/A (`J85m`), Investigated (`J86m`/`J87m`) | Deferred until Wi-Fi-first boot succeeds |

## Known Limitations & Security Notice

- **Tethered boot only:** Every power-off requires DFU + `gaster pwn` + computer to boot (untethered is not possible).
- **Weak security:** Code signing enforcement is disabled (`cs_enforcement_disable=1`, `amfi_get_out_of_my_way=1`), sandbox hooks are bypassed, and the SEP-less `AppleKeyStore` stub only obfuscates keychain items. Default `root`/`mobile` password matches legacy iOS (`alpine`). Do not store real accounts or sensitive data.
- **GUI:** Native GTK 4 + libadwaita launcher (`./sundance-xl` / `gui/sundance_xl_gui.py`) supports all 10 device profiles and one-click tethered boot; legacy `gui/ios6gui.py` (`USE_QT=1`) still targets upstream `iPhone6,1` paths.
- **Live hardware status:** `iPad4,5` (`J86AP`, `BDID:0x0c`) cold-booted cleanly into native iOS 6.1.3 (`10B329`) on the repacked `fairplayd.P102` `stage3` kernel via a USB 2.0 extender with hardware A7 GPU acceleration (portrait + landscape fixed), Wi-Fi, M7 Oscar, rear camera, USB SSH, Cydia 1.1.30 (`apt-get check` clean), Veteris `4.2.3` (fixed via unslid `libmacho _NXGetLocalArchInfo -> 0x3afe837c` in `patch_dsc_613.py`), and working **App Store / iTunes & App Stores 2FA Apple ID sign-in** (`com.sundance.{adid10,akd10,gsad}` + `SundanceAppleID.dylib`). Secondary items still open: `Settings -> iCloud` (`setup.icloud.com/setup/login_or_create_account` returns `HTTP 400` because iOS 6.1.3 `absinthed` returns `-42052` after `product-id` and `qualify/cert?ver=P3.13.0` certs expired in 2014/2019), free app download / `fairplayd.P102` purchase test, `iMessage`/`FaceTime` (`IMDAppleIDRegistrationCenter`) test, full `DEVICE=iPad4,x ./build-rootfs.sh` rebuild before any future reflash, `iCloud Drive`/`ubd` sync (upstream Skeuse incomplete), `mediaserverd` crash (`0xf000004c`), `ReportCrash` crash (`ReportCrash+0xf61a`), `skeuse_tlsd`/`skeuse_webd2` DSC64 mapping warnings, Safari `.mobileconfig` handoff, full audio/BT/sleep-wake tests, and optional cellular support. See [docs/WORKLOG.md](WORKLOG.md).
