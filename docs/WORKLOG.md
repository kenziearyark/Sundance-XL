# Sundance-XL Engineering Worklog

Chronological handoff log so any engineer or AI can resume cleanly with full context.

## 2026-12-29 — Phase 1: Environment, Repo Audit, Firmware & Kernel Analysis

### Workspace & Tools
- Repo: `/home/kenzie/Projects/Sundance-XL` (`origin`: `https://github.com/kenziearyark/Sundance-iPad.git`, base commit `6b1b32e`).
- Diff vs `https://github.com/RosemGuy/Sundance` (cloned to scratch): identical code; only `README.md`, `docs/img/logo*`, and `gui/logo.png` differed (`README.ru.md` removed).
- Reference `KiwiOnGit/Skeuse` cloned to scratch and copied to `third_party/Skeuse` (HEAD `fbdb7b0`, tag `v1.3.1`).
- Release files downloaded (gitignored):
  - `release/skeuse-overlay.tar` (v1.2.9, 24 MB)
  - `work/release/skeuse-kernel.delta` (v1.2.9, 216 KB)
- Python venv created at `venv/` with `pyimg4==0.8.9`, `remotezip`, `numpy`, `capstone`, `unicorn`, `zstandard`.
- Toolchains installed (gitignored): `third_party/theos` (L1ghtmann `iOSToolchain-x86_64` clang 11.1.0 + `iPhoneOS16.5.sdk`, SHA-256 verified) and `third_party/Legacy-iOS-Kit` (pinned rev `63179c3b4fe9d070bb0026f76feff8e763d1f37d`).
- Local IPSWs verified against Apple SHA-1:
  - `ipsw/iPad_64bit_10.2.1_14D27_Restore.ipsw`: `b0fd88bff3878b2ffc35ffed439a6f2961c7c074`
  - `ipsw/iPad3,5_6.1.3_10B329_Restore.ipsw`: `e2765c0d546a0edb21241aeb56c53dbfe6c1f684`

### Authoritative Verification of Devices, Keys & Kernels
- Verified all 9 A7 iPads via `api.ipsw.me/v4/device/<id>` and `BuildManifest.plist` (`iPad_64bit_10.2.1_14D27` for `iPad4,1..4,6`, `iPad_64bit_TouchID_10.2.1_14D27` via `remotezip` for `iPad4,7..4,9`).
- Verified ALL required public decryption keys exist on `LukeZGD/Legacy-iOS-Kit-Keys` (commit `033cbc09511de587e1ea4255e26662be543cbb51`):
  - `iPad4,1..4,9` `14D27` iBSS & iBEC: ALL present.
  - `iPad4,1`, `iPad4,4`, `iPad4,7` `16A366` (iOS 12.0 SSH ramdisk) iBSS & iBEC: ALL present.
  - `iPad3,4`, `iPad3,5`, `iPad3,6` `10B329` (iOS 6.1.3) RootFS, RestoreRamdisk, DeviceTree, Kernelcache, iBSS, iBEC: ALL present.
- Extracted firmware assets to `work/fw/`, decompressed raw kernels + KPP to `work/raw/` and `work/v2/`:
  - `j71`==`j72`==`j73` SHA-256 `306051535b0f0b5edf2fc88aa802a88e10528d8d3b1bef77ba70e2db6935aa1c`, raw `23,642,112` + KPP `28,672`.
  - `j85`==`j86`==`j87` SHA-256 `5841e486c1c5b206b2559ce90b462400d0771a2e8b89e3c251f100ae00e7acc5`, raw `23,642,112` + KPP `28,672`.
  - `j85m`==`j86m`==`j87m` SHA-256 `b7705c8335ae843bf165e52c97ebf91f397ecb739c1dc1525247dc5a088d749a`, raw `23,986,176` + KPP `28,672`.
- Core kernel (`0x0..0x538000`) differs from `n51` ONLY in 28 Mach-O header words (`0x8c8..0xc20`).
- RootFS extracted (intermediate DMGs deleted):
  - `work/rootfs/ios6_ipad` (`iPad3,5` 6.1.3, 49,527 entries, `ios6_ipad_owners.json`)
  - `work/rootfs/ios10_ipad` (`iPad_64bit` 10.2.1, 123,401 entries)
