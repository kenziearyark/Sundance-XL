# A7 iPad Device Layer (`device/ipad/`)

This directory holds the iPad-specific port layer on top of the shared A7 code in `device/` and upstream Skeuse (`third_party/Skeuse`).

## Supported Families

| Family | Model | Board | BDID | Kernel Group | MT Compat / Props | WLAN Module | BT HCD | Audio | Touch ID |
|---|---|---|---|---|---|---|---|---|---|
| **iPad Air (1st gen)** | `iPad4,1` (Wi-Fi) | `J71AP` | `0x10` | `j71` | `multi-touch,j72` / `J71.mtprops` | `syrah` | `Syrah` | `cs42l81` (+MAX98711 on `j71`) | No |
| **iPad Air (1st gen)** | `iPad4,2` (Cell.) | `J72AP` | `0x12` | `j71` | `multi-touch,j72` / `J72.mtprops` | `dureza` | `Dureza` | `cs42l81` | No |
| **iPad Air (1st gen)** | `iPad4,3` (CN Cell.) | `J73AP` | `0x14` | `j71` | `multi-touch,j72` / `J73.mtprops` | `syrahc` | `Dureza` | `cs42l81` | No |
| **iPad mini 2** | `iPad4,4` (Wi-Fi) | `J85AP` | `0x0a` | `j85` | `multi-touch,j85` / `J85.mtprops` | `vidal` | `Vidal` | `cs42l81` + 2x `cs35l19` | No |
| **iPad mini 2** | `iPad4,5` (Cell.) | `J86AP` | `0x0c` | `j85` | `multi-touch,j85` / `J86.mtprops` | `seyval` | `Seyval` | `cs42l81` + 2x `cs35l19` | No |
| **iPad mini 2** | `iPad4,6` (CN Cell.) | `J87AP` | `0x0e` | `j85` | `multi-touch,j85` / `J87.mtprops` | `vidalc` | `Seyval` | `cs42l81` + 2x `cs35l19` | No |
| **iPad mini 3** | `iPad4,7` (Wi-Fi) | `J85mAP` | `0x32` | `j85m` | `multi-touch,j85` / `J85m.mtprops` | `villarda` | `Vidal` | `cs42l81` + 2x `cs35l19` | Yes (`spi3` Mesa) |
| **iPad mini 3** | `iPad4,8` (Cell.) | `J86mAP` | `0x34` | `j85m` | `multi-touch,j85` / `J86m.mtprops` | `villardb` | `Seyval` | `cs42l81` + 2x `cs35l19` | Yes (`spi3` Mesa) |
| **iPad mini 3** | `iPad4,9` (CN Cell.) | `J87mAP` | `0x36` | `j85m` | `multi-touch,j85` / `J87m.mtprops` | `villardc` | `Seyval` | `cs42l81` + 2x `cs35l19` | Yes (`spi3` Mesa) |

Every BT HCD mapping, `.mtprops`, and audio tuning directory above was verified directly against Apple's `iPad_64bit_10.2.1_14D27` and `iPad_64bit_TouchID_10.2.1_14D27` `BlueTool` binaries and filesystems. All A7 iPads use `S5L8960X` (`CPID: 0x8960`), eDP 2048x1536 Retina displays (`lcd,edp`), `BCM4324B5` Wi-Fi/BT, `H6ISP` (`OV5690` rear, `OV9760`/`OV9762` front, no torch/vibrator), and native **iOS 6.1.3 (`10B329`)** userland (Apple never shipped iOS 6.1.4 for iPads). Wi-Fi-only models (`iPad4,1`, `iPad4,4`, `iPad4,7`) are prioritized first; cellular baseband/CommCenter support is deferred.

## Files

- `extract_bluetool_hcd.py` — ARM64 `BlueTool` parser (`capstone` with `skipdata=True`) that dynamically resolves exact `BCM4324B5` HCD file offsets, lengths, and SHA-256 prefixes per `/product/product-id`.
- `patch_dsc_613.py` — Signature-based, idempotent patcher for real iPad iOS 6.1.3 (`10B329`) `dyld_shared_cache_armv7s` (preserves 4K pages; applies only the non-16K Skeuse kernel-ABI, IOKit, SecTask, sandbox, IOSurface, IOMFB, security, and board-ID patches). Refuses non-iPad models.
- `port_rootfs_ipad.py` — Stages an iPad-native iOS 6.1.3 rootfs using `device/profiles.py` (iPad capabilities, board IDs, POSIX shell/coreutils & OpenSSH runtime, `BCM4324B5` Wi-Fi & pinned-SHA-256 BlueTool HCD firmware, multitouch `.mtprops` with `DisablePowerForUILock`, M7 Oscar, audio tunings, GPU, video including `H264H4`/`MP4VH4`, `OV5690` camera setfiles, Safari `skeuse_webd2`/`skeuse_tlsd` + `MobileSafari` `LSEnvironment`, OTA block, `backboardd` touch fix, Wi-Fi-only capability/daemon stripping).

