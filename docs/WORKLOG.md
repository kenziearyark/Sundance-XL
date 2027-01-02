# Sundance-XL Engineering Worklog

Complete, chronological handoff document so any engineer can resume Sundance-XL with zero lost context. No private device identifiers (ECID/serial), copyrighted Apple firmware, or decryption keys are included.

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

## 2027-01-02 — Live `iPad4,5` Landscape GPU Fix & Auto-Jailbreak (Cydia 1.1.30)

- **Landscape GPU split-screen root cause & fix (`CA_DISABLED_EXTENSIONS=GL_APPLE_tile_order_rot`):**
  - Captured live `fb_land4.png` (`1536×2048` raw IOSurface) showing the active `2048×1536` landscape Home Screen drawn 180° rotated inside `y=0..1535` (status bar `17:24` centered at `x=1024`, `100%` at `x=8..120`, `Safari` clipped off) while `y=1536..2047` remained frozen on the old dock.
  - Disassembled iOS 6.1.3 `QuartzCore` (`0x32df0f2e`, `0x32d4e0fa`, `0x32d622be`, `0x32d625a0`): `QuartzCore` enables `GL_APPLE_tile_order_rot` (`0x8A79` → `0x8A7D`) specifically when rotation is `90°`/`270°` and dimensions are multiples of 32 (`1536`, `2048`).
  - Added `CA_DISABLED_EXTENSIONS=GL_APPLE_tile_order_rot` (alongside `CA_NO_ACCEL=0`, `CA_ENABLE_OGL=1`, `CA_ENABLE_TILING=0`, `CA_DISABLE_DETACHED=1`) to `com.apple.backboardd.plist` live on `iPad4,5` and saved it into `device/ipad/port_rootfs_ipad.py`.
  - Confirmed live via `work/flash/fb_fixed.png` (full `2048×1536` landscape, 5 columns × 4 dock icons, crisp, zero split, zero lag) and user confirmation.
- **Linux-native automatic jailbreak (`device/ipad/build_jb_bootstrap.py` + `jb_packages.json`):**
  - Pinned 37 MD5-verified Telesphoreo `ios/793.00` packages + `cydia` `1.1.30` (`ios/847.21`) + `rtadvd` `307.0.1-2` (required by `network-cmds` on iOS `< 9.0`).
  - Adapted Skeuse's `build_jb_bootstrap.py` to Linux using Theos `lipo` + `ldid` (thinning `Cydia`, `cydo`, and `cydia postinst` from `armv6+arm64` to `armv6`, verified identical entitlements on `Cydia`), skipping existing `stage_$BOARD` overlaps (73 files kept, protecting working OpenSSH/bash/tar/coreutils/PAM), patching `firmware.sh` (`uname -p == unknown` → `arm`), creating `/var/lib/dpkg/lock`, writing Saurik + BigBoss sources, and adding `com.sundance.substrate.plist` to load `/Library/LaunchDaemons`.
  - Wired into `build-rootfs.sh` automatically for all A7 iPad builds (opt out via `NO_JB=1`).
- **Live install & verification on `iPad4,5` (`10B329`):**
  - Verified `conflicts=0` before extracting `work/jb/out_j86/{root,data}.tar` (`24 MB` + `270 KB`; `436M` free on `/`, `26G` free on `/private/var`).
  - Verified setuid bits: `cydo` `6755`, `su` `4555`.
  - `/usr/libexec/cydia/firmware.sh` succeeded (`107` total packages incl. `firmware`, `gsc.ipad`, `cy+*`; `/User -> /var/mobile` symlink created).
  - `su -s /bin/sh -c /usr/bin/uicache mobile` succeeded; `com.sundance.substrate` loaded (`exit 0`).
  - `/usr/bin/apt-get update` fetched Saurik + BigBoss cleanly (`1586 kB` in 3 s).
  - Caught missing `rtadvd` via `apt-get check`, added it to `jb_packages.json`, tested live `apt-get -y install rtadvd`, verified `apt-get check` exited `0`, and resprung SpringBoard.
