<p align="center">
  <img src="docs/img/logo.png" alt="Sundance XL" width="300">
</p>

<h1 align="center">Sundance-XL (A7 iPad Port — Experimental)</h1>

<p align="center"><b>Porting legacy iOS 6.1.3 (10B329) to Apple A7 iPads via a patched iOS 10.2.1 (14D27) 64-bit kernel</b></p>

[AI / Engineering handoff log](docs/WORKLOG.md) · [Compatibility matrix](docs/COMPATIBILITY.md) · [Port plan](docs/PORT_PLAN.md) · [iPad layer README](device/ipad/README.md) · [Upstream 5s status](docs/STATUS.md)

Sundance-XL extends [Sundance](https://github.com/RosemGuy/Sundance) (iPhone 5s / `n51ap` A7 port) and [Skeuse](https://github.com/KiwiOnGit/Skeuse) (original iOS 6 on 64-bit XNU port) with a dedicated device layer for all nine Apple A7 (`S5L8960X`, `CPID: 0x8960`) iPads — prioritizing Wi-Fi models (`iPad4,1`, `iPad4,4`, `iPad4,7`) first — while keeping `iPhone6,1` (`n51ap`) intact.

Apple never released iOS 6.1.4 for iPads, so the iPad port uses a native **iOS 6.1.3 (`10B329`)** userland base (`iPad3,5` IPSW) rather than Skeuse's iPhone 6.1.4 overlay.

> [!WARNING]
> - **Not yet booted on real A7 iPad hardware.** Boot chains and patched kernels for all 9 A7 iPads, plus SSH ramdisks and rootfs images for `iPad4,1`, `iPad4,4`, `iPad4,5` (Wi-Fi-first), and `iPad4,7`, build and pass automated/emulation checks. Real-hardware DFU testing has started on `iPad4,5` (`J86AP`, `BDID:0x0c`), currently blocked at `gaster pwn` `Stage: SETUP` on an AMD Ryzen 9 5900HX `xhci_hcd` host without a USB 2.0 hub. See [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) and [docs/WORKLOG.md](docs/WORKLOG.md).
> - **Installing erases the entire device.** Returning to stock iOS requires a full restore to the latest signed iOS 12.
> - **Tethered boot only (untethered is not possible):** every power-off requires DFU mode, `checkm8` (`gaster`), and a Linux/macOS computer to boot.
> - **No iOS 10 downgrade needed beforehand:** being on iOS 12 on the device is fine; iOS 10.2.1 (`14D27`) is only a build input on the host PC.
> - **Weak security:** code signing enforcement (`cs_enforcement_disable=1`, `amfi_get_out_of_my_way=1`) and sandbox checks are disabled, and the SEP-less keychain stub only obfuscates items. Do not use real accounts or private data.
> - **No warranty.** Do not flash unless you have a reliable cable, a host that completes `gaster pwn` consistently, and are prepared to restore via DFU.

## Target Devices

- **Wi-Fi (Priority 1):** `iPad4,1` (`J71AP`, iPad Air), `iPad4,4` (`J85AP`, iPad mini 2), `iPad4,7` (`J85mAP`, iPad mini 3) — boot chain, kernel, SSH ramdisk, and rootfs all build cleanly
- **Cellular (Priority 2, deferred baseband):** `iPad4,5` (`J86AP`, iPad mini 2 Cellular) also has its SSH ramdisk and Wi-Fi-first rootfs built & verified; `iPad4,2` (`J72AP`), `iPad4,3` (`J73AP`), `iPad4,6` (`J87AP`), `iPad4,8` (`J86mAP`), `iPad4,9` (`J87mAP`) have boot chains and kernels built cleanly
- **Upstream reference (preserved):** `iPhone6,1` (`N51AP`, iPhone 5s GSM)

## Quick Start (CLI for iPad)

Linux x86_64 with ~30+ GB free disk space, Python venv, Theos (`iPhoneOS16.5.sdk`), and Legacy iOS Kit tools are required. `gui/ios6gui.py` still targets the upstream `iPhone6,1` paths; use `DEVICE=<model>` with the CLI scripts for iPads:

```sh
DEVICE=iPad4,1 ./prepare.sh
DEVICE=iPad4,1 ./build-iboot.sh
DEVICE=iPad4,1 ./build-kernel.sh
DEVICE=iPad4,1 ./build-rootfs.sh
DEVICE=iPad4,1 ./tools/sshrd.sh
venv/bin/python tools/test_a7_port.py
```

For full build, SSH ramdisk, install, tethered boot, and recovery steps, see [device/ipad/README.md](device/ipad/README.md). To resume development or real-hardware bring-up (including with another AI), start at [docs/WORKLOG.md](docs/WORKLOG.md).

## Linux USB / `gaster` Troubleshooting

1. **Prevent `apple_mfi_fastcharge` from auto-reloading during `Stage: RESET`:**
   This driver has a wildcard `usb:v05ACp*` alias, so `sudo rmmod apple_mfi_fastcharge` alone gets undone the instant DFU re-enumerates. `udevadm control --reload` does not reload `systemd-udevd`'s cached `libkmod` config; restart `systemd-udevd`:
   ```sh
   sudo mkdir -p /run/modprobe.d
   printf 'blacklist apple_mfi_fastcharge\ninstall apple_mfi_fastcharge /bin/false\n' | sudo tee /run/modprobe.d/no-apple-mfi.conf
   sudo systemctl restart systemd-udevd
   sudo rmmod apple_mfi_fastcharge
   ```
   Cleanup afterward (or reboot): `sudo rm -f /run/modprobe.d/no-apple-mfi.conf && sudo systemctl restart systemd-udevd`.
2. **AMD Ryzen `xhci_hcd` timing sensitivity (`Stage: SETUP` hang on A7 `0x8960`):**
   If `gaster pwn` stalls at `Stage: SETUP` even with `apple_mfi_fastcharge` unloaded, place a plain **external USB 2.0 hub** (not USB 3.0) between the computer and a reliable MFi **USB-A → Lightning** cable, or use an **Intel PC (Linux live USB)** / **Mac**. Virtualizing a USB controller in a VM (or PCIe passthrough of the same AMD controller) does not fix physical controller timing.
3. **Already-pwned DFU devices:**
   `boot-ssh.sh` and `boot-ios6.sh` automatically skip `gaster pwn` when `irecovery -q` already reports `PWND:`.

## Recovery

Enter DFU mode (black screen) and restore to the latest signed iOS 12 using Finder, iTunes, or [Legacy iOS Kit](https://github.com/LukeZGD/Legacy-iOS-Kit).

## Credits & License

- [KiwiOnGit/Skeuse](https://github.com/KiwiOnGit/Skeuse): original iOS 6-on-ARM64 port, kernel patches, overlay, and tools.
- [RosemGuy/Sundance](https://github.com/RosemGuy/Sundance): iPhone 5s (`n51ap`) A7 port by RosemaryDude, with touch, Wi-Fi, and installer fixes by [lvyufeng](https://github.com/lvyufeng).
- [Legacy iOS Kit](https://github.com/LukeZGD/Legacy-iOS-Kit) and [Legacy-iOS-Kit-Keys](https://github.com/LukeZGD/Legacy-iOS-Kit-Keys).
- [Theos SDKs](https://github.com/theos/sdks) and [L1ghtmann's iOS toolchain](https://github.com/L1ghtmann/llvm-project).

No copyrighted Apple firmware, keys, or proprietary binaries are committed to this repository. Licensed under **GPL-2.0-or-later** (see `LICENSE`), matching Skeuse and Sundance. Not affiliated with Apple.
