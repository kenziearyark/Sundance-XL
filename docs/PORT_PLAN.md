# Sundance-XL Porting Plan (A7 iPads)

Technical analysis and phased implementation plan for porting [Skeuse](https://github.com/KiwiOnGit/Skeuse) and [Sundance](https://github.com/RosemGuy/Sundance) (iPhone 5s / `n51ap`) to all nine Apple A7 (`S5L8960X`, `CPID: 0x8960`) iPads.

## 1. Authoritative Target Matrix

Every identifier below was verified against both `api.ipsw.me/v4/device/<id>` and Apple's `BuildManifest.plist` / decrypted DeviceTrees (`14D27` iOS 10.2.1):

| Model | Name | Board | CPID | BDID | 10.2.1 IPSW | Kernelcache | `isp.sensor-type` | Multitouch | WLAN bus / `module-instance` | BT `product-id` (DT) |
|---|---|---|---|---|---|---|---|---|---|---|
| `iPad4,1` | iPad Air (Wi-Fi) | `J71AP` | `0x8960` | `0x10` | `iPad_64bit_10.2.1_14D27` | `j71` | `0x20` | `spi2` / `j72` | `ehci0` / `syrah` | `ce08cc8e83885a02c3650de2a7796daeb1cb7c5f` |
| `iPad4,2` | iPad Air (Cellular) | `J72AP` | `0x8960` | `0x12` | `iPad_64bit_10.2.1_14D27` | `j72` (= `j71`) | `0x21` | `spi2` / `j72` | `ehci0` / `dureza` | `c2558dbe6773c46dc78f8f7e424baf1a6699b6cf` |
| `iPad4,3` | iPad Air (China Cell.) | `J73AP` | `0x8960` | `0x14` | `iPad_64bit_10.2.1_14D27` | `j73` (= `j71`) | `0x22` | `spi2` / `j72` | `ehci0` / `syrahc` | `018310bb0c8f12a8abc34d877f67df382961c0b8` |
| `iPad4,4` | iPad mini 2 (Wi-Fi) | `J85AP` | `0x8960` | `0x0a` | `iPad_64bit_10.2.1_14D27` | `j85` | `0x30` | `spi1` / `j85` | `ehci1` / `vidal` | `62a30f71d86d4474e411e47a955c17527cc1ae6a` |
| `iPad4,5` | iPad mini 2 (Cellular) | `J86AP` | `0x8960` | `0x0c` | `iPad_64bit_10.2.1_14D27` | `j86` (= `j85`) | `0x31` | `spi1` / `j85` | `ehci1` / `seyval` | `30717ddfd76a17fee4e40221052cda86425f1cb6` |
| `iPad4,6` | iPad mini 2 (China Cell.) | `J87AP` | `0x8960` | `0x0e` | `iPad_64bit_10.2.1_14D27` | `j87` (= `j85`) | `0x32` | `spi1` / `j85` | `ehci1` / `vidalc` | `acc4b913d6abd8e46ccf289b47585db3eaf4e0a1` |
| `iPad4,7` | iPad mini 3 (Wi-Fi) | `J85mAP` | `0x8960` | `0x32` | `iPad_64bit_TouchID_10.2.1_14D27` | `j85m` | `0x30` | `spi1` / `j85` | `ehci1` / `villarda` | `176f358e12d4b68b22b4a5bb880eadc710d9e102` |
| `iPad4,8` | iPad mini 3 (Cellular) | `J86mAP` | `0x8960` | `0x34` | `iPad_64bit_TouchID_10.2.1_14D27` | `j86m` (= `j85m`) | `0x31` | `spi1` / `j85` | `ehci1` / `villardb` | `001c57b5e342d8e9ec9bc0a7e341598bbfbc7cd7` |
| `iPad4,9` | iPad mini 3 (China Cell.) | `J87mAP` | `0x8960` | `0x36` | `iPad_64bit_TouchID_10.2.1_14D27` | `j87m` (= `j85m`) | `0x32` | `spi1` / `j85` | `ehci1` / `villardc` | `5f57c866f1f2152db08efa92e7518c0a6cdd4155` |

### Unique 10.2.1 Kernel Groups (3 total for all 9 iPads)

| Group | Boards | Compressed SHA-256 | Decompressed size | KPP |
|---|---|---|---|---|
| `j71` | `j71`, `j72`, `j73` (iPad Air) | `306051535b0f0b5edf2fc88aa802a88e10528d8d3b1bef77ba70e2db6935aa1c` | `23,642,112` B | `28,672` B |
| `j85` | `j85`, `j86`, `j87` (iPad mini 2) | `5841e486c1c5b206b2559ce90b462400d0771a2e8b89e3c251f100ae00e7acc5` | `23,642,112` B | `28,672` B |
| `j85m` | `j85m`, `j86m`, `j87m` (iPad mini 3) | `b7705c8335ae843bf165e52c97ebf91f397ecb739c1dc1525247dc5a088d749a` | `23,986,176` B | `28,672` B |

Priority order: **Wi-Fi models first** (`iPad4,1` / `J71AP`, `iPad4,4` / `J85AP`, `iPad4,7` / `J85mAP`), then cellular variants (`J72AP`/`J73AP`, `J86AP`/`J87AP`, `J86mAP`/`J87mAP`).

### Legacy 32-bit Userland Base

Apple never released iOS 6.1.4 for iPads (`10B350` is iPhone 5 only). The authoritative final iOS 6 release for Retina A6X iPads (2048x1536, `armv7s`, `idiom=pad`) is **iOS 6.1.3 (`10B329`)**:
- `iPad3,4` (`P101AP`, iPad 4 Wi-Fi, `048-2457-005.dmg`) — ideal base for Wi-Fi A7 iPads.
- `iPad3,5` (`P102AP`, iPad 4 GSM, `048-2597-005.dmg`) — already staged in `ipsw/`, SHA-1 verified `e2765c0d546a0edb21241aeb56c53dbfe6c1f684`.

We do **NOT** use `iPhone5,1` iOS 6.1.4 as the iPad userland. We port the Skeuse iOS 6-on-10.2.1 patches directly onto real iPad iOS 6.1.3 (`10B329`), preserving native iPad UI (`~ipad` apps, 2048x1536 Retina assets, multitasking gestures, Smart Cover Hall-effect support, DisplayPort/eDP capability flags).

## 2. Key Differences: iPhone 5s (`n51ap`) vs A7 iPads

1. **Display & Backlight**
   - `n51`: MIPI-DSIM `lcd,pinot` + `display-pmu,chestnut` (`640x1136`).
   - All A7 iPads: **eDP / DisplayPort** (`displayport,s5l8960x`, `lcd,edp`, `2048x1536` physical, `1024x768` pt `@2x`, `artwork-device-idiom = pad`, `artwork-device-subtype = 0`).
   - Kexts added on iPad: `AppleDPDisplay`, `AppleDPRepeater`, `AppleSamsungDPTX`, `IODisplayPortFamily`.
   - `AppleH6ADBE0` and `IOMobileGraphicsFamily` `__TEXT_EXEC` are 99.93%–100% identical to `n51`.
   - Backlight node includes `mA2Nits0thOrderCoef` / `nits2mAmps0thOrderCoef`.
   - Color calibration/gamma, physical panel scaling, rotation/orientation, and `libSkeuSESafari.c` fallback dimensions (`320x460` / `640x920` -> `768x1004` / `1536x2008` when `bounds` unavailable) must be respected.

2. **Kernel**
   - Core kernel (`__TEXT`, `__DATA_CONST`, `__TEXT_EXEC`, `__KLD`, `__LAST`, `__DATA`, offsets `0x0..0x538000`) is **byte-for-byte identical** across `n51`, `j71`, `j85`, and `j85m` (only the 28 Mach-O header words for `__PRELINK_*` segment addresses/sizes differ).
   - `AppleMobileFileIntegrity`, `sandbox`, `IOSurface`, `AppleM2ScalerCSCDriver`, `IOMobileGraphicsFamily`, `AppleH6ADBE0`, `AppleOscar`, `AppleSEPKeyStore`, `AppleS5L8960XDART` are 99.89%–100.00% identical (modulo relocations) across `n51`, `j71`, `j85`, `j85m`.
   - Therefore, ALL core kernel fixes (`4K` pages via `radar_20804515=0 -use_hwpagesize`, commpage `0xffff1000`, `__common` shift fix, disabling SE-only arm64 commpage mirror, `executable_path=` NUL, `sysent[366]`) carry over directly, **validated dynamically on each target raw binary**.
   - **Bug found in `tools/port_fine.py`:** On `j85`, cave `0x136e8c0` (5524 B) is split into 2 pieces (`109 -> 110` runs), causing `zip(fine, res)` to misalign the JSON report for all 14 subsequent runs (`IOSurface`, `AppleM2ScalerCSCDriver`, `IOMobileGraphicsFamily`). Fix: track run length mapping cleanly during `port_fine` and locate `IOMFB sMethods[8]` / `vsync cave` / `AppleSEPKeyStore` dynamically rather than hardcoding `n51` addresses.
   - `AppleSEPKeyStore` (`make_nosep.py`): `j71`/`j85`/`j85m` have 100.00% identical `AppleSEPKeyStore` code. Required for all tethered boots without live SEP (`j71`/`j85` have no Touch ID at all; `j85m` has Mesa/Touch ID on `spi3` and may optionally load signed SEP later).
   - `n69`-only `AppleH8ADBE0` (`0x654711c`) and `AppleSPU` (`0x6a9bd9c`) and ARMv8.1 `ldaddlh` (`0x704a4d4`) do not exist in A7 kernels and are skipped just as on `n51`.
   - `__PRELINK_INFO` 1-byte APFS GUID patch (`7C3457EF -> 7C3457EE`): skipped on `n51`, not required for clean HFS+.

3. **Touchscreen**
   - `n51`: `/arm-io/spi1/multi-touch [multi-touch,n51]`.
   - `j71`/`j72`/`j73`: `/arm-io/spi2/multi-touch [multi-touch,j72]` (uses `J71.mtprops`/`J72.mtprops`/`J73.mtprops` from iOS 10.2.1; DT matches `j72`).
   - `j85`/`j86`/`j87`: `/arm-io/spi1/multi-touch [multi-touch,j85]` (uses `J85.mtprops`/`J86.mtprops`/`J87.mtprops`); `j85m`/`j86m`/`j87m` use `J85m.mtprops`/`J86m.mtprops`/`J87m.mtprops`.
   - `DisablePowerForUILock = True` must be applied to the board's `.mtprops` AND `libA5sTouch.dylib` must be injected into `com.apple.backboardd.plist`.

4. **Wi-Fi & Bluetooth**
   - `n51`: BCM43342 (`43342`, `chardonnay`).
   - **All 9 A7 iPads**: **BCM4324B5** (`wifi-chipset = '4324'`, 2x2 MIMO!).
   - Board-specific Wi-Fi firmware lives in `usr/share/firmware/wifi/4324b5/` (`syrah`, `dureza`, `syrahC`, `vidal`, `seyval`, `vidalC` for Air/mini 2; `villard*` from TouchID IPSW for mini 3).
   - `wifiFirmwareLoaderLegacy` in `ios10_ipad` has the identical `sandbox_init` BL sites `[0x5858, 0x58b8]` as `n51`.
   - Bluetooth firmware in `BlueTool` uses `BCM4324B5_14.2.756.*_{Syrah,Dureza,Vidal,Seyval}_OS_{MUR,USI}_20160926.hcd` (`j71`=`Syrah`, `j72`/`j73`=`Dureza`, `j85`/`j85m`=`Vidal`, `j86`/`j87`/`j86m`/`j87m`=`Seyval`; TouchID has shifted file offsets resolved dynamically via `extract_bluetool_hcd.py`). Each board gets its exact `/product/product-id` SHA-1 `.boot.script`, `.init.script`, `.deepsleep.script`.

5. **Audio**
   - `n51`: `cs42l67` codec + `cs35l19` amp, 3 mics.
   - `iPad Air` (`j71`/`j72`/`j73`): **`cs42l81`** codec on `spi3`, `AppleMAX98711Amp` (present on `j71` kernel), 2 mics.
   - `iPad mini 2/3` (`j85*`): **`cs42l81`** codec on `spi2`, **2x `cs35l19`** stereo speaker amps on `i2c2`/`mca1`, 2 mics.
   - `Library/Audio/Tunings/{J71,J72,J73,J85,J86,J87}` exist natively in `ios10_ipad`.
   - `VirtualAudio` (6.1.3) contains `P101`/`P102`/`P103` entries at `0x20d3fa..0x20d404` (same offset layout as `n51`).

6. **Camera / ISP**
   - `n51`: `isp.sensor-type = 0x11`, 8MP rear + 1.2MP front, torch enabled.
   - A7 iPads: **NO torch/flash** (`function-torch_enable` absent), 5MP rear + 1.2MP front, board-specific `sensor-type` (`0x20`/`0x21`/`0x22` Air, `0x30`/`0x31`/`0x32` mini 2/3).
   - `ios10_ipad` ships `adc-athena.bin.gz` and `H6ISP.mediacapture` containing `IMX190`, `IMX229`, `IMX237`, `IMX247`, `IMX248`, `IMX314`, `OV5690`, `OV9760`, `OV9762` setfiles. `device/build_camera.py` must be parameterized by device profile (never hardcoding `0x11` or `3264x2448`!).

7. **Sensors, Buttons, Power, Baseband, Touch ID**
   - **M7 Oscar**: `uart4` (vs `uart2` on `n51`), `CoreMotionOscarFirmware.image` (111,776 B) in `ios10_ipad`. `a5s_oscar` matches by class (`AppleOscarProcessor`/`AppleOscarFirmware`), so it works across all A7 iPads!
   - **ALS & Proximity**: `als,ct819` + `prox,ad7147a` (`AppleEmbeddedProx` kext; `j71`/`j72`/`j73` have dual `i2c0`/`i2c3`, `j85*` have `i2c3`).
   - **Buttons**: `hold`, `menu`, `ringerab`, `voldown`, `volup`, plus `halleffect` + `halleffect1` (Smart Cover).
   - **PMU / Charger**: `d2089` PMU + `charger,k48` (no vibrator).
   - **Baseband**: Absent on `j71`/`j85`/`j85m`; present on `j72`/`j73` (`ehci1`) and `j86`/`j87`/`j86m`/`j87m` (`ehci0`). Wi-Fi iPads must NOT load `CommCenter10` or `a5s_locguard` modem hacks (just disable cellular telephony capabilities).
   - **Touch ID (Mesa)**: Absent on Air and mini 2; present on mini 3 (`j85m`/`j86m`/`j87m`, `spi3`).
   - **RAM / Page size**: 1 GB LPDDR3 (`S5L8960X`); same `4K` userland fix (`radar_20804515=0 -use_hwpagesize`).

## 3. Repository Architecture

```text
device/
  profiles.py              # Single source of truth for ALL 10 A7 boards (n51 + iPad4,1..4,9)
  ipad/
    README.md              # iPad family notes (Air, mini 2, mini 3)
    patch_dsc_613.py       # Signature-based iOS 6.1.3 (10B329) armv7s dyld cache patcher
    port_rootfs_ipad.py    # Real iPad iOS 6.1.3 hardware port (per-board config)
  build.sh                 # Shared A7 daemons/dylibs (touch, wifi_link, oscar, locguard, install, lockbot, clock)
  build_gpu.py             # Shared A7 AGXGLDriver + a5s_glcd builder (takes IOS10_ROOT + OUT + optional COMPAT)
  build_video.py           # Shared A7 VXD393/VXE380 builder (supports H264H4/MP4VH4 + H264H2/MP4VH2 front doors)
  build_camera.py          # Parameterized by --profile (sensor-type, ISP fw, setfiles)
  ...                      # Existing n51 scripts preserved untouched
tools/
  port_kernel_a7.py        # Unified A7 kernel porter (fixes split-cave bug in port_fine.py)
  make_kernel_a7.py        # Parameterized stage1/stage2/stage3 builder (replaces hardcoded n51 offsets)
  audit_refs_a7.py         # Parameterized reference auditor (accepts target raw, delta.json, patched raw)
  fwkeys.py                # Parameterized by --device <iPad4,x|iPhone6,1> <build> <images...>
  sshrd.sh                 # Parameterized by --device (builds boot/ssh/<board>/ for 16A366)
  fetch.py                 # Parameterized by --device / local IPSW extraction
build-iboot.sh             # Accepts DEVICE=<iPad4,1|...|iPhone6,1> (default keeps iPhone6,1 compatibility)
build-kernel.sh            # Accepts DEVICE=<iPad4,1|...|iPhone6,1>
build-rootfs.sh            # Accepts DEVICE=<iPad4,1|...|iPhone6,1>
boot-ssh.sh                # Exact CPID + BDID + MODEL verification (refuses mismatch/unsupported)
boot-ios6.sh               # Exact CPID + BDID + MODEL verification (refuses mismatch/unsupported)
flash-ios6.sh              # Exact hw.machine verification + destructive ERASE confirmation
```

Backward compatibility: omitting `DEVICE` defaults to `iPhone6,1` (`n51ap`) or auto-detects from connected DFU device so upstream Sundance 5s workflows are **never broken**.

## 4. Phased Implementation Plan

1. **Phase 1 (Complete):** Clone & inspect Skeuse + Sundance, verify all 9 iPad IDs, extract & compare kernels (`j71`, `j85`, `j85m`, `n51`, `n69`) and all 10 DeviceTrees, verify firmware keys, extract `iPad3,5` 6.1.3 and `iPad_64bit` 10.2.1 root filesystems.
2. **Phase 2 (Device Layer & Kernel):** Create `device/profiles.py`, fix `port_fine` split-cave bug in `tools/port_kernel_a7.py`, implement `tools/make_kernel_a7.py` (with dynamic `IOMFB`, `sysent[366]`, and `AppleSEPKeyStore` discovery + Unicorn emulation test for stage3), and `tools/audit_refs_a7.py`. Build & verify stage1/stage2/stage3 `.raw` + `.im4p` + `.img4` kernels for `j71`, `j85`, `j85m` (and regression-check `n51`!).
3. **Phase 3 (iPad Boot Chain & Tooling):** Parameterize `tools/fwkeys.py`, `prepare.sh`, `build-iboot.sh`, `build-kernel.sh`, `boot-ssh.sh`, `boot-ios6.sh`, `flash-ios6.sh`, `disk-check.sh`, `tools/sshrd.sh`, `ios6`. Fetch `14D27` public iBSS/iBEC keys, decrypt & patch iBSS/iBEC (`radar_20804515=0 -use_hwpagesize`), build signed `boot/<board>/` artifacts for Wi-Fi targets (`j71ap`, `j85ap`, `j85map`).
4. **Phase 4 (iPad 6.1.3 Cache & RootFS Port):** Implement `device/ipad/patch_dsc_613.py` (signature-verified non-16K Skeuse patches on `iPad3,5` 6.1.3 `dyld_shared_cache_armv7s`), `device/ipad/port_rootfs_ipad.py` (native iPad capabilities, board IDs, Wi-Fi BCM4324B5 + `wifiFirmwareLoaderLegacy`, BlueTool `.hcd` extraction, multitouch `.mtprops` + `DisablePowerForUILock`, M7 Oscar fw, audio tunings, `CompassPlugIn` removal, OTA block, `backboardd` GPU + touch fix, `ColorSync`, `installd`/`lockbot`, Wi-Fi-only telephony stripping). Build A7 shared binaries (`build.sh`), GPU (`build_gpu.py`), video (`build_video.py`), and inspect iPad `H6ISP.mediacapture` setfile tables for `build_camera.py`.
5. **Phase 5 (Safety, Validation & Tests):** Add unit/verification tests (`tools/test_a7_port.py`): verify profile table integrity, verify every kernel stage3 AKS door via Unicorn, verify every `audit_refs_a7.py` target, verify `patch_dsc_613.py` idempotency and exact bytes, verify installer refuses unsupported devices and requires confirmation, verify iPhone 5s path still validates cleanly.
6. **Phase 6 (Hardware Bring-up — requires physical iPad):** Boot `j71ap` / `j85ap` / `j85map` tethered, capture verbose boot logs, verify display/touch/GPU/Wi-Fi/BT/audio/camera/sensors/sleep-wake/battery on real silicon, and update `docs/COMPATIBILITY.md`.