- **Image rebuild & checks:**
  - Rebuilt `work/rootfs/image_j86/{root.tar,data.tar,manifest.txt}` (`root.tar` 50864 entries, `data.tar` 142 entries, 37 dpkg packages incl. `rtadvd` + `lib/dpkg/lock`, `GL_APPLE_tile_order_rot` disabled in `com.apple.backboardd.plist`).
  - Note: `work/rootfs/stage_j86` predates the later `port_rootfs_ipad.py` and `build_gpu.py` updates (`OpenGLES.framework/OpenGLES`, `GLEngin1.bundle` symlink, `cc_fips_test` disable, `stdMuxPTPEthValIDA`, `AdditionalLanguages.plist`). The live `iPad4,5` already has all of them; run a full `DEVICE=iPad4,x ./build-rootfs.sh` before any future reflash of `j86`, `j71`, `j85`, or `j85m`.
  - Verified `bash -n build-rootfs.sh`, `py_compile device/ipad/build_jb_bootstrap.py`, `tools/test_a7_port.py` [1/6]–[4/6] + [6/6], and `image_j86` JB/status/lock/backboardd assertions.

## 2027-01-02 — Native GTK 4 + libadwaita UI (`./sundance-xl`) & One-Click Tethered Boot

- Added [gui/sundance_xl_gui.py](gui/sundance_xl_gui.py) and [sundance-xl](sundance-xl) launcher using preinstalled GTK 4.24 + `libadwaita 1` (zero pip downloads; keeps upstream `gui/ios6gui.py` untouched for `USE_QT=1`).
- Updated [ios6](ios6):
  - `gui()` now launches `gui/sundance_xl_gui.py` automatically when GTK4 + Adw are available.
  - Added `boot_ready()` (requires only `boot/<board>/` files, not `rootfs` `manifest.txt`), `usb_dfu_present()` (`sysfs` `05ac:1227`), and `run_root()` (uses `sudo env KIT=... THEOS=... DEVICE=... NO_JB=...` only when non-root `irecovery -q` cannot access the device).
  - `dfu()` now polls `sysfs` `05ac:1227` during the countdown and skips straight ahead when already in DFU.
- UI features: live USB/DFU status bar, all 10 device profiles (`iPad4,1`–`iPad4,9`, `iPhone6,1`), prominent one-click **Boot iOS 6 (Tethered)** button, **Auto-install Cydia** switch (`NO_JB=0/1`), guided DFU countdown page, masked `sudo` prompt (never saved/logged), double erase confirmations, expandable log with copy button, IPA installer picker, and USB SSH terminal launcher.
- Verified: `bash -n ios6 sundance-xl`, `py_compile gui/sundance_xl_gui.py`, live Wayland window launch with zero GTK warnings (escaped Pango `&amp;` and `use_markup=False` on dynamic status rows), and live `PtyJob` run of `./ios6 check` (18 rows, `Everything is here.`, exit `0`). Detected live `05ac:1227` DFU device and `iPad4,5` `boot_ready=True` / `install_ready=True`.
- Follow-up UX polish: added live contextual action banner in `gui/sundance_xl_gui.py` (with 200 ms USB polling during `gaster` replug) to surface `Unplug and replug` with live `Connected` → `Disconnected` → `Reconnected (1/2, 2/2)` feedback, `fingerprint reader` prompts, `Stage: RESET/SETUP/SPRAY/PATCH` subtitles, 10 s DFU stall tips, `waiting for SSH` replug guidance, and clearer terminal wording in `boot-ios6.sh`/`boot-ssh.sh`.

## 2027-01-02 — Live Diagnostics: Safari `.mobileconfig`, Veteris Hidden Icon Fix, iCloud Status

