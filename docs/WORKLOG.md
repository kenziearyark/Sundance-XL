# Sundance-XL Engineering Worklog & AI Handoff Guide

Complete, chronological handoff document so any engineer or AI can resume Sundance-XL with zero lost context. No private device identifiers (ECID/serial), copyrighted Apple firmware, or decryption keys are included.

---

## 1. Current Status At a Glance (2026-12-29)

- **Repository:** `/home/kenzie/Projects/Sundance-XL`
- **Remote:** `origin` → `https://github.com/kenziearyark/Sundance-iPad.git` (`main`, base upstream commit `6b1b32e`)
- **Offline port state:** Complete for all 9 A7 iPad boot chains/kernels, and complete for **4 full SSHRD + native iOS 6.1.3 rootfs images** (`iPad4,1`, `iPad4,4`, `iPad4,5` Wi-Fi-first, `iPad4,7`). All automated/artifact/Unicorn-emulation tests pass (`6/6` suites).
- **Real-hardware state:** **Not yet booted.** Connected a real **`iPad4,5`** (`J86AP`, `CPID:0x8960`, `BDID:0x0c`, SecureROM `iBoot-1704.10`, currently on stock iOS 12). **Zero bytes have been written to the iPad.** Testing is currently paused at `gaster pwn` (`Stage: SETUP` hang/reboot loop on the host's AMD Ryzen 9 5900HX `xhci_hcd` USB controller without an external USB 2.0 hub).
- **Free disk space on host `/`:** `53 GB` (`565G` total, `483G` used).
- **License:** GPL-2.0-or-later (matching upstream `KiwiOnGit/Skeuse` and `RosemGuy/Sundance`).

---

## 2. Host Environment & Gitignored Local Dependencies

- **Host OS / Kernel:** Linux x86_64, `7.3.11-arch1-2` (Arch Linux)
- **Host CPU:** `AMD Ryzen 9 5900HX with Radeon Graphics`
- **Host PCI USB Controllers:**
  - `0000:04:00.3` (AMD Renoir/Cezanne USB 3.1, `xhci_hcd`) → `usb1` (480M) / `usb2` (10000M). Both tested external ports (`usb 1-1`, `usb 1-2`, `usb 1-4`) sit here.
  - `0000:04:00.4` (AMD Renoir/Cezanne USB 3.1, `xhci_hcd`) → `usb3` (480M, holds internal fingerprint/BT/webcam on ports 1–3) / `usb4` (10000M).
- **Gitignored third-party repos & tools (already present locally):**
  - `third_party/Skeuse/` — cloned from `KiwiOnGit/Skeuse` (HEAD `fbdb7b0`, tag `v1.3.1`).
  - `third_party/Legacy-iOS-Kit/` — pinned rev `63179c3b4fe9d070bb0026f76feff8e763d1f37d` (`gaster`, `irecovery`, `img4`, `img4tool`, `iBoot64Patcher`, `hfsplus`, `KPlooshFinder`, `kerneldiff`, `tsschecker`, `sshpass`, `iproxy`, etc.).
  - `third_party/theos/` — L1ghtmann `iOSToolchain-x86_64` (clang 11.1.0) + `iPhoneOS16.5.sdk` (SHA-256 verified).
  - `venv/` — Python venv with `pyimg4==0.8.9`, `remotezip`, `numpy`, `capstone`, `unicorn`, `zstandard`.
  - `release/skeuse-overlay.tar` — Skeuse v1.2.9 overlay (24 MB).
  - `work/release/skeuse-kernel.delta` — Skeuse v1.2.9 kernel delta (216 KB).
- **Gitignored local IPSWs (all SHA-1 verified against Apple):**
  - `ipsw/iPad3,5_6.1.3_10B329_Restore.ipsw` — `e2765c0d546a0edb21241aeb56c53dbfe6c1f684` (1.2 GB)
  - `ipsw/iPad_64bit_10.2.1_14D27_Restore.ipsw` — `b0fd88bff3878b2ffc35ffed439a6f2961c7c074` (2.3 GB)
  - `ipsw/iPad_64bit_TouchID_10.2.1_14D27_Restore.ipsw` — `382cdac23ed5bb617ef99b2cc583e89d7cee585d` (2.49 GB)
- **Gitignored extracted root filesystems (intermediate `.dmg` files deleted):**
  - `work/rootfs/ios6_ipad/` (`iPad3,5` 6.1.3, 49,527 entries + `work/rootfs/ios6_ipad_owners.json`)
  - `work/rootfs/ios10_ipad/` (`iPad_64bit` 10.2.1, 123,401 entries)
  - `work/rootfs/ios10_ipad_touchid/` (`iPad_64bit_TouchID` 10.2.1, 124,871 entries)
- **Upstream diff note:** Compared `/home/kenzie/Projects/Sundance-XL` (at base `6b1b32e`) vs `RosemGuy/Sundance`: code was identical; only `README.md`, `docs/img/logo*`, and `gui/logo.png` differed (`README.ru.md` removed).
- **Note on starting `README.md`:** Base commit `6b1b32e` inaccurately claimed `iOS 6.1.4 / Tested only for iPad4,5`. Fixed to reflect reality.

---

## 3. Authoritative Device Matrix & Key Architectural Findings

Verified via `api.ipsw.me/v4/device/<id>`, Apple `14D27` `BuildManifest.plist`, decrypted `14D27` DeviceTrees, and `BlueTool` ARM64 disassembly:

| Model | Name | Board AP | BDID | Kernel Group | MT Props | WLAN Module | BT HCD | Audio Tuning | ISP `sensor-type` | Touch ID |
|---|---|---|---|---|---|---|---|---|---|---|
| `iPad4,1` | iPad Air (Wi-Fi) | `J71AP` | `0x10` | `j71` | `J71.mtprops` (`multi-touch,j72`) | `syrah` (`ehci0`) | `Syrah` | `J71` | `0x20` | No |
| `iPad4,2` | iPad Air (Cellular) | `J72AP` | `0x12` | `j71` | `J72.mtprops` (`multi-touch,j72`) | `dureza` (`ehci0`) | `Dureza` | `J72` | `0x21` | No |
| `iPad4,3` | iPad Air (China Cell.) | `J73AP` | `0x14` | `j71` | `J73.mtprops` (`multi-touch,j72`) | `syrahc` (`ehci0`) | **`Dureza`** | `J73` | `0x22` | No |
| `iPad4,4` | iPad mini 2 (Wi-Fi) | `J85AP` | `0x0a` | `j85` | `J85.mtprops` (`multi-touch,j85`) | `vidal` (`ehci1`) | `Vidal` | `J85` | `0x30` | No |
| `iPad4,5` | iPad mini 2 (Cellular) | `J86AP` | `0x0c` | `j85` | `J86.mtprops` (`multi-touch,j85`) | `seyval` (`ehci1`) | `Seyval` | `J86` | `0x31` | No |
| `iPad4,6` | iPad mini 2 (China Cell.) | `J87AP` | `0x0e` | `j85` | `J87.mtprops` (`multi-touch,j85`) | `vidalc` (`ehci1`) | **`Seyval`** | `J87` | `0x32` | No |
| `iPad4,7` | iPad mini 3 (Wi-Fi) | `J85mAP` | `0x32` | `j85m` | **`J85m.mtprops`** (`multi-touch,j85`) | `villarda` (`ehci1`) | **`Vidal`** | **`J85m`** | `0x30` | Yes (`spi3`) |
| `iPad4,8` | iPad mini 3 (Cellular) | `J86mAP` | `0x34` | `j85m` | **`J86m.mtprops`** (`multi-touch,j85`) | `villardb` (`ehci1`) | **`Seyval`** | **`J86m`** | `0x31` | Yes (`spi3`) |
| `iPad4,9` | iPad mini 3 (China Cell.) | `J87mAP` | `0x36` | `j85m` | **`J87m.mtprops`** (`multi-touch,j85`) | `villardc` (`ehci1`) | **`Seyval`** | **`J87m`** | `0x32` | Yes (`spi3`) |

### Key Technical Decisions & Discoveries
1. **Native iOS 6.1.3 (`10B329`), NOT 6.1.4:** Apple never shipped iOS 6.1.4 for iPads. We stage from real `iPad3,5_6.1.3_10B329_Restore.ipsw` (`armv7s`, `idiom=pad`, 2048x1536, `P102AP.plist` with `ipad`, `hidpi`, `displayport`, `hall-effect-sensor`, `multitasking-gestures`).
2. **Selective extraction from `release/skeuse-overlay.tar`:** Never apply the iPhone overlay blindly on iPad (it has iPhone apps, `N69AP.plist`, iPhone DSC). `port_rootfs_ipad.py` extracts only cross-platform Skeuse shims/TLS assets, the `dyld64` SKZ1 delta, plus the **POSIX shell/coreutils + OpenSSH runtime** (`bin/bash`, `bin/sh -> bash`, `sbin/halt -> reboot`, `coreutils`, `sshd`, `sshd-keygen-wrapper`, `sftp-server`, `pam.d/sshd`, `libreadline`/`libhistory`/`libncurses`/`libcrypto`/`libssl`/`libpam`).
3. **3 unique 10.2.1 kernels across all 9 iPads** (core kernel `0x0..0x538000` is byte-identical to `n51` except 28 Mach-O header words):
   - `j71` (`j71`==`j72`==`j73`): SHA-256 `306051535b0f0b5edf2fc88aa802a88e10528d8d3b1bef77ba70e2db6935aa1c`, raw `23,642,112` + KPP `28,672`.
   - `j85` (`j85`==`j86`==`j87`): SHA-256 `5841e486c1c5b206b2559ce90b462400d0771a2e8b89e3c251f100ae00e7acc5`, raw `23,642,112` + KPP `28,672`. Cave `0x136e8c0` splits into 2 runs (`0xa77040` 2688B + `0x117f040` 2836B, `109 -> 110` runs) — fixed in `tools/port_kernel_a7.py`.
   - `j85m` (`j85m`==`j86m`==`j87m`): SHA-256 `b7705c8335ae843bf165e52c97ebf91f397ecb739c1dc1525247dc5a088d749a`, raw `23,986,176` + KPP `28,672`.
4. **Public keys:** All `iPad4,1..4,9` `14D27`, `iPad4,{1,4,7}` `16A366`, and `iPad3,{4,5,6}` `10B329` public keys exist on `LukeZGD/Legacy-iOS-Kit-Keys` commit `033cbc09511de587e1ea4255e26662be543cbb51`. Fetched locally to gitignored `boot/<board>/keys.txt` by `tools/fwkeys.py --device`.
5. **Hardware differences vs iPhone 5s (`n51ap`):**
   - Display: eDP 2048x1536 (`lcd,edp`, `AppleDPDisplay`/`AppleDPRepeater`/`AppleSamsungDPTX`/`IODisplayPortFamily`).
   - Wi-Fi/BT: `BCM4324B5` (`wifi/4324b5`); `wifiFirmwareLoaderLegacy` has identical `sandbox_init` BL sites `[0x5858, 0x58b8]` in both `ios10_ipad` and `ios10_ipad_touchid`.
   - BlueTool HCDs: TouchID `BlueTool` has **NO** `"Villard"` HCD blobs; `iPad4,7` maps to `Vidal`, `iPad4,8`/`4,9` map to `Seyval`, and `iPad4,3`/`4,6` map to `Dureza`/`Seyval`, at shifted file offsets with identical SHA-256 hashes. Resolved dynamically via `device/ipad/extract_bluetool_hcd.py` (`capstone` `skipdata=True`) with pinned SHA-256 verification in `port_rootfs_ipad.py`. Boot scripts default to `MUR` (both `MUR` and `USI` staged).
   - Cameras (`H6ISP`): `OV5690` (5MP rear, `6221`/`6222` @ `0xe7000`/`0xeb000`) + `OV9760`/`OV9762` front, exact DT `sensor-type`, NO torch/flash, NO vibrator, 720p encoding cap.
   - Audio: `cs42l81` (+MAX98711 on `j71`) on Air; `cs42l81` + 2x `cs35l19` on mini 2/3.
   - Board-ID slot on 6.1.3: Repurposed `P103\0` (`0x1c`) in `VirtualAudio` (`0x20d404`) and `locationd` (`0x38a06a` / `0xfac40` -> `0x1a` Wi-Fi-first or `0x1b` cellular).
   - `patch_dsc_613.py`: 79 non-16K patches (keeps native 4K pages via `radar_20804515=0 -use_hwpagesize`). Disassembly verified; refuses non-iPad models.
   - `patch_dsc64_xpc6.py`: applies 5 changes cleanly to both `ios10_ipad` and `ios10_ipad_touchid` `dyld_shared_cache_arm64`.
   - `libSkeuSECompat.dylib` injection: Injected into `Applications/MobileSafari.app/Info.plist` (`LSEnvironment`), `installd`, `lockbot`, and GPU/video dylibs. **Global `com.skeuse.substrate.plist` is intentionally deferred** until hardware testing because upstream `skeuse_model5.c` spoofs `iPhone5,1`/`N41AP` and `skeuse_sbfix.c` checks `fairplayd.N41`/`iPhone8,4`. Also note `libSkeuSESafari.c` has `320x460`/`640x920` zero-bounds fallback (lines 882, 1031) to check on hardware.
   - Cellular Wi-Fi-first mode (`wifi_only_mode` in `port_rootfs_ipad.py`): Cellular models default to stripping telephony caps, injecting `libA5sLocGuard.dylib`, setting `locationd` hw byte to `0x1a`, and parking `CommCenter*` until baseband support is brought up (`--with-cellular` opts out).

---

## 4. Commit History (`main`, ahead of `origin/main` `6b1b32e`)

1. `3d0fa5f` — Add authoritative A7 iPad device profiles and port plan (`device/profiles.py`, `docs/PORT_PLAN.md`)
2. `b8d867e` — Add unified A7 kernel delta porter, builder, and auditor (`tools/port_kernel_a7.py`, `tools/make_kernel_a7.py`, `tools/audit_refs_a7.py`)
3. `e3f2835` — Add native iPad 6.1.3 device layer and parameterized A7 builders (`device/ipad/`, `device/build_{gpu,video,camera}.py`)
4. `511b7d5` — Parameterize build, boot, SSHRD, and install scripts for A7 iPads (`tools/fwkeys.py`, `tools/sshrd.sh`, `prepare.sh`, `build-{iboot,kernel,rootfs}.sh`, `boot-{ios6,ssh}.sh`, `disk-check.sh`, `flash-ios6.sh`, `ios6`)
5. `7607990` — Add A7 port test suite and update docs and worklog (`tools/test_a7_port.py`, `docs/{COMPATIBILITY,WORKLOG}.md`, `README.md`)
6. `2637882` — Fix cellular BT HCD mapping, kernelcache path, and iPad `ios6` setup (`device/profiles.py`, `prepare.sh`, `build-rootfs.sh`, `ios6`)
7. `13391ff` — Add BlueTool HCD extractor, POSIX/OpenSSH runtime, and SSHRD tests (`device/ipad/extract_bluetool_hcd.py`, `device/ipad/port_rootfs_ipad.py`, `tools/test_a7_port.py`)
8. `29a619e` — Use TouchID `J85m`/`J86m`/`J87m` assets and dynamic pinned BlueTool HCDs
9. `bf9f54c` — Update compatibility matrix, worklog, and READMEs for all 9 A7 iPads
10. `3ef26ec` — Add `iPad4,5` Wi-Fi-first rootfs mode and fix `tools/ssh.sh` for iPads (`third_party/Legacy-iOS-Kit` fallback for `sshpass` + iPad USB PID `12ab`/non-DFU selection instead of hardcoded `bcdDevice=0601`)
11. `250b066` — Fix `pipefail` `SIGPIPE` bypass in `apple_mfi_fastcharge` check (`boot-ssh.sh`, `boot-ios6.sh`: `lsmod | grep -q` → `[ -d /sys/module/apple_mfi_fastcharge ]`)
12. `b602044` — Skip `gaster pwn` when DFU device already reports `PWND:` (`boot-ssh.sh`, `boot-ios6.sh`)
13. *(this commit)* — Final `README.md`, `docs/COMPATIBILITY.md`, and `docs/WORKLOG.md` handoff update and push to GitHub.

---

## 5. Built Artifacts & Automated Verification (All Gitignored)

### Boot Chains & Patched Kernels (`boot/<board>/` — all 9 boards)
- `boot/{j71,j72,j73,j85,j86,j87,j85m,j86m,j87m}/`: `iBSS.img4`, `iBEC.img4` (`rd=md0`), `iBEC.full.img4` (`rd=disk0s2`), `DeviceTree.img4`, `kernel.stage{1,2,3}.{im4p,img4}`.
- All 63 IMG4s pass `img4tool`.
- All 3 kernel groups (`j71`, `j85`, `j85m`) audited (`0` suspicious refs) with `audit_refs_a7.py`, KPP round-trip verified (`28,672` B), and Unicorn-emulated AKS stubs verified (`0..63`, `0x100..0x13f`).
- `iPhone6,1` (`n51`) kernel porting/audit/Unicorn and `fwkeys.py 14D27 iBSS iBEC` verified with zero regression.

### iOS 12.0 (`16A366`) SSH Ramdisks (`boot/ssh/<board>/` — 4 boards)
- `boot/ssh/{j71,j85,j86,j85m}/`: 7 IMG4s each (`iBSS`, `iBEC.check` with `nand-readonly=1`, `iBEC.install` with `nand-enable-reformat=1`, `DeviceTree`, `Trustcache`, `Kernelcache`, `RestoreRamdisk` built from `048-08497-242.dmg`). All 28 IMG4s pass `img4tool`.

### Native iPad iOS 6.1.3 (`10B329`) RootFS Images (`work/rootfs/image_<board>/` — 4 boards)
- `iPad4,1` (`j71`):
  - `root.tar`: `49800` entries, `2612633600` B, SHA-256 `262fd3ac840f41e7f297ced3655c4eb402e16be58bc0e02bb28b54855ee15e95`
  - `data.tar`: `66` entries, `190474240` B, SHA-256 `e107564f8e7bc3f179d13130989368bf515a0d4fbe7efa499ab891c88a17e7a5`
- `iPad4,4` (`j85`):
  - `root.tar`: `49799` entries, `2612551680` B, SHA-256 `36ea9dcce933b6d26cb7f097a77e3f583bf8250ba9e2da6b95dbdc6174d41b15`
  - `data.tar`: `66` entries, `190474240` B, SHA-256 `6242c1a2e3c464367834d7dc0c27458d76baf1cb1aae97943cd542d04bbadf9c`
- `iPad4,5` (`j86`, Wi-Fi-first mode):
  - `root.tar`: `49800` entries, `2612633600` B, SHA-256 `78ba66e618d2aa6c193615dfdc03ad1ed99dd3e26606e3fbbd298485470b1219`
  - `data.tar`: `66` entries, `190474240` B, SHA-256 `e2f1f2b759f8565edc50c6b614e5a08a0885e1818ed11512b899c6e92619ee87`
- `iPad4,7` (`j85m`):
  - `root.tar`: `49789` entries, `2613534720` B, SHA-256 `970fb9091b3cc52b32fc8fc6417557a361198ce455c44b32f2d0a3e61a7bcc31`
  - `data.tar`: `66` entries, `190474240` B, SHA-256 `0f6a0b9eee7c2ffdb2b10dbed0ec412129504dcf91b122e85670b04c764eae72`

### Passing Checks
- `venv/bin/python tools/test_a7_port.py`: 6/6 sections PASS (`profiles`, DFU matching/refusals, `iPad4,1`/`4,4`/`4,5`/`4,7` boot/kernel/SSHRD(7), `patch_dsc_613.py` non-iPad refusal, 33 checks per rootfs image, installer safety refusals).
- `patch_dsc_613.py --check`: `would apply 79, already 0` for all 9 models on stock `ios6_ipad`; `would apply 0, already 79` on `stage_{j71,j85,j86,j85m}`.
- `patch_dsc64_xpc6.py --check`: `patched` on `stage_{j71,j85,j86,j85m}`.
- All custom `LaunchDaemons`, POSIX/OpenSSH files, symlinks, all 5 `flash-ios6.sh` `pad` `xxd` cache byte checks (`156475888`, `156231416`, `155453624`, `48822790`, `2639952`), and all 6 tar owner checks PASS on `j71`, `j85`, `j86`, `j85m`.

---

## 6. Real-Hardware Bring-Up Log: `iPad4,5` (`J86AP`, `BDID:0x0c`) — 2026-12-29

- **Device confirmed via USB:** `05ac:1227` (`CPID:8960`, `BDID:0C`, `SRTG:[iBoot-1704.10]`), and in normal iOS 12 mode `05ac:12ab` (`bcdDevice=4.05`). **No data written to the iPad at any point.**
- **Key host findings discovered during attempts:**
  1. **`usbmuxd --no-preflight`:** Already running on the host (`sudo ./usb-ssh.sh` switched it).
  2. **`apple_mfi_fastcharge` auto-reload trap:** Module has wildcard modalias `usb:v05ACp*`.
     - Initially `/run/modprobe.d/` did not exist (`mkdir -p` needed).
     - `sudo udevadm control --reload` did **not** make `systemd-udevd` (systemd 263) re-read `/run/modprobe.d/no-apple-mfi.conf`, so `apple_mfi_fastcharge` reloaded immediately on `Stage: RESET`!
     - Fix: `sudo mkdir -p /run/modprobe.d`, write `blacklist apple_mfi_fastcharge` + `install apple_mfi_fastcharge /bin/false`, then **`sudo systemctl restart systemd-udevd`**, then `sudo rmmod apple_mfi_fastcharge`. After this, `[ -d /sys/module/apple_mfi_fastcharge ]` stayed unloaded across all DFU resets.
     - **Host cleanup reminder:** `sudo rm -f /run/modprobe.d/no-apple-mfi.conf && sudo systemctl restart systemd-udevd` (or reboot).
  3. **`pipefail` `SIGPIPE` script bug caught & fixed (`250b066`):** `lsmod | grep -q '^apple_mfi_fastcharge'` under `set -o pipefail` exited `141` (`SIGPIPE`) and silently bypassed the check when the module sat at line 2 of `lsmod`. Replaced with `[ -d /sys/module/apple_mfi_fastcharge ]` in `boot-ssh.sh` and `boot-ios6.sh`.
  4. **Cable comparisons:**
     - **Old USB-A → Lightning cable** (user noted it is worn/flaky): enumerated cleanly on `usb 1-2` and `usb 1-4` (with earlier intermittent `-90`/`-110` errors and disconnects in normal mode — **not safe for `flash-ios6.sh`** without replacing).
     - **New USB-C → Lightning cable**: failed raw USB handshake on `usb 1-1` (`error -71` / `error -110`, `Device not responding to setup address`, `unable to enumerate USB device`) even after flipping both connectors and cleaning the iPad's Lightning port — iPad only charged.
  5. **`gaster pwn` results (with `apple_mfi_fastcharge` confirmed unloaded):**
     - `usb 1-2` (`04:00.3` `xhci_hcd`): `Stage: RESET` `ret: true` → hung at `Stage: SETUP`, iPad rebooted to home screen.
     - `usb 1-4` (laptop's built-in "USB 2.0" port, still routed through `04:00.3` AMD Ryzen 9 5900HX `xhci_hcd`):
       - Run 1 (replugged cable between `RESET` and `SETUP`): `RESET (true) → SETUP (true) → SPRAY (true) → PATCH (true: "Unplug and replug the device now (at least 2 times)")` → looped back to `RESET → SETUP` and rebooted to iOS.
       - Subsequent runs (`USB_TIMEOUT=5 USB_ABORT_TIMEOUT_MIN=0` and `USB_TIMEOUT=5 USB_ABORT_TIMEOUT_MIN=5`): stuck at `Stage: SETUP` (`ABORT_TIMEOUT_MIN=5` stayed cleanly in DFU `05ac:1227` with zero kernel USB errors for >3 min until `Ctrl+C`).
  6. **Root cause conclusion:** Classic **AMD Ryzen (`04:00.3` `xhci_hcd`) + A7 (`S5L8960X`) `gaster` timing issue** (potentially worsened by the worn cable). User has no USB 2.0 hub on hand and only an Android phone otherwise; user also mentioned an Intel PC running Windows.
- **Technical questions resolved with user:**
  - *Need to downgrade from iOS 12 to iOS 10 first?* **No** — iOS 12 on the device is fine; 10.2.1 is build input only.
  - *Can we virtualize a USB controller (QEMU/VM/VFIO)?* **No** — emulated USB still passes through host `usbfs` and the same physical AMD `xhci_hcd`, adding jitter; VFIO still passes the same AMD silicon.
  - *Guaranteed instant on an Intel PC running Windows?* **No** (A7 is still finicky, worn cable still matters), though odds are much higher; scripts are Linux-only, so the cleanest test is a **Linux live USB** on the Intel PC testing `sudo ./gaster pwn` first (4.5 MB binary) without modifying Windows.
  - *Is untethered possible?* **No** for Sundance-XL (SecureROM verifies signatures; patched 10.2.1 kernel + custom `boot-args` require RAM-only `checkm8`). Side note: stock **iOS 10.3.3** is OTA-signed for `iPad4,5` via Legacy iOS Kit, but still needs one `checkm8` pwn to restore.

---

## 7. Exact Next Steps to Resume

1. **Get a working `gaster pwn` path** (do NOT wipe iOS 12 until `gaster pwn` succeeds reliably, since Sundance-XL is tethered):
   - Option A: Put a **plain external USB 2.0 hub** (not USB 3.0) between this laptop's `usb 1-4` and a snug **MFi USB-A → Lightning** cable.
   - Option B: Boot a **Linux live USB** on the Intel PC; test `sudo ./third_party/Legacy-iOS-Kit/bin/linux/x86_64/gaster pwn` first. If it prints `Now you can boot untrusted images.`, copy the repo scripts + `third_party/Legacy-iOS-Kit/bin/linux/x86_64/` + `boot/j86/` + `boot/ssh/j86/` + `work/rootfs/image_j86/` (~3 GB total) and ensure `usbmuxd` + `libusbmuxd-tools` (`iproxy`) are installed.
   - Option C: Check if any untested port on the Ryzen laptop enumerates on **`Bus 003`** (`04:00.4` instead of `04:00.3`).
2. **Run read-only storage verification first (writes nothing):**
   ```sh
   sudo DEVICE=iPad4,5 ./boot-ssh.sh check
   DEVICE=iPad4,5 ./disk-check.sh
   ```
   Inspect `work/flash/check-*/report.txt` and verify GPT state (`stock`, `dualboot`, `replaced`, or `clean`).
3. **Only after read-only check passes AND user has a reliable cable + Find My iPad OFF + battery > 50%:**
   - Save `work/flash/CHECK_OK`, run `sudo DEVICE=iPad4,5 ./boot-ssh.sh install`, then `DEVICE=iPad4,5 ./flash-ios6.sh` (run 1 writes GPT & reboots; re-enter DFU, `boot-ssh.sh install`, run 2 formats & writes `root.tar` + `data.tar`).
   - Boot tethered with `sudo DEVICE=iPad4,5 ./boot-ios6.sh full` (or try `stage1` / `stage2` if debugging panics).
   - Photograph verbose boot text/panics on screen and debug iteratively.
4. **Post-boot hardware checks (once SpringBoard or SSH comes up):**
   - Display (eDP 2048x1536, orientation, backlight), multitouch + sleep/wake (`DisablePowerForUILock`), GPU (`a5s_glcd`), Wi-Fi (`seyval.trx`, `wifiFirmwareLoaderLegacy`, `a5s_wifi_dhcp.sh`), BT (`Seyval` `MUR` vs `USI`), audio (`cs42l81` + 2x `cs35l19`, mic), cameras (`OV5690`/`OV9760`/`OV9762`), M7 Oscar, ALS/prox, Smart Cover Hall sensor, battery/charging, USB SSH & IPA install, Safari (`libSkeuSESafari.c` zero-bounds fallback `320x460`/`640x920`), and whether to enable global `libSkeuSECompat.dylib` without `skeuse_model5.c` spoofing `iPhone5,1`/`N41AP`.
5. **Later milestones (deferred until Wi-Fi-first boot works):**
   - Cellular baseband / CommCenter bring-up (`iPad4,2`/`4,3`/`4,5`/`4,6`/`4,8`/`4,9`).
   - Touch ID / Mesa + signed SEP (`iPad4,7`/`4,8`/`4,9`).
   - `gui/ios6gui.py` device selector (currently hardcoded to `iPhone6,1` paths).
