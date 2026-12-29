<p align="center">
  <img src="docs/img/logo.png" alt="Sundance XL" width="300">
</p>

<h1 align="center">Sundance-XL (A7 iPad Port — Experimental)</h1>

<p align="center"><b>Porting legacy iOS 6.1.3 (10B329) to Apple A7 iPads via a patched iOS 10.2.1 (14D27) 64-bit kernel</b></p>

[Compatibility matrix](docs/COMPATIBILITY.md) · [Port plan](docs/PORT_PLAN.md) · [Engineering worklog](docs/WORKLOG.md) · [iPad layer README](device/ipad/README.md) · [Upstream 5s status](docs/STATUS.md)

Sundance-XL extends [Sundance](https://github.com/RosemGuy/Sundance) (iPhone 5s / `n51ap` A7 port) and [Skeuse](https://github.com/KiwiOnGit/Skeuse) (original iOS 6 on 64-bit XNU port) with a dedicated device layer for all nine Apple A7 (`S5L8960X`, `CPID: 0x8960`) iPads — prioritizing Wi-Fi models (`iPad4,1`, `iPad4,4`, `iPad4,7`) first — while keeping `iPhone6,1` (`n51ap`) intact.

Apple never released iOS 6.1.4 for iPads, so the iPad port uses a native **iOS 6.1.3 (`10B329`)** userland base (`iPad3,5` IPSW) rather than Skeuse's iPhone 6.1.4 overlay.

> [!WARNING]
> - **Not yet tested on real A7 iPad hardware.** Boot chains and patched kernels for all 9 A7 iPads, plus SSH ramdisks and rootfs images for all 3 Wi-Fi models (`iPad4,1`, `iPad4,4`, `iPad4,7`), build and pass automated/emulation checks, but no physical iPad has booted this build yet. See [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).
> - **Installing erases the entire device.** Returning to stock iOS requires a full restore to the latest signed iOS 12.
> - **Tethered boot only:** every power-off requires DFU mode and a computer to boot.
> - **Weak security:** code signing enforcement (`cs_enforcement_disable=1`, `amfi_get_out_of_my_way=1`) and sandbox checks are disabled, and the SEP-less keychain stub only obfuscates items. Do not use real accounts or private data.
> - **No warranty.** Do not flash unless you are prepared to restore via DFU.

## Target Devices

- **Wi-Fi (Priority 1):** `iPad4,1` (`J71AP`, iPad Air), `iPad4,4` (`J85AP`, iPad mini 2), `iPad4,7` (`J85mAP`, iPad mini 3) — boot chain, kernel, SSH ramdisk, and rootfs all build cleanly
- **Cellular (Priority 2, deferred baseband):** `iPad4,2` (`J72AP`), `iPad4,3` (`J73AP`), `iPad4,5` (`J86AP`), `iPad4,6` (`J87AP`), `iPad4,8` (`J86mAP`), `iPad4,9` (`J87mAP`) — boot chains and kernels all build cleanly
- **Upstream reference (preserved):** `iPhone6,1` (`N51AP`, iPhone 5s GSM)

## Quick Start (CLI for iPad)

Linux x86_64 with ~30+ GB free disk space, Python venv, Theos (`iPhoneOS16.5.sdk`), and Legacy iOS Kit tools are required. `gui/ios6gui.py` still targets the upstream `iPhone6,1` paths; use `DEVICE=<model>` with the CLI scripts for iPads:

```sh
DEVICE=iPad4,1 ./prepare.sh
DEVICE=iPad4,1 ./build-iboot.sh
DEVICE=iPad4,1 ./build-kernel.sh
DEVICE=iPad4,1 ./build-rootfs.sh
venv/bin/python tools/test_a7_port.py
```

For full build, SSH ramdisk, install, tethered boot, and recovery steps, see [device/ipad/README.md](device/ipad/README.md).

## Recovery

Enter DFU mode (black screen) and restore to the latest signed iOS 12 using Finder, iTunes, or [Legacy iOS Kit](https://github.com/LukeZGD/Legacy-iOS-Kit).

If a device repeatedly disconnects on USB under Linux, unload `apple_mfi_fastcharge` (`sudo modprobe -r apple_mfi_fastcharge`). Avoid virtual machines for `gaster`/DFU USB operations.

## Credits & License

- [KiwiOnGit/Skeuse](https://github.com/KiwiOnGit/Skeuse): original iOS 6-on-ARM64 port, kernel patches, overlay, and tools.
- [RosemGuy/Sundance](https://github.com/RosemGuy/Sundance): iPhone 5s (`n51ap`) A7 port by RosemaryDude, with touch, Wi-Fi, and installer fixes by [lvyufeng](https://github.com/lvyufeng).
- [Legacy iOS Kit](https://github.com/LukeZGD/Legacy-iOS-Kit) and [Legacy-iOS-Kit-Keys](https://github.com/LukeZGD/Legacy-iOS-Kit-Keys).
- [Theos SDKs](https://github.com/theos/sdks) and [L1ghtmann's iOS toolchain](https://github.com/L1ghtmann/llvm-project).

No copyrighted Apple firmware, keys, or proprietary binaries are committed to this repository. Licensed under **GPL-2.0-or-later** (see `LICENSE`), matching Skeuse and Sundance. Not affiliated with Apple.