- `build_jb_bootstrap.py` + `jb_packages.json` — Linux-native Cydia 1.1.30 + `apt7` + `dpkg` + `rtadvd` bootstrap (37 MD5-pinned Telesphoreo packages, auto-run by `build-rootfs.sh` unless `NO_JB=1`).
- `build_appleid.py` + `appleid/` — Native Apple ID stack (`apple_root_ca.der` extracted from `ios10_ipad` DSC64, `libSkeuSEAdidShim.dylib` with `LC_DYLD_INFO` addend preservation, `libSkeuSEAkd10Shim.dylib` with pinned Apple Root CA + RFC 5280 AIA chasing, `sundance_gsad` GrandSlam SRP-6a + 2FA helper, `SundanceAppleID.{dylib,plist}` native 6-digit prompt, `com.sundance.{adid10,akd10,gsad}.plist`, auto-run by `build-rootfs.sh` unless `NO_APPLEID=1`).

## Desktop UI & CLI Build / Boot Workflow

For the guided desktop UI (with one-click tethered boot, DFU countdown, Cydia toggle, IPA installer, and SSH terminal launcher), run:

```sh
./sundance-xl
```

Or use the CLI by setting `DEVICE` to the target model (`iPad4,1`, `iPad4,4`, `iPad4,5`, `iPad4,7`, etc.):

```sh
# 1. Fetch/extract firmware, keys, DeviceTree, and port the A7 kernel delta
DEVICE=iPad4,1 ./prepare.sh

# 2. Build patched iBSS, iBEC (rd=md0 and rd=disk0s2), and kernel stage1-3 IMG4s
DEVICE=iPad4,1 ./build-iboot.sh
DEVICE=iPad4,1 ./build-kernel.sh

# 3. Build native iPad 6.1.3 rootfs + flash tars (work/rootfs/image_j71/)
DEVICE=iPad4,1 ./build-rootfs.sh

# 4. Build the iOS 12.0 (16A366) SSH ramdisk (boot/ssh/j71/)
DEVICE=iPad4,1 ./tools/sshrd.sh

# 5. Validate all artifacts, SSHRDs, DFU matching/refusals, and rootfs contents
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

- **Global `libSkeuSECompat.dylib` injection (`com.skeuse.substrate.plist`):** Intentionally deferred on iPad until real-hardware testing because upstream `libSkeuSECompat.dylib` includes iPhone-oriented modules (`skeuse_model5.c` spoofing `iPhone5,1`/`N41AP` unless `/private/var/tmp/skeuse_no_model5` exists, `skeuse_sbfix.c` checking `fairplayd.N41`/`iPhone8,4`, and `libSkeuSESafari.c` `320x460`/`640x920` zero-bounds fallback). Right now `libSkeuSECompat.dylib` is injected only into `MobileSafari.app` (`LSEnvironment`), `installd`, `lockbot`, and the GPU/video dylibs that link against it.
- **Never patch `dyld_shared_cache_armv7s` while booted into iOS 6:** `dyld` slides `map[1]` (`__DATA`) in the live page cache; copying or rewriting the file from a live boot persists slid pages to disk and causes `pid 1: launchd` to `SIGBUS` (`namespace 2 subcode 0xa`) on the next cold boot. Always patch `dyld_shared_cache_armv7s` from the SSH ramdisk (or rebuild via `build-rootfs.sh`).
- **Bluetooth module vendor (`MUR` vs `USI`):** Both HCD blobs are staged in `/private/etc/bluetool/`; the generated boot script currently defaults to `MUR` (matching upstream 5s convention) and needs verification on real hardware.
- **Cellular baseband / Touch ID Mesa:** Cellular models (`iPad4,2`/`4,3`/`4,5`/`4,6`/`4,8`/`4,9`) build boot chains and kernels, and `iPad4,7..4,9` build rootfs without Mesa; baseband and Touch ID bring-up remain deferred until Wi-Fi models boot on real hardware.
- **Real hardware testing:** No physical A7 iPad is currently attached; every iPad build result is code/binary/artifact/Unicorn-emulation validated only. See [docs/COMPATIBILITY.md](../../docs/COMPATIBILITY.md).
