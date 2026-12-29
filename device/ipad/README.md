# A7 iPad Device Layer (`device/ipad/`)

This directory holds the iPad-specific port layer on top of the shared A7 code in `device/` and upstream Skeuse (`third_party/Skeuse`).

## Supported Families

| Family | Model | Board | BDID | Kernel Group | MT Compat / Props | WLAN Module | Audio | Touch ID |
|---|---|---|---|---|---|---|---|---|
| **iPad Air (1st gen)** | `iPad4,1` (Wi-Fi) | `J71AP` | `0x10` | `j71` | `multi-touch,j72` / `J71.mtprops` | `syrah` | `cs42l81` (+MAX98711 on `j71`) | No |
| **iPad Air (1st gen)** | `iPad4,2` (Cell.) | `J72AP` | `0x12` | `j71` | `multi-touch,j72` / `J72.mtprops` | `dureza` | `cs42l81` | No |
| **iPad Air (1st gen)** | `iPad4,3` (CN Cell.) | `J73AP` | `0x14` | `j71` | `multi-touch,j72` / `J73.mtprops` | `syrahc` | `cs42l81` | No |
| **iPad mini 2** | `iPad4,4` (Wi-Fi) | `J85AP` | `0x0a` | `j85` | `multi-touch,j85` / `J85.mtprops` | `vidal` | `cs42l81` + 2x `cs35l19` | No |
| **iPad mini 2** | `iPad4,5` (Cell.) | `J86AP` | `0x0c` | `j85` | `multi-touch,j85` / `J86.mtprops` | `seyval` | `cs42l81` + 2x `cs35l19` | No |
| **iPad mini 2** | `iPad4,6` (CN Cell.) | `J87AP` | `0x0e` | `j85` | `multi-touch,j85` / `J87.mtprops` | `vidalc` | `cs42l81` + 2x `cs35l19` | No |
| **iPad mini 3** | `iPad4,7` (Wi-Fi) | `J85mAP` | `0x32` | `j85m` | `multi-touch,j85` / `J85.mtprops` | `villarda` | `cs42l81` + 2x `cs35l19` | Yes (`spi3` Mesa) |
| **iPad mini 3** | `iPad4,8` (Cell.) | `J86mAP` | `0x34` | `j85m` | `multi-touch,j85` / `J86.mtprops` | `villardb` | `cs42l81` + 2x `cs35l19` | Yes (`spi3` Mesa) |
| **iPad mini 3** | `iPad4,9` (CN Cell.) | `J87mAP` | `0x36` | `j85m` | `multi-touch,j85` / `J87.mtprops` | `villardc` | `cs42l81` + 2x `cs35l19` | Yes (`spi3` Mesa) |

All A7 iPads use `S5L8960X` (`CPID: 0x8960`), eDP 2048x1536 Retina displays (`lcd,edp`), `BCM4324B5` Wi-Fi/BT, `H6ISP` (`OV5690` rear, `OV9760`/`OV9762` front, no torch/vibrator), and native **iOS 6.1.3 (`10B329`)** userland (Apple never shipped iOS 6.1.4 for iPads). Wi-Fi-only models (`iPad4,1`, `iPad4,4`, `iPad4,7`) are prioritized first; cellular baseband/CommCenter support is deferred.

## Files

- `patch_dsc_613.py` — Signature-based, idempotent patcher for real iPad iOS 6.1.3 (`10B329`) `dyld_shared_cache_armv7s` (preserves 4K pages; applies only the non-16K Skeuse kernel-ABI, IOKit, SecTask, sandbox, IOSurface, IOMFB, security, and board-ID patches). Refuses non-iPad models.
- `port_rootfs_ipad.py` — Stages an iPad-native iOS 6.1.3 rootfs using `device/profiles.py` (iPad capabilities, board IDs, `BCM4324B5` Wi-Fi & BlueTool HCD firmware, multitouch `.mtprops` with `DisablePowerForUILock`, M7 Oscar, audio tunings, GPU, video including `H264H4`/`MP4VH4`, `OV5690` camera setfiles, Safari `skeuse_webd2`/`skeuse_tlsd` + `MobileSafari` `LSEnvironment`, OTA block, `backboardd` touch fix, Wi-Fi-only capability/daemon stripping).