- **Veteris (and Cydia) hidden from Home Screen — FIXED live & in build:**
  - `Veteris.app` (`4.2.3`, valid thin `armv7`) was present, registered under `System` in `com.apple.mobile.installation.plist`, and launched via `uiopen veteris://`, yet absent from `IconState.plist` and `com.apple.IconsCache`.
  - Root cause: `J86AP.plist` sets `hide-non-default-apps=True`, and `com.apple.springboard.plist` lacked `SBShowNonDefaultSystemApps=True`, so SpringBoard hid non-default `/Applications/*.app` bundles whenever `IconState.plist` rebuilt (also hid `Cydia` after rebuilding `com.apple.mobile.installation.plist`).
  - Fixed live on `iPad4,5` (`SBShowNonDefaultSystemApps=True` + respring): `IconState.plist` and `IconsCache` now contain `com.saurik.Cydia`, `com.victorlobe.veteris`, and `com.apple.weather` (note: `Weather.app` is also visible under this flag unless removed separately). Persisted default in `device/ipad/build_jb_bootstrap.py`.
- **Safari → Settings (`tlsroot.litten.ca`) — Port limitation identified:**
  - `/private/var/mobile/Library/Logs/skeuse_webd2.log` confirmed `skeuse_webd2` downloaded `https://tlsroot.litten.ca/beeg.mobileconfig` (`200 OK`, `80890` B) and failed with `WebKitErrorDomain code=102 desc=Frame load interrupted` because `skeuse_webd2` has no `.mobileconfig` download-to-`Settings`/`profiled` handoff.
  - Note: our port already ships `third_party/Skeuse/deploy/rootcas/TrustStore.sqlite3` with 5 modern root CAs (`DigiCert Global Root G2/G3`, `Apple Root CA - G2/G3`, `ISRG Root X1`). `beeg.mobileconfig` carries 31 additional roots (and currently serves unquoted XML attributes after CMS unwrapping: `<?xml version=1.0 ...?>`).
- **iCloud — Upstream limitation:**
  - Upstream Skeuse lists `iCloud/iMessage` as `in progress`. Blockers: no `skeuse_gsad` 2FA/GSA bridge (`libSkeuSE2FA.c` is draft), `com.apple.ubd` is parked in `System/Library/LaunchDaemons.a5s-off/`, and `skeuse_sbfix.c` only rewrites `iPhone8,4` `clientInfo`.

## 2027-01-02 — Veteris Launch Hang (`0x8badf00d`) Root Cause & Permanent DSC Fix

- **Symptom:** Veteris `4.2.3` opened to a black screen for ~20–30 s and was killed by SpringBoard/backboardd with `0x8badf00d` (`failed to launch in time`).
- **Root cause:**
  - In [device/ipad/patch_dsc_613.py](device/ipad/patch_dsc_613.py), `libmacho _NXGetLocalArchInfo` (`0x94408b8`) still carried Skeuse's iOS 6.1.4 (`iPhone5,1`) PC-relative delta `0x01b78ab8` (`48f6b820c0f2b71078447047`), which pointed to `0x3afb937c` (28 bytes of zeroes) on iPad 6.1.3 (`10B329`) instead of `libmacho.__DATA` (`0x3afe8000..0x3afe9000`).
  - On `iPad4,5`, `NXGetLocalArchInfo()` therefore returned `{ name: NULL, cputype: 0, cpusubtype: 0 }`.
  - Veteris's KSCrash `+[KSSystemInfo currentCPUArch]` -> `_ksmach_currentCPUArch()` passed that `NULL` into `[NSString stringWithUTF8String:]` on the `installCrashHandler` dispatch queue, throwing `NSInvalidArgumentException`. KSCrash's uncaught exception handler (`_kscrashsentry_nsExceptionHandler` -> `_kscrw_i_addStringElement` -> `strlen`) hung the process with other threads frozen until `0x8badf00d` fired.
