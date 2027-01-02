#!/usr/bin/env python3
# Sundance-XL — iOS 6.1.3 (10B329) dyld_shared_cache_armv7s patcher for A7 iPads.
# Copyright (C) 2026  KiwiOnGit, RosemaryDude, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Apply the verified non-16K Skeuse + A7 compatibility patches to an iPad 6.1.3
(10B329) dyld_shared_cache_armv7s.

4K userland pages are preserved natively via kernel boot-args
(`radar_20804515=0 -use_hwpagesize`), so NONE of Skeuse's 16K workarounds
(16K header alignment, CoreData trampolines, QuartzCore shmem mask, JSC getpagesize,
libobjc 16K trampolines) are applied.

Every single byte offset and code cave below was verified by disassembly against
iPad3,5_6.1.3_10B329_Restore.ipsw (dyld_shared_cache_armv7s, 573 images).
Idempotent: re-running reports already-applied sites cleanly and aborts on any
unexpected bytes.

usage: patch_dsc_613.py <dyld_shared_cache_armv7s> --model <iPad4,1..iPad4,9> [--check]
"""
from __future__ import annotations

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import profiles  # noqa: E402

# (file_offset, original_hex, patched_hex, description)
SITES = [
    # ---- libsystem_c / libdispatch: iOS 10 QoS <-> iOS 6 priority index ----
    (0x944d6a0, "1ffa80fb", "f9f7bebf", "_pthread_wqthread QoS->priority hook -> 0x39447620"),
    (0x944d3b2, "80b211f0010f", "faf775b900bf", "_pthread_workqueue_addthreads_np QoS/overcommit -> 0x394476a0"),
    (0x94297c0, "55e8000f", "1df04ebf", "_dispatch_worker_thread2 requested-root-only drain -> 0x39447660"),

    # ---- IOKit: force OOL MIG variants (inline <512B stubbed in XNU 16) ----
    (0x1d58ff2, "05d2", "05e0", "IOServiceGetMatchingService -> MIG 2874 OOL"),
    (0x1d590a6, "05d2", "05e0", "IOServiceGetMatchingServices -> MIG 2857 OOL"),
    (0x1d59138, "05d2", "05e0", "IOServiceMatchPropertyTable -> OOL"),
    (0x1d591cc, "0cd2", "0ce0", "IOServiceAddNotification -> MIG 2859 OOL"),
    (0x1d592ac, "0bd2", "0be0", "IOServiceAddMatchingNotification -> MIG 2859 OOL"),

    # ---- Security: SecTaskLoadEntitlements -> SYS_csops_audittoken (6 KiB buffer) ----
    (0x2e8f990, "adf5815d", "adf5c15d", "SecTaskLoadEntitlements sub.w sp, #0x1820"),
    (0x2e8fa10, "4ff48050", "4ff4c050", "SecTaskLoadEntitlements mov.w r0, #0x1800"),
    (0x2e8fa06, "28f010eb", "002000bf", "SecTaskLoadEntitlements skip IOServiceOpen(AMFI)"),
    (0x2e8fa6c, "28f0bcea", "2ef010fb", "SecTaskLoadEntitlements -> csops_audittoken cave"),

    # ---- libsystem_sandbox: bypass incompatible iOS 6 profile blobs ----
    (0x953a1dc, "80b56f46", "00207047", "sandbox_init -> 0"),
    (0x9539f04, "f0b503af", "00207047", "sandbox_init_with_parameters -> 0"),
    (0x953a8c8, "f0b503af", "00207047", "sandbox_init_with_extensions -> 0"),
    (0x953a1f0, "81b090b5", "00207047", "_sandbox_check -> 0"),

    # ---- libsystem_kernel / libmacho / libxpc ABI bridges ----
    (0x94fe6f8, "030083e8", "0000a0e1", "___gettimeofday nop legacy stm r3,{r0,r1}"),
    (0x94408b8, "b0b502af8db00c20009003f0", "47f6b820c0f2ba1078447047", "libmacho _NXGetLocalArchInfo -> armv7s (0x3afe837c)"),
    (0x953f230, "032b", "9b42", "libxpc unpack accept iOS 10 wire version 5"),
    (0x954abea, "08bf", "00bf", "libxpc suppress proc_importance EOVERFLOW log spam"),

    # ---- IOSurface shifted selectors (iOS 6 -> iOS 10.2.1) + seed offset +4 ----
    (0x4fc0e44, "0621", "0421", "IOSurfaceClientLookup sel 6->4"),
    (0x4fc1522, "0b21", "0921", "IOSurfaceClientSetValue sel 11->9"),
    (0x4fc17fa, "0c21", "0a21", "IOSurfaceClientCopyValue#1 sel 12->10"),
    (0x4fc1930, "0c21", "0a21", "IOSurfaceClientCopyValue#2 sel 12->10"),
    (0x4fc1aea, "0c21", "0a21", "IOSurfaceClientCopyAllValues sel 12->10"),
    (0x4fc1c70, "0d21", "0b21", "IOSurfaceClientRemoveValue sel 13->11"),
    (0x4fc1ef8, "1721", "1421", "IOSurfaceClientSetPurgeable sel 23->20"),
    (0x4fc2682, "1121", "0e21", "IOSurfaceClientIncrementUseCount sel 17->14"),
    (0x4fc270e, "1221", "0f21", "IOSurfaceClientDecrementUseCount sel 18->15"),
    (0x4fc28b8, "1021", "0d21", "IOSurfaceClientGetLimits sel 16->13"),
    (0x4fc12d8, "0e21", "0c21", "IOSurfaceClientBindAccel sel 14->12"),
    (0x4fc210e, "1921", "1621", "IOSurfaceClientIsTiled sel 25->22"),
    (0x4fc2084, "1821", "1521", "IOSurfaceClientSetTiled sel 24->21"),
    (0x4fc1f78, "0721", "0521", "IOSurfaceClientSetYCbCrMatrix sel 7->5"),
    (0x4fc2008, "0a21", "0821", "IOSurfaceClientGetYCbCrMatrix sel 10->8"),
    (0x4fc0fec, "0421", "0221", "IOSurfaceClientLockPlane sel 4->2"),
    (0x4fc108c, "0521", "0321", "IOSurfaceClientUnlockPlane sel 5->3"),
    (0x4fc1112, "8068", "4068", "IOSurfaceClientGetSeed [shared_ro,#8]->#4"),
    (0x4fc122c, "8268", "4268", "IOSurfaceClientGetSeedOfPlane [shared_ro,#8]->#4"),

    # ---- IOMobileFramebuffer VSync notification type 0 -> 5 ----
    (0x4fbc452, "0021", "0521", "IOMobileFramebufferGetVSyncRunLoopSource type 0->5"),

    # ---- IOHIDLib unlock _queueLock on IOConnectMapMemory failure ----
    (0x0284850, "1dd1", "0ad1", "IOHIDLib start unlock _queueLock on map failure"),

    # ---- AudioToolbox: no self-kill on mediaserverd RPC timeout (blx _FigRPCTimeout_KillAndForceCrashReport) ----
    (0x0c64a64, "19f188eb", "00bf00bf", "AudioToolbox no self-kill on mediaserverd timeout"),

    # ---- SystemConfiguration / QuartzCore / CFNetwork / MobileCoreServices ----
    (0x2f531fa, "98bb", "33e0", "SystemConfiguration skip 2s cellular_fallback_update_flags wait"),
    (0x2df87d6, "33d1", "33e0", "QuartzCore IOMFBDisplay no front-buffer reuse"),
    (0x2df8852, "0529", "0121", "QuartzCore IOMFBDisplay always union damage"),
    (0x0e19616, "9df86c00", "adf713b9", "CFNetwork sync-request wait loop -> timeout cave"),
    (0x0de4eae, "0421", "0821", "CFNetwork legacy SSL level max TLS 1.0 -> 1.2"),
    (0x0de4c8e, "e8b1", "00bf", "CFNetwork legacy TLSv1 level max TLS 1.0 -> 1.2"),
    (0x24d5954, "3023089100218de8030003a802910321", "0023089140f213118de80b0003a83023",
     "MobileCoreServices f2d_register_rpc timeout"),
    (0x24d5bec, "3423089100218de8030003a802910321", "0023089140f213118de80b0003a83423",
     "MobileCoreServices current event ID timeout"),

    # ---- TLS & parser security backports (same as Skeuse) ----
    (0x2e97a6e, "a0470646", "26f057bb", "Security CVE-2014-1266 goto fail -> 0x32ebe120"),
    (0x2e976d4, "11001100", "f001f001", "Security CVE-2015-1067 FREAK reject RSA SKE"),
    (0x2e93efc, "4ff44071", "40f20131", "Security CVE-2014-3566 POODLE default min TLS 1.0"),
    (0x1518edc, "f0b5", "7047", "libJBIG2 CVE-2021-30860 FORCEDENTRY disable"),
    (0x2e97f24, "ab4234d8", "26f01cb9", "Security CVE-2015-4000 Logjam DHE >= 1024b -> 0x32ebe160"),
    (0x2e9547a, "0b", "d2", "Security CVE-2014-1295 triple handshake reject HelloRequest"),
    (0x2e98f3c, "029911f0ff0f01d00228ddd0", "0528e1d300bf00bf00bf00bf",
     "Security CVE-2015-2808/CVE-2016-2183 reject NULL/RC2/RC4/DES/3DES"),
    (0x937a55e, "04eb0a0b", "82f7ffbf", "libxml2 CVE-2016-1834 _xmlStrncat overflow check"),
    (0x937a618, "04eb060b", "82f7aebf", "libxml2 CVE-2016-1834 _xmlStrncatNew overflow check"),

    # ---- Camera (H4 -> H6 ISP) & SW JPEG fallback ----
    (0x3e76a40, "34", "36", "Celestial AppleH4CamIn -> AppleH6CamIn"),
    (0x3e76aad, "34", "36", "Celestial H4ISP.mediacapture -> H6ISP.mediacapture"),
    (0x3e76ac0, "34", "36", "Celestial H4ISPCaptureDeviceCreate -> H6ISPCaptureDeviceCreate"),
    (0x3ddc92e, "59d0", "52d0", "Celestial FigAspenCreateJPEGFromCVPixelBuffer SW JPEG fallback"),

    # ---- Un-shadow OpenGLES -> OpenGL6S so disk iOS 10 OpenGLES/GLEngin1 + A7 AGXGLDriver load ----
    (0x25d8719, "45", "36", "DSC un-shadow OpenGLES.framework -> OpenGL6S.framework"),
    (0x25d872c, "45", "36", "DSC un-shadow OpenGLES -> OpenGL6S"),

    # ---- Un-shadow cached H264H4.videoencoder so A7 VXE380 encoder loads from disk ----
    (0x82fb450 + 35, "34", "78", "DSC un-shadow H264H4.videoencoder -> H264Hx.videoencoder"),
]

# (cave_offset, cave_hex, description) — every branch target verified on iPad3,5 6.1.3!
CAVES = [
    (0x9447620,
     "1ffa80fbbbf1040f13d3bbf1190f08d2bbf1150f08d0bbf1110f08d0"
     "4ff0030b07e04ff0000b04e04ff0010b01e04ff0020b06f027b8",
     "libsystem_c _pthread_wqthread QoS->priority cave"),
    (0x94476a0,
     "80b2032802d81023c34002e080280bd104231b0243f0ff03"
     "11f0010f18bf43f00043002105f07ebe162405f085be",
     "libsystem_c _pthread_workqueue_addthreads_np cave"),
    (0x9447660, "00202860e2f7b3b8", "libdispatch _dispatch_worker_thread2 drain cave"),
    (0x2ebe090,
     "70b5e66814f108024ff4c0530721a868b0f1ff3f05d1286a15f10c045ff0aa0c"
     "01e05ff0a90c80df009c2ad2e16809bab1f5c05f01d341f2fc7114f108030022"
     "5a5414f1100001460a78bab13c2a02d14b78642b01d00131f6e711f8012b3c2a"
     "05d10b782f2b02d14b78702b04d000f8012b002af1d101e000220270e6600020"
     "70bd0020a060e66070bd",
     "Security SecTaskLoadEntitlements csops_audittoken cave"),
    (0x2ebe120,
     "a0470646a6b926a828a9d1f7bbfd064676b903988de801080a9839aa242308b9"
     "103214235046daf84810d3f7f3ff0646d9f78fbc",
     "Security CVE-2014-1266 goto fail cave"),
    (0x2ebe160, "8028d9f416afab4219f613afd9f7dcbe", "Security CVE-2015-4000 Logjam cave"),
    (0x92fd560, "14eb0a0b3df108a01bf101013df104a07cf0f7bf", "libxml2 _xmlStrncat cave"),
    (0x92fd578, "14eb060b3df158a01bf101013df154a07df048b8", "libxml2 _xmlStrncatNew cave"),
    (0x0dc6840,
     "042807d19df86c0010f0010f12f0d7a652f0e6be9df86c0010f0010f52f0e0a6199818b1b1f0e0e80020199052f0d8be",
     "CFNetwork sync-request timeout cave"),
]

# CoreLocation / CoreMotion board-ID mapping:
# Repurpose the P103 (0x1c, iPad 4 Global) slot with the exact 4-char hardware prefix
# (e.g. "J71A", "J85A", "J85m") and return kHardwareP101 (0x1a, iPad 4 Wi-Fi) for Wi-Fi
# iPads or kHardwareP102 (0x1b, iPad 4 Cellular) for Cellular iPads.
BOARD_SLOT_ORIG = b"P103\0"
BOARD_STR_SITES = [
    (0x165cc4b, "CoreLocation CLPlatformInfo P103"),
    (0x17770ce, "CoreMotion CLPlatformInfo P103"),
]
BOARD_RET_SITES = [
    (0x162c1b8, "CoreLocation getSystemHardware() P103 return"),
    (0x17157f0, "CoreMotion getSystemHardware() P103 return"),
]


def board_prefix4(prof: profiles.DeviceProfile) -> bytes:
    """Exact 4-character prefix of hw.model (e.g. J71AP -> J71A, J85mAP -> J85m)."""
    s = prof.board_cap[:4].encode("ascii")
    assert len(s) == 4, f"bad board prefix for {prof.model}: {prof.board_cap}"
    return s + b"\0"


def apply_cache(path: str, prof: profiles.DeviceProfile, check_only: bool = False) -> None:
    if prof.idiom != "pad":
        raise SystemExit(f"Refusing non-iPad model {prof.model} in patch_dsc_613.py")
    prefix = board_prefix4(prof)
    hw_enum = bytes([0x1b if prof.has_cellular else 0x1a, 0x20])  # movs r0, #0x1a (P101) / #0x1b (P102)

    with open(path, "rb" if check_only else "r+b") as f:
        magic = f.read(16)
        if not magic.startswith(b"dyld_v1  armv7s"):
            raise SystemExit(f"Unexpected dyld cache magic: {magic!r} (expected iOS 6.1.3 armv7s)")

        applied = already = 0
        pending = []

        # 1. Check/stage caves first
        for off, hx, desc in CAVES:
            code = bytes.fromhex(hx)
            f.seek(off)
            cur = f.read(len(code))
            if cur == code:
                already += 1
            elif not any(cur):
                pending.append((off, code, desc))
            else:
                raise SystemExit(f"Cave {desc} @ {off:#x} is neither empty nor patched: {cur[:16].hex()}")

        # 2. Check/stage fixed sites
        for off, old_h, new_h, desc in SITES:
            old, new = bytes.fromhex(old_h), bytes.fromhex(new_h)
            f.seek(off)
            cur = f.read(len(old))
            if cur == new:
                already += 1
            elif cur == old:
                pending.append((off, new, desc))
            else:
                raise SystemExit(f"Site {desc} @ {off:#x}: got {cur.hex()}, expected {old_h}")

        # 3. Check/stage CoreLocation & CoreMotion board-ID sites
        for off, desc in BOARD_STR_SITES:
            f.seek(off)
            cur = f.read(5)
            if cur == prefix:
                already += 1
            elif cur == BOARD_SLOT_ORIG:
                pending.append((off, prefix, f"{desc} -> {prefix[:4].decode()}"))
            else:
                raise SystemExit(f"Board site {desc} @ {off:#x}: got {cur!r}, expected {BOARD_SLOT_ORIG!r}")
        for off, desc in BOARD_RET_SITES:
            f.seek(off)
            cur = f.read(2)
            if cur == hw_enum:
                already += 1
            elif cur == b"\x1c\x20":
                pending.append((off, hw_enum, f"{desc} 0x1c -> {hw_enum[0]:#x}"))
            else:
                raise SystemExit(f"Board ret site {desc} @ {off:#x}: got {cur.hex()}, expected 1c20")

        # 4. Write if not check_only
        if not check_only:
            for off, data, desc in pending:
                f.seek(off)
                f.write(data)
            applied = len(pending)
            print(f"patch_dsc_613 ({prof.model}/{prof.board_ap}): applied {applied}, already {already}")
        else:
            print(f"patch_dsc_613 --check ({prof.model}/{prof.board_ap}): would apply {len(pending)}, already {already}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cache")
    ap.add_argument("--model", required=True)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    apply_cache(a.cache, profiles.resolve(a.model), check_only=a.check)


if __name__ == "__main__":
    main()