## CLI Build & Boot Workflow

Set `DEVICE` to the target model (e.g. `iPad4,1`, `iPad4,4`, or `iPad4,7`). Note: `gui/ios6gui.py` still targets the upstream `iPhone6,1` paths (`boot/`, `work/rootfs/image/`); use the CLI scripts below for iPads.

```sh
# 1. Fetch/extract firmware, keys, DeviceTree, and port the A7 kernel delta
DEVICE=iPad4,1 ./prepare.sh

# 2. Build patched iBSS, iBEC (rd=md0 and rd=disk0s2), and kernel stage1-3 IMG4s
DEVICE=iPad4,1 ./build-iboot.sh
DEVICE=iPad4,1 ./build-kernel.sh

# 3. Build native iPad 6.1.3 rootfs + flash tars (work/rootfs/image_j71/)
DEVICE=iPad4,1 ./build-rootfs.sh

# 4. Build the iOS 12.0 (16A366) SSH ramdisk (requires remotezip slice download)
DEVICE=iPad4,1 ./tools/sshrd.sh

# 5. Validate all artifacts, DFU matching/refusals, and rootfs contents
venv/bin/python tools/test_a7_port.py
```

On real hardware (tethered; **erases all data** on install):

```sh
# Put the iPad into DFU mode first (black screen). Every boot verifies CPID+BDID+MODEL.
DEVICE=iPad4,1 ./boot-ssh.sh
DEVICE=iPad4,1 ./disk-check.sh
DEVICE=iPad4,1 ./flash-ios6.sh       # prompts for literal ERASE after checks
DEVICE=iPad4,1 ./boot-ios6.sh        # required after every power-off
```

Recovery: enter DFU mode and restore to the latest signed iOS 12 using Finder, iTunes, or [Legacy iOS Kit](https://github.com/LukeZGD/Legacy-iOS-Kit).

## Known Gaps Before Hardware Bring-Up

- **iPad mini 3 (`iPad4,7`/`iPad4,8`/`iPad4,9`) rootfs:** Boot chain and patched `j85m` kernel build cleanly. Building the rootfs additionally requires `iPad_64bit_TouchID_10.2.1_14D27_Restore.ipsw` extracted to `work/rootfs/ios10_ipad_touchid` and extracting the `Villard` BCM4324B5 HCD offsets from its `usr/sbin/BlueTool`.
- **Global `libSkeuSECompat.dylib` injection (`com.skeuse.substrate.plist`):** Intentionally deferred on iPad until real-hardware testing because upstream `libSkeuSECompat.dylib` includes iPhone-oriented modules (`skeuse_model5.c` spoofing `iPhone5,1`/`N41AP` unless `/private/var/tmp/skeuse_no_model5` exists, `skeuse_sbfix.c` checking `fairplayd.N41`/`iPhone8,4`, and `libSkeuSESafari.c` `320x460`/`640x920` zero-bounds fallback). Right now `libSkeuSECompat.dylib` is injected only into `MobileSafari.app` (`LSEnvironment`), `installd`, `lockbot`, and the GPU/video dylibs that link against it.
- **Bluetooth module vendor (`MUR` vs `USI`):** Both HCD blobs are staged in `/private/etc/bluetool/`; the generated boot script currently defaults to `MUR` (matching upstream 5s convention) and needs verification on real hardware.
- **Real hardware testing:** No physical A7 iPad is currently attached; every iPad build result is code/binary/artifact/Unicorn-emulation validated only. See [docs/COMPATIBILITY.md](../../docs/COMPATIBILITY.md).