- **Fix:**
  - Disassembled iPad 6.1.3 `dyld_shared_cache_armv7s`: actual `NXArchInfo(armv7s)` (`{ "armv7s", 12, 11, 1, "arm v7s" }`) is at `0x3afe837c` (delta `0x01ba7ab8`, `+0x2f000` vs 6.1.4).
  - Updated `device/ipad/patch_dsc_613.py` line 58 to `47f6b820c0f2ba1078447047` (`movw r0, #0x7ab8; movt r0, #0x01ba; add r0, pc; bx lr`). Audited all 9 caves and remaining `movw`/`movt` sites in `patch_dsc_613.py` — `_NXGetLocalArchInfo` was the only data-address `movw`/`movt` site.
  - Patched all four host staged caches (`work/rootfs/stage_{j71,j85,j85m,j86}/System/Library/Caches/com.apple.dyld/dyld_shared_cache_armv7s`) and verified `patch_dsc_613.py --check` reports `would apply 0, already 79` on all four.
  - Atomically replaced `/System/Library/Caches/com.apple.dyld/dyld_shared_cache_armv7s` on live `iPad4,5` (`before: 48f6b820c0f2b71078447047` -> `after: 47f6b820c0f2ba1078447047`, size `247133147`).
- **Live verification on `iPad4,5`:**
  - Verified with temporary `/Library/MobileSubstrate/DynamicLibraries/VetArchTest.dylib` (in-memory `vm_protect` patch of the exact same 12 bytes, since `CydiaSubstrate`'s `MSHookFunction` is a no-op here): `NXGetLocalArchInfo()` returned `name=armv7s ct=12 cst=11 desc="arm v7s"`.
  - Veteris launched cleanly, survived past the 20–30 s watchdog (cleared `skeuse_tweaks_loading.Veteris`), and rendered its full `Queue` UI (`Doodle Jump HD` downloading) in a live IOSurface capture (`fb_dump 4`).
  - Note: `VetArchTest.{dylib,plist}` is left on `iPad4,5` only to cover the current boot session until the next tethered reboot activates the patched DSC on disk; remove it after rebooting (and remember `veteris_crash_reporting_enabled` is still `False` in `com.victorlobe.veteris.plist` from earlier testing — safe to re-enable once confirmed). All `work/rootfs/image_*` archives still need a full `DEVICE=iPad4,x ./build-rootfs.sh` rebuild before any future reflash.

## 2027-01-02 — Native Apple ID Stack (Anisette + GrandSlam SRP-6a + 2FA + `fairplayd.P102`)

- **Components added** (built automatically by [build-rootfs.sh](build-rootfs.sh) and staged by [device/ipad/port_rootfs_ipad.py](device/ipad/port_rootfs_ipad.py); opt out with `NO_APPLEID=1`):
  - [device/ipad/build_appleid.py](device/ipad/build_appleid.py) — extracts `apple_root_ca.der` (`1215` B, SHA-256 `b0b1730ecbc7ff4505142c49f1295e6eda6bcaed7e2c68c5be91b5a11001f024`) from `ios10_ipad` `dyld_shared_cache_arm64` into `private/etc/ssl/apple_root_ca.der` (never `etc/ssl/`, so `tar` extraction preserves `/etc -> private/etc`), compiles the arm64/armv7s binaries & shims, strips `adid`'s embedded LaunchDaemon plist entitlements quirk, and emits `com.sundance.{adid10,akd10,gsad}.plist` (`UserName=mobile`, no `GroupName`).
  - [device/ipad/appleid/apple_tls_pin.h](device/ipad/appleid/apple_tls_pin.h) — cryptographic Apple Root CA chain verifier (`gsa.apple.com` / `*.apple.com` + leaf CN match). Uses `kSecPaddingPKCS1SHA256 = 0x8004` / `kSecPaddingPKCS1SHA1 = 0x8002`, snapshots peer certs before `SecTrustEvaluate()`, and when iOS 10 `Security.framework` exposes only `[leaf]` without `trustd`, chases the leaf's ASN.1 `IA5String` (`0x86`) `http://certs.apple.com/*.der` AIA `caIssuers` URL over plain TCP, verifying `intermediate -> pinned Apple Root CA` and `leaf -> intermediate` before caching in RAM.
  - [device/ipad/appleid/adid_shim.c](device/ipad/appleid/adid_shim.c) — `LC_DYLD_INFO` bind rebinding preserving `BIND_OPCODE_SET_ADDEND_SLEB` (`0x60`) addends (prevents `SIGBUS` in iOS 10.2.1 `adid`).
  - [device/ipad/appleid/akd_shim.c](device/ipad/appleid/akd_shim.c) — `0600` UNIX socket bridge (`skeuse_akd10.sock`, `getpeereid` uid `0`/`501`), `AKURLSession` TLS pinning, and `xpc_transaction_begin()` so iOS 10 `akd` does not self-kill via `xpc_transaction_exit_clean()` after ~10 s idle.
  - [device/ipad/appleid/sundance_gsad.c](device/ipad/appleid/sundance_gsad.c) — GrandSlam SRP-6a + 2FA helper (`skeuse_gsad.sock`, `0600`, `getpeereid` uid `0`/`501`), dynamic `hw.machine` `X-MMe-Client-Info`, TLS pinning on both `AIASSession` and custom `SundanceGSASessionDelegate`, RAM-only 120 s TTL, `secure_zero()`, no secret logging.
  - [device/ipad/appleid/sundance_appleid.c](device/ipad/appleid/sundance_appleid.c) + `SundanceAppleID.plist` — native 6-digit 2FA alert (`UIAlertView` / `CFUserNotification`) for `AAAccount`, `AuthenticateAttemptOperation` (`itunesstored`), and `IMDAppleIDRegistrationCenter` (`imagent`; `msg userInfo` selector still unverified on real account), plus App Store fallback hooks only when `libSkeuSECompat.dylib` (`_os_log_default`) is absent. Kill switch: `/private/var/tmp/sundance_no_appleid`.
- **Kernel fix:** [tools/make_kernel_a7.py](tools/make_kernel_a7.py) repoints the iPad `aes_bb8` `fairplayd` gate (`j71`/`j85`/`j85m`, leaving `n51` untouched) from `/usr/sbin/fairplayd.N41` to `/usr/sbin/fairplayd.P102` (cave trailing zeroes at `fp_fo + 0x2c`). Repacked and round-trip verified `boot/{j71,j72,j73,j85,j86,j87,j85m,j86m,j87m}/kernel.stage3.{im4p,img4}`.
- **Bugs caught & fixed during live `iPad4,5` bring-up:**
  1. `tar -xpf -` with `etc/ssl/` replaced iOS's `/etc -> private/etc` symlink (broke `getpwnam("mobile")`, `launchd` exit `3`). Restored symlink live and switched `build_appleid.py` to `private/etc/ssl/`.
  2. `kSecPaddingPKCS1SHA256`/`SHA1` were `0x4004`/`0x4002` instead of `0x8004`/`0x8002`.
  3. `SecTrustGetCertificateCount()` only returned `1` (`[leaf]`) without `trustd` (and `SecTrustSerialize()` crashed `akd`), fixed via RFC 5280 AIA chasing (`appleserverauthca1.der`, verified against `Apple Root CA`) using exact ASN.1 `0x86` `IA5String` length (fixing trailing `0x30`/`'0'` `SEQUENCE` byte).
  4. `skeuse_akd10` exited with `signal 9` every ~10 s via `xpc_transaction_exit_clean`; fixed with `xpc_transaction_begin()`.
- **Live verification on `iPad4,5` (zero real credentials used):**
  - Removed temporary test artifacts (`/usr/libexec/*_t`, `/private/var/tmp/ani_test`, `com.skeuse.{adid10,akd10}.test`, host `work/flash/{ani_test,appleid_probe}`).
  - All 3 daemons stay running steadily as `mobile:mobile` (`com.sundance.adid10` PID `6536`, `com.sundance.gsad` PID `6809`, `com.sundance.akd10` PID `6917`) with `0600` sockets and `adi.pb` (`442` B) preserved.
  - `skeuse_akd10.sock` returned `AKD=OK otp_len=40 mid_len=80 rinfo=50660608` (18+ s single PID, zero SSL errors).
  - `skeuse_gsad.sock` with dummy `@icloud.com` credentials returned `GSAD=RSP magic=0x52415347 status=0 plen=0` (`GSA_STATUS_PASSTHROUGH`).
  - `py_compile` passed on `build_appleid.py`, `port_rootfs_ipad.py`, `make_kernel_a7.py`; `bash -n build-rootfs.sh` passed.
  - **Still pending user/reboot verification:** real 2FA Apple ID sign-in in Settings → iCloud & Settings → iTunes & App Stores, FairPlay App Store purchase after a tethered reboot (activates repacked `kernel.stage3.img4` with `fairplayd.P102`), iMessage/FaceTime (`IMDAppleIDRegistrationCenter`), and full `DEVICE=iPad4,x ./build-rootfs.sh` rebuild before any future reflash. `iCloud Drive`/`ubd` sync remains incomplete upstream in Skeuse.

## 2027-01-02 — Real-Hardware Apple ID 2FA + PET Breakthrough on `iPad4,5`

- **Fixes from live `iPad4,5` sign-in testing:**
  1. [device/ipad/appleid/SundanceAppleID.plist](device/ipad/appleid/SundanceAppleID.plist): converted from OpenStep to XML plist and added `<key>Mode</key><string>Any</string>` (without it `skeuse_tweaks` ANDed `Bundles` and `Executables`, so no process matched).
  2. [device/ipad/appleid/sundance_appleid.c](device/ipad/appleid/sundance_appleid.c):
     - Switched primary 2FA prompt from in-process `UIAlertView` (frozen while `Preferences` holds `beginIgnoringInteractionEvents` during sign-in) to SpringBoard `CFUserNotification`, and fixed `UIAlertView` fallback delegate lifetime.
     - Fixed `CFUserNotificationGetResponseValue` call from 2 args `(notif, 0)` (crashed with `EXC_BREAKPOINT` at `+0x6404`) to 3 args `(notif, kCFUserNotificationTextFieldValuesKey, 0)` with `CFString` type check.
     - Retained `error` across `dispatch_async` (fixed `SIGABRT` in `AppleAccountSettings + 0x666e` when falling back on error) and dispatched PET retry + completion handler on the main queue.
     - Added direct `GSA_STATUS_OK` handling on `GSA_CMD_BEGIN` for already-trusted devices.
  3. [device/ipad/appleid/sundance_gsad.c](device/ipad/appleid/sundance_gsad.c):
     - Switched 2FA code validation from `/auth/verify/trusteddevice/securitycode` (HTTP `500`) to `/grandslam/GsService2/validate` with `security-code`, `X-Apple-I-SRL-NO`, and `X-Apple-I-TimeZone`, plus XML plist `ec` parsing (`-21669` -> retry prompt).
     - Extracted `com.apple.gs.idms.pet` directly from `CopyProvidedData(ctx, true)["t"]` (`CopyAppTokensOptions` had returned `err=2`).
     - Added shared `fetch_pet_from_ctx()` used by both already-trusted `handle_begin` (`ec=0`, empty `au`) and post-`validate` `handle_submit`.
     - Added non-secret numeric status logging only (zero passwords, codes, tokens, or emails).
- **Verified live on `iPad4,5` with user's real 2FA Apple ID:**
  - SRP-6a password auth: `begin ec=0 au=trustedDeviceSecondaryAuth http=200`.
  - 6-digit 2FA push + native `CFUserNotification` prompt + `GsService2/validate`: `http=200 ec=0`.
  - Device (`adi.pb`) is now trusted by Apple: `begin_srp ctx=1 ec=0 au=`.
  - Genuine `com.apple.gs.idms.pet` token extracted: `pet(begin_spd) tok=spd tokens=0 err=0 status=2`.
  - `Preferences` retried `POST https://setup.icloud.com/setup/login_or_create_account` with `Authorization: Basic` PET (`auth_len=710`).
- **Remaining blocker for `Settings -> iCloud`:**
  - `setup.icloud.com/setup/login_or_create_account` returns `400 Missing absinthe header or nas qualify header` (confirmed from host test with dummy 500-char password) because `skeuse_sbfix.c` strips `X-Mme-Nas-Qualify: LTQyMDUy` (`-42052`).
  - Live `iPad4,5` is still running the pre-patch kernel (`aes_bb8` gated to `fairplayd.N41` instead of `fairplayd.P102`). Next step: tethered reboot into the repacked `boot/j86/kernel.stage3.img4` (activates `fairplayd.P102` `aes_bb8` + on-disk Veteris DSC patch) and re-check `absinthed` / `X-Mme-Nas-Qualify` and `Settings -> iTunes & App Stores`.
  - Note: `/private/var/tmp/skeuse_tweaks_loading.Preferences` triggers safe mode if `Preferences` is `kill -9`'d twice within 20 s of launch; clear `skeuse_tweaks_{loading,fail}.Preferences` when deploying live.

## 2027-01-02 — Cold-Boot Panic Fix, `fairplayd.P102` `stage3`, and Working App Store 2FA Sign-In

- **Cold-boot `launchd` `SIGBUS` (`namespace 2 subcode 0xa`) panic — FIXED:**
  - Symptom: after the previous live DSC replacement, cold-booting `iPad4,5` panicked at `pid 1: launchd` (`45 pages, 1 thread`, `Initproc exited -- exit reason namespace 2 subcode 0xa`).
  - Root cause: `dyld` slides `dyld_shared_cache_armv7s` `map[1]` (`0x9552000..0xb000000`, `__DATA`) by `+0x0011e000` in the live page cache; running `cp -p` / `mv -f` on the booted iPad wrote those slid `__DATA` pages to disk.
  - Fix: disabled `/private/etc/launchd.conf` (`-> launchd.conf.disabled`), removed `VetArchTest.{dylib,plist}`, and restored unslid `map[1]` from `work/rootfs/stage_j86/` (exact SHA-256 `045d71b785453bcb3cbcb23580dcc9e0a044515dd0fa3adf0965cda8e66ec61c` with `_NXGetLocalArchInfo` `47f6b820c0f2ba1078447047`).
  - **Rule going forward:** never copy, rewrite, or replace `dyld_shared_cache_armv7s` while booted into iOS 6 — always patch it from the SSH ramdisk or during `build-rootfs.sh`.
- **Fresh cold boot on `boot/j86/kernel.stage3.img4` (`fairplayd.P102` `aes_bb8`):**
  - Verified `com.sundance.{adid10,akd10,gsad}`, `com.apple.fairplayd.P102`, and `com.apple.absinthed` all started cleanly on cold boot.
  - Tightened [device/ipad/appleid/SundanceAppleID.plist](device/ipad/appleid/SundanceAppleID.plist) to `Executables`-only (`Preferences`, `Setup`, `AppStore`, `MobileStore`, `itunesstored`, `imagent`) and deployed live: `skeuse_tweaks.c` matches `Bundles` against loaded `/<name>.framework/` paths, so `Mode=Any` + `com.apple.Preferences` had been loading `SundanceAppleID.dylib` into unrelated apps (`Pou`, `TalkingBenIpad`, `YouTube`, `gta3sa`).
  - Fixed `/var/mobile/Library/Caches/sundance_gsad` directory permissions from `0600` to `0700` (silences `Cache.db Error=14`).
- **App Store / iTunes & App Stores 2FA Apple ID sign-in — WORKING LIVE on `iPad4,5`:**
  1. `itunesstored.log` showed `-[SignInResponse accountName]: unrecognized selector` — iOS 6.1.3 `SignInResponse` exposes `userName` / `password`, not `accountName`. Fixed in [device/ipad/appleid/sundance_appleid.c](device/ipad/appleid/sundance_appleid.c) with `respondsToSelector:` guards and swapping/restoring both `SignInResponse.password` and `_authenticationContext.initialPassword` during PET retry.
  2. Temporary HTTP status logging caught `auth.itunes.apple.com/auth/v1/native/fast` returning `301`/`302` (`SSErrorDomain code=2: Cannot connect to iTunes Store`) because `skeuse_appstore.c` appends a trailing `/` to `authenticateAccount` (only valid for legacy `MZFinance.woa/wa/authenticate`). Verified from host: `POST /auth/v1/native/fast` returns `200` plist, while `/auth/v1/native/fast/` returns `301`/`302`/`403`/`404`/`204`/`503`. Added `strip_fast_slash()` in `sundance_appleid.c` (`ISURLOperation newRequestWithURL:` + `ISURLBag valueForKey:/urlForKey:`).
  3. Live verification on `iPad4,5` with user's 2FA Apple ID: `http auth.itunes.apple.com/auth/v1/native/fast status=200` -> `handle is_retry=0 rtype=2` -> `handle is_retry=1 ok=1 rtype=0 ftype=0` (`pet_len=503`, `swapped_sir=1`, `sendAuth ok=1`), followed by `200` responses from `p23-buy.itunes.apple.com` (`checkEBookDownloadQueue`, `checkAppDownloadQueue`, `checkDownloadQueue`, `enabledMediaTypes`).
  4. Removed temporary `itunes_log` instrumentation from `sundance_appleid.c` before committing.
- **`Settings -> iCloud` status (left as documented limitation):**
  - `GET https://setup.icloud.com/setup/qualify/cert?ver=P3.13.0` returns `200` (`2385` B; embedded Apple certificates expired 2014-03-24 / 2019-01-26).
  - With an entitled `AASigningSession` probe on `iPad4,5`, `com.apple.absinthed` called `IORegistryEntryFromPath("IODeviceTree:/product")` -> `IORegistryEntryCreateCFProperty("product-id")` (receiving `iPad4,5`'s `product-id`) and returned `-42052` before opening `IOAESAccelerator` or calling `MGCopyAnswer`.
  - Without a valid `X-Mme-Nas-Qualify` header, `POST https://setup.icloud.com/setup/login_or_create_account` returns `HTTP 400` (`Missing absinthe header or nas qualify header`). Left untouched (no attestation bypass attempted).
  - Note: Apple's `configurations/init?context=settings` bag also exposes `loginDelegates` (`https://setup.icloud.com/setup/iosbuddy/loginDelegates`), which is a separate endpoint with a different response class.
- **Open items for next session:**
  - Free app download / `Purchased` test in App Store (validates `fairplayd.P102` download/DRM path).
  - `iMessage` / `FaceTime` (`IMDAppleIDRegistrationCenter` `msg userInfo` selector check).
  - Full `DEVICE=iPad4,x ./build-rootfs.sh` rebuild before any future reflash (existing `work/rootfs/image_*` predate the Veteris DSC fix and Apple ID stack).
  - Secondary items: `iCloud Drive`/`ubd`, `mediaserverd` crash, `ReportCrash` crash, `skeuse_tlsd`/`skeuse_webd2` DSC64 warnings, Safari `.mobileconfig` handoff, full audio/BT/sleep-wake checks, and optional cellular support.