- Key architectural decision: Apple never shipped iOS 6.1.4 for iPads. Native **iOS 6.1.3 (`10B329`)** is used instead of Skeuse's iPhone 6.1.4 overlay (`release/skeuse-overlay.tar` supplies only 8 cross-platform shims/TLS/daemon files + `dyld64` delta).

## 2026-12-29 — Phases 2–5: Implementation, Builds & Automated Validation

### Added Files
- `device/profiles.py` — single source of truth for all 10 A7 targets (`iPhone6,1` + `iPad4,1..4,9`), with CLI `list`, `json`, `get`, `match-irecovery [EXPECTED_MODEL]`.
- `tools/port_kernel_a7.py` — unified A7 kernel delta porter fixing `port_fine.py`'s split-cave misalignment on `j85` (`0x136e8c0` splits into `0xa77040` 2688B + `0x117f040` 2836B, `109 -> 110` runs).
- `tools/make_kernel_a7.py` — parameterized stage1/stage2/stage3 builder with dynamic `IOMFB sMethods[8]`, vsync cave, and `AppleSEPKeyStore` discovery plus Unicorn emulation verification (`0..63`, `0x100..0x13f`).
- `tools/audit_refs_a7.py` — parameterized reference auditor.
- `device/ipad/patch_dsc_613.py` — idempotent, disassembly-verified non-16K patcher for `iPad3,5` 6.1.3 `dyld_shared_cache_armv7s` (79 changes including repurposed `P103` board-ID slots; refuses non-iPad models).
- `device/ipad/port_rootfs_ipad.py` — native iPad 6.1.3 rootfs stager using `device/profiles.py`, exact BlueTool `BCM4324B5` HCD offsets (`Syrah`, `Dureza`, `Vidal`, `Seyval`), `.mtprops` with `DisablePowerForUILock`, M7 Oscar, `AGXCompilerCore`, GPU/video/camera, `VirtualAudio`/`locationd` board-ID patching, `MobileSafari.app/Info.plist` `LSEnvironment`, `patch_dsc64_xpc6.py`, OTA block, and Wi-Fi-only capability/CommCenter stripping.
- `tools/test_a7_port.py` — 6-part automated validation suite.
- `docs/PORT_PLAN.md`, `docs/COMPATIBILITY.md`, `docs/WORKLOG.md`, `device/ipad/README.md`.

### Modified Files
- `device/build_gpu.py` (`COMPAT_DYLIB` override), `device/build_video.py` (optional `VIDEO_ALSO_H4=1`), `device/build_camera.py` (`[MODEL]`/`DEVICE` arg with `OV5690` setfiles and exact DT `sensor-type`).
- `tools/fwkeys.py` (`--device MODEL|BOARD`), `tools/sshrd.sh` (dynamic `RestoreRamDisk` discovery via `BuildManifest.plist` / `remotezip`, `boot/ssh/<board>/`).
- `prepare.sh`, `build-iboot.sh`, `build-kernel.sh`, `build-rootfs.sh`, `boot-ios6.sh`, `boot-ssh.sh`, `flash-ios6.sh`, `disk-check.sh`, `ios6` — parameterized for `DEVICE` with strict `CPID`+`BDID`+`MODEL` / `hw.machine` checks, `pad`-specific `flash-ios6.sh` `xxd` checks, destructive `ERASE` confirmation, and preserved `iPhone6,1` (`n51`) paths.
- `README.md` — corrected inaccurate starting-repo claims (`iOS 6.1.4 / Tested only for iPad4,5`) to reflect actual repo state.

### Fixes Made During Verification
- Removed duplicate dead `WIFI_ONLY_STRIP_CAPS` tuple in `device/ipad/port_rootfs_ipad.py`.
- Added `LSEnvironment.DYLD_INSERT_LIBRARIES = /usr/lib/libSkeuSECompat.dylib` to `Applications/MobileSafari.app/Info.plist` in `device/ipad/port_rootfs_ipad.py` so `libSkeuSESafari` and `libA5sSafari.dylib` actually load in MobileSafari without enabling global `com.skeuse.substrate.plist` injection prematurely (`libSkeuSECompat.dylib` keeps iPhone-specific `skeuse_model5.c` and `skeuse_sbfix.c` code; global injection is deferred until hardware testing).

