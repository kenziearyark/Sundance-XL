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

### Completed Builds & Verified Results
- **Kernels (all 4 groups audited & Unicorn-verified):**
  - `n51`: stage1 `222`/0 suspicious, stage2 `255`/0, stage3 AKS + Unicorn OK.
  - `j71`: stage1 `222`/0, stage2 `255`/0, stage3 AKS + IOMFB `sMethods[8]` + Unicorn OK.
  - `j85`: split cave handled cleanly; stage1 `222`/0, stage2 `255`/0, stage3 AKS + IOMFB `sMethods[8]` + Unicorn OK.
  - `j85m`: stage1 `222`/0, stage2 `255`/0, stage3 AKS + IOMFB `sMethods[8]` + Unicorn OK.
- **Boot chains (`boot/{j71,j85,j85m}/`):** `iBSS.img4`, `iBEC.img4` (`rd=md0`), `iBEC.full.img4` (`rd=disk0s2`), `DeviceTree.img4`, `kernel.stage{1,2,3}.{im4p,img4}` all built with `radar_20804515=0 -use_hwpagesize` and verified via `img4tool` + KPP round-trip.
- **RootFS images:**
  - `DEVICE=iPad4,1 ./build-rootfs.sh` -> `work/rootfs/image_j71/`:
    - `root.tar`: 49,705 entries, 2,599,485,440 B, SHA-256 `4b97bbb3109905b47ce1beb7d5dd6ae780d922d30394bf3f0bb2c164053816fe`
    - `data.tar`: 66 entries, 190,474,240 B, SHA-256 `a729fa4deda29d996fa941213962dc1f1d9099589991b867523e610e5df6da6c`
  - `DEVICE=iPad4,4 ./build-rootfs.sh` -> `work/rootfs/image_j85/`:
    - `root.tar`: 49,704 entries, 2,599,413,760 B, SHA-256 `6e278396bcbffdea684d94b9f5a4e82b49bbeab960227024fc7b6e5c1338bf5a`
    - `data.tar`: 66 entries, 190,474,240 B, SHA-256 `b8c4644243ce66545b78dad3a018d6c1faa05d61e96eef74328a7f059f39ee44`
- **Verification checks passed:**
  - `venv/bin/python tools/test_a7_port.py`: all 6 sections PASS (`profiles`, DFU matching/refusals, `iPad4,1`/`4,4`/`4,7` boot/kernel IMG4 + KPP, `patch_dsc_613.py` non-iPad refusal, `image_j71` & `image_j85` 23 checks each, installer refusal checks).
  - `patch_dsc_613.py --check` on `stage_j71` and `stage_j85`: `would apply 0, already 79`.
  - `patch_dsc64_xpc6.py --check` on `stage_j71` and `stage_j85`: `patched`.
  - All 5 `flash-ios6.sh` `pad` `xxd` cache byte checks match `stage_j71` and `stage_j85`.
  - `venv/bin/python tools/fwkeys.py 14D27 iBSS iBEC` returns exact `iPhone6,1` keys (no regression).
  - `bash -n` passes on all 10 modified shell scripts (`boot-ios6.sh`, `boot-ssh.sh`, `build-iboot.sh`, `build-kernel.sh`, `build-rootfs.sh`, `disk-check.sh`, `flash-ios6.sh`, `ios6`, `prepare.sh`, `tools/sshrd.sh`).
  - Free disk space after builds: 72 GB on `/`.

### Remaining Work & Items Needed From User
1. **Physical A7 iPad hardware bring-up (Phase 6):** Connect an `iPad4,1`, `iPad4,4`, or `iPad4,7` in DFU mode on a real Linux host (not VM) to test `DEVICE=<model> ./tools/sshrd.sh`, `boot-ssh.sh`, `disk-check.sh`, `flash-ios6.sh`, `boot-ios6.sh`, and collect verbose boot logs/photos.
2. **iPad mini 3 (`iPad4,7`/`4,8`/`4,9`) rootfs:** Needs `iPad_64bit_TouchID_10.2.1_14D27_Restore.ipsw` (~2.5 GB) extracted to `work/rootfs/ios10_ipad_touchid` and extraction of `Villard` BCM4324B5 HCD offsets from its `usr/sbin/BlueTool`.
3. **Hardware-dependent checks:** `MUR` vs `USI` Bluetooth HCD per board, `libSkeuSESafari.c` `320x460`/`640x920` zero-bounds fallback on iPad, whether/how to enable `libSkeuSECompat.dylib` globally without `skeuse_model5.c` spoofing `iPhone5,1`/`N41AP`, display/backlight/ALS/prox/Smart Cover/sleep-wake/audio/camera tests.
4. **Cellular models (`iPad4,2`/`4,3`/`4,5`/`4,6`/`4,8`/`4,9`):** Deferred until Wi-Fi models boot; require baseband firmware/CommCenter bring-up and device-specific testing.
5. **GUI:** `gui/ios6gui.py` still targets `iPhone6,1` paths; optional follow-up to add a device selector.