### Completed Builds & Verified Results (updated)
- **All 9 A7 iPad boot chains & patched kernels (`boot/{j71,j72,j73,j85,j86,j87,j85m,j86m,j87m}/`):** `iBSS.img4`, `iBEC.img4` (`rd=md0`), `iBEC.full.img4` (`rd=disk0s2`), `DeviceTree.img4`, `kernel.stage{1,2,3}.{im4p,img4}` all built with `radar_20804515=0 -use_hwpagesize` and verified via `img4tool` + KPP round-trip (`0` suspicious refs, Unicorn AKS OK).
- **All 3 Wi-Fi iPad iOS 12.0 (`16A366`) SSH ramdisks (`boot/ssh/{j71,j85,j85m}/`):** 7 IMG4s each (`iBSS`, `iBEC.check`, `iBEC.install`, `DeviceTree`, `Trustcache`, `Kernelcache`, `RestoreRamdisk`), all verified via `img4tool` + boot-args (`nand-readonly=1` / `nand-enable-reformat=1`).
- **TouchID IPSW downloaded & extracted:** `ipsw/iPad_64bit_TouchID_10.2.1_14D27_Restore.ipsw` (SHA-1 `382cdac23ed5bb617ef99b2cc583e89d7cee585d` OK), extracted to `work/rootfs/ios10_ipad_touchid` (124,871 entries, intermediate DMG deleted).
- **Static audit & firmware-inspection fixes (commits `2637882`, `13391ff`, and final commit):**
  - Decoded `BlueTool` ARM64 disassembly directly: fixed `iPad4,3` (`j73`) → `Dureza` and `iPad4,6` (`j87`) → `Seyval`.
  - Discovered TouchID `ios10_ipad_touchid` has NO `"Villard"` HCDs (`iPad4,7` → `Vidal`, `iPad4,8`/`4,9` → `Seyval`, shifted offsets `0x4b82a6`..`0x503745` with identical SHA-256) and uses `J85m`/`J86m`/`J87m` for `.mtprops` and `Audio/Tunings`. Added `device/ipad/extract_bluetool_hcd.py` and switched `port_rootfs_ipad.py` to dynamic offset resolution with pinned SHA-256 verification.
  - Caught missing `/bin/sh`, coreutils, and OpenSSH daemon in `--no-jb` `stage_j71` (which would have crash-looped `com.a5s.wifi-dhcp.plist` and left SSH unavailable); added full cross-platform POSIX shell/coreutils + OpenSSH (`sshd`, `sshd-keygen-wrapper`, `sftp-server`, `pam.d/sshd`, `libreadline`/`libhistory`/`libncurses`/`libcrypto`/`libssl`/`libpam`) from `skeuse-overlay.tar`.
  - Fixed `prepare.sh` cellular kernelcache path (`prof.board` → `prof.kernel_group`), `build-rootfs.sh` TouchID check, and `ios6` iPad IPSW selection/strings.
- **RootFS images (all 3 Wi-Fi iPads built & verified):**
  - `DEVICE=iPad4,1 ./build-rootfs.sh` → `work/rootfs/image_j71/`:
    - `root.tar`: 49,800 entries, 2,612,633,600 B, SHA-256 `262fd3ac840f41e7f297ced3655c4eb402e16be58bc0e02bb28b54855ee15e95`
    - `data.tar`: 66 entries, 190,474,240 B, SHA-256 `e107564f8e7bc3f179d13130989368bf515a0d4fbe7efa499ab891c88a17e7a5`
  - `DEVICE=iPad4,4 ./build-rootfs.sh` → `work/rootfs/image_j85/`:
    - `root.tar`: 49,799 entries, 2,612,551,680 B, SHA-256 `36ea9dcce933b6d26cb7f097a77e3f583bf8250ba9e2da6b95dbdc6174d41b15`
    - `data.tar`: 66 entries, 190,474,240 B, SHA-256 `6242c1a2e3c464367834d7dc0c27458d76baf1cb1aae97943cd542d04bbadf9c`
  - `DEVICE=iPad4,7 ./build-rootfs.sh` → `work/rootfs/image_j85m/`:
    - `root.tar`: 49,789 entries, 2,613,534,720 B, SHA-256 `970fb9091b3cc52b32fc8fc6417557a361198ce455c44b32f2d0a3e61a7bcc31`
    - `data.tar`: 66 entries, 190,474,240 B, SHA-256 `0f6a0b9eee7c2ffdb2b10dbed0ec412129504dcf91b122e85670b04c764eae72`
- **Verification checks passed:**
  - `venv/bin/python tools/test_a7_port.py`: all 6 sections PASS (`profiles`, DFU matching/refusals, `iPad4,1`/`4,4`/`4,7` boot/kernel/SSHRD(7), `patch_dsc_613.py` non-iPad refusal, `image_j71`/`j85`/`j85m` 33 checks each, installer refusals).
  - `patch_dsc_613.py --check` on `ios6_ipad` for all 9 models (`would apply 79, already 0`) and on `stage_{j71,j85,j85m}` (`would apply 0, already 79`).
  - `patch_dsc64_xpc6.py --check` on `stage_{j71,j85,j85m}`: `patched`.
  - All custom `LaunchDaemons`, POSIX/OpenSSH files, symlinks, and all 5 `flash-ios6.sh` `pad` `xxd` + 6 tar owner checks PASS on `j71`, `j85`, `j85m`.
  - `img4tool` sweep passes on all 63 boot/kernel IMG4s (`j71..j87m`) and 21 SSHRD IMG4s (`ssh/{j71,j85,j85m}`).
  - Free disk space on `/`: 59 GB.

### Remaining Work & Items Needed From User
1. **Physical A7 iPad hardware bring-up (Phase 6):** An `iPad4,5` (`J86AP`, `CPID:0x8960`, `BDID:0x0c`) is connected in DFU mode (`05ac:1227`).
   - Built & verified `iPad4,5` Wi-Fi-first artifacts: `boot/ssh/j86/` (7 IMG4s, `16A366` `ipad4b`) and `work/rootfs/image_j86/` (`J86.mtprops`, `seyval.trx`, `Seyval` BT HCD, `J86` audio tunings, `CommCenter` parked + `libA5sLocGuard` active via `wifi_only_mode` in `port_rootfs_ipad.py`).
   - Fixed `tools/ssh.sh` (`third_party/Legacy-iOS-Kit` fallback for `sshpass` + iPad USB PID `12ab` / non-DFU selection instead of hardcoded `iPhone6,1` `bcdDevice=0601`).
   - Host blockers before running `boot-ssh.sh`: `apple_mfi_fastcharge` kernel module is loaded and `/dev/bus/usb/001/009` is `root:root 0664` (no udev rule for `05ac:1227`), and `sudo` requires a password. User must run the `sudo` steps interactively.
   - Note: user reported the Lightning cable is somewhat flaky (avoid touching during flashing; restore via DFU to iOS 12 if interrupted).
2. **Hardware-dependent checks:** `MUR` vs `USI` Bluetooth HCD per board, `libSkeuSESafari.c` `320x460`/`640x920` zero-bounds fallback on iPad, whether/how to enable `libSkeuSECompat.dylib` globally without `skeuse_model5.c` spoofing `iPhone5,1`/`N41AP`, display/backlight/ALS/prox/Smart Cover/sleep-wake/audio/camera tests.
3. **Cellular models (`iPad4,2`/`4,3`/`4,5`/`4,6`/`4,8`/`4,9`) & Touch ID Mesa (`iPad4,7..4,9`):** Deferred until Wi-Fi-first boot succeeds; require baseband firmware/CommCenter (and signed SEP ticket + Mesa) bring-up.
4. **GUI:** `gui/ios6gui.py` still targets `iPhone6,1` paths; optional follow-up to add a device selector.
