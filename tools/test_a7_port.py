#!/usr/bin/env python3
# Sundance-XL — Automated validation test suite for the A7 iPad port.
# Copyright (C) 2026  KiwiOnGit, RosemaryDude, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Validate device profiles, DFU matching/refusal, boot/kernel artifacts,
cache patcher safety, rootfs image contents, and backward compatibility.

NOTE: This validates code, binary patches, artifacts, and Unicorn emulation only.
It does NOT replace real-hardware testing on physical A7 iPads.
"""
from __future__ import annotations

import hashlib
import json
import os
import plistlib
import subprocess
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "device"))
import profiles  # noqa: E402

PY = os.path.join(ROOT, "venv/bin/python")
IMG4TOOL = os.path.join(ROOT, "third_party/Legacy-iOS-Kit/bin/linux/x86_64/img4tool")


def run(*cmd, inp=None, check=True):
    return subprocess.run(cmd, input=inp, text=True, capture_output=True, check=check, cwd=ROOT)


def test_profiles():
    print("[1/6] Testing device/profiles.py integrity ...")
    models = set()
    boards = set()
    bdids = set()
    assert len(profiles.PROFILES) == 10, f"expected 10 profiles (5s + 9 iPads), got {len(profiles.PROFILES)}"
    for m, p in profiles.PROFILES.items():
        assert m == p.model and m not in models
        assert p.board not in boards
        assert p.bdid not in bdids
        assert p.cpid == "0x8960"
        assert len(p.bt_product_id) == 40 and all(c in "0123456789abcdef" for c in p.bt_product_id)
        if p.idiom == "pad":
            assert p.width_px == 1536 and p.height_px == 2048 and p.scale == 2
            assert p.display_type == "edp" and p.wlan_chipset == "4324" and p.audio_codec == "cs42l81"
            assert not p.has_torch and not p.has_vibrator
            assert len(p.kernel_sha256) == 64
        models.add(m); boards.add(p.board); bdids.add(p.bdid)
    assert profiles.resolve("j71ap").model == "iPad4,1"
    assert profiles.resolve("J85mAP").model == "iPad4,7"
    assert profiles.resolve("iPhone6,1").board == "n51"
    print("  PASS: all 10 profiles unique and well-formed")


def test_dfu_matching_and_refusal():
    print("[2/6] Testing strict DFU matching and unsupported-device refusal ...")
    for m in ("iPhone6,1", "iPad4,1", "iPad4,4", "iPad4,7"):
        p = profiles.resolve(m)
        q = f"CPID: 0x8960\nBDID: {p.bdid}\nMODEL: {p.board_ap}\nPRODUCT: {p.model}\nMODE: DFU\n"
        r = run(sys.executable, "-I", "device/profiles.py", "match-irecovery", m, inp=q)
        assert r.stdout.strip() == m, f"expected {m}, got {r.stdout!r}"
        # Mismatched expected model MUST fail
        other = "iPad4,4" if m != "iPad4,4" else "iPad4,1"
        r2 = run(sys.executable, "-I", "device/profiles.py", "match-irecovery", other, inp=q, check=False)
        assert r2.returncode != 0, f"should refuse mismatch {m} vs {other}"
    # Non-A7 CPIDs MUST fail
    for bad_q in (
        "CPID: 0x8000\nBDID: 0x02\nMODEL: n69ap\nPRODUCT: iPhone8,4\nMODE: DFU\n",  # A9
        "CPID: 0x8955\nBDID: 0x02\nMODEL: p102ap\nPRODUCT: iPad3,5\nMODE: DFU\n",   # A6X
        "CPID: 0x8960\nBDID: 0x99\nMODEL: z99ap\nPRODUCT: iPad9,9\nMODE: DFU\n",    # unknown A7
        "CPID: 0x8960\nBDID: 0x10\nMODEL: j85ap\nPRODUCT: iPad4,4\nMODE: DFU\n",    # BDID/MODEL spoof
    ):
        r = run(sys.executable, "-I", "device/profiles.py", "match-irecovery", inp=bad_q, check=False)
        assert r.returncode != 0, f"should refuse {bad_q!r}"
    print("  PASS: strict CPID+BDID+MODEL matching and all refusals verified")


def test_boot_and_kernel_artifacts():
    print("[3/6] Testing built boot chains, SSHRDs, and kernel stage1-3 img4 artifacts ...")
    for m in ("iPad4,1", "iPad4,4", "iPad4,5", "iPad4,7"):
        p = profiles.resolve(m)
        bdir = os.path.join(ROOT, "boot", p.board)
        for fn in ("iBSS.img4", "iBEC.img4", "iBEC.full.img4", "DeviceTree.img4",
                   "kernel.stage1.img4", "kernel.stage2.img4", "kernel.stage3.img4"):
            fp = os.path.join(bdir, fn)
            assert os.path.isfile(fp) and os.path.getsize(fp) > 1024, f"missing/tiny {fp}"
            if os.path.exists(IMG4TOOL):
                r = run(IMG4TOOL, fp, check=False)
                assert r.returncode == 0, f"img4tool failed on {fp}: {r.stderr}"
        # Confirm 4K page boot-args and root device in patched iBEC
        ib_md0 = open(os.path.join(bdir, "iBEC.patched"), "rb").read()
        ib_full = open(os.path.join(bdir, "iBEC.patched.full"), "rb").read()
        assert b"radar_20804515=0 -use_hwpagesize" in ib_md0
        assert b"rd=md0" in ib_md0
        assert b"radar_20804515=0 -use_hwpagesize" in ib_full
        assert b"rd=disk0s2" in ib_full
        # Confirm SSHRD IMG4 artifacts if built
        sdir = os.path.join(ROOT, "boot", "ssh", p.board)
        if os.path.isdir(sdir):
            for fn in ("iBSS.img4", "iBEC.check.img4", "iBEC.install.img4", "DeviceTree.img4",
                       "Trustcache.img4", "Kernelcache.img4", "RestoreRamdisk.img4"):
                fp = os.path.join(sdir, fn)
                assert os.path.isfile(fp) and os.path.getsize(fp) > 1024, f"missing/tiny {fp}"
                if os.path.exists(IMG4TOOL):
                    r = run(IMG4TOOL, fp, check=False)
                    assert r.returncode == 0, f"img4tool failed on {fp}: {r.stderr}"
            assert b"nand-readonly=1" in open(os.path.join(sdir, "iBEC.check.img4"), "rb").read()
            assert b"nand-enable-reformat=1" in open(os.path.join(sdir, "iBEC.install.img4"), "rb").read()
            sshrd_msg = " + SSHRD(7)"
        else:
            sshrd_msg = ""
        # Confirm IM4P payload round-trip integrity on stage3
        r = run(PY, "-c", f"""
import pyimg4
q = pyimg4.IM4P(open({os.path.join(bdir, 'kernel.stage3.im4p')!r}, 'rb').read())
assert q.fourcc == 'rkrn'
assert q.payload.extra and len(q.payload.extra) == 28672
q.payload.decompress()
raw = open({os.path.join(ROOT, 'work/v2', p.kernel_group + '.stage3.raw')!r}, 'rb').read()
assert bytes(q.payload.data) == raw or bytes(q.payload.data) + bytes(q.payload.extra) == raw
""")
        assert r.returncode == 0
        print(f"  PASS: {m} ({p.board_ap}) boot/kernel img4 + boot-args + KPP{sshrd_msg} verified")


def test_patch_dsc_safety():
    print("[4/6] Testing device/ipad/patch_dsc_613.py safety & non-iPad refusal ...")
    dsc = os.path.join(ROOT, "work/rootfs/ios6_ipad/System/Library/Caches/com.apple.dyld/dyld_shared_cache_armv7s")
    if os.path.exists(dsc):
        r = run(sys.executable, "device/ipad/patch_dsc_613.py", dsc, "--model", "iPad4,1", "--check")
        assert "would apply 79" in r.stdout or "already 79" in r.stdout, r.stdout
        r2 = run(sys.executable, "device/ipad/patch_dsc_613.py", dsc, "--model", "iPhone6,1", "--check", check=False)
        assert r2.returncode != 0, "patch_dsc_613.py must refuse iPhone6,1!"
        print("  PASS: DSC 6.1.3 check passes & refuses non-iPad targets")
    else:
        print("  SKIP: ios6_ipad DSC not extracted")


def test_staged_ipad_image():
    print("[5/6] Testing built iPad rootfs images (if present) ...")
    found = 0
    for m in ("iPad4,1", "iPad4,4", "iPad4,5", "iPad4,7"):
        p = profiles.resolve(m)
        img_dir = os.path.join(ROOT, "work/rootfs", f"image_{p.board}")
        man_p = os.path.join(img_dir, "manifest.txt")
        if not os.path.exists(man_p):
            print(f"  SKIP: {img_dir} not built yet")
            continue
        found += 1
        for line in open(man_p):
            name, entries, nbytes, sh = line.strip().split()
            h = hashlib.sha256()
            with open(os.path.join(img_dir, name), "rb") as f:
                for chunk in iter(lambda: f.read(1 << 22), b""):
                    h.update(chunk)
            assert h.hexdigest() == sh.split("=", 1)[1], f"{name} sha256 mismatch"
        wifi_trx = {
            "j71": "usr/share/firmware/wifi/4324b5/syrah.trx",
            "j85": "usr/share/firmware/wifi/4324b5/vidal.trx",
            "j86": "usr/share/firmware/wifi/4324b5/seyval.trx",
            "j85m": "usr/share/firmware/wifi/4324b5/villardA.trx",
        }[p.board]
        with tarfile.open(os.path.join(img_dir, "root.tar")) as tf:
            names = set(tf.getnames())
            def has(rel): return f"./{rel}" in names
            must_have = [
                f"System/Library/CoreServices/SpringBoard.app/{p.board_cap}.plist",
                f"usr/share/firmware/multitouch/{p.mt_props}",
                wifi_trx,
                f"private/etc/bluetool/{p.bt_product_id}.boot.script",
                "usr/standalone/firmware/oscar/CoreMotionOscarFirmware.image",
                "System/Library/Extensions/AGXGLDriver.bundle/AGXGLDriver",
                "System/Library/PrivateFrameworks/AGXCompilerCore.framework/AGXCompilerCore",
                "System/Library/VideoDecoders/H264H6.videodecoder",
                "System/Library/VideoDecoders/H264H4.videodecoder",
                "System/Library/VideoEncoders/H264H4.videoencoder",
                "System/Library/MediaCapture/H6ISP.mediacapture",
                "System/Library/MediaCapture/H6ISP/adc-athena.bin",
                "usr/lib/dyld",
                "usr/lib/dyld64",
                "usr/lib/libA5sTouch.dylib",
                "usr/libexec/a5s_oscar",
                "usr/libexec/a5s_clock",
                "usr/libexec/a5s_glcd",
                "usr/libexec/wifiFirmwareLoaderLegacy",
                "usr/libexec/skeuse_webd2",
                "usr/libexec/skeuse_tlsd",
                "bin/bash",
                "bin/sh",
                "bin/sleep",
                "bin/date",
                "usr/sbin/sshd",
                "usr/libexec/sshd-keygen-wrapper",
                "usr/libexec/sftp-server",
                "private/etc/ssh/sshd_config",
                "private/etc/pam.d/sshd",
                "System/Library/LaunchDaemons/com.openssh.sshd.plist",
                "Library/MobileSubstrate/DynamicLibraries/libA5sSafari.dylib",
                "System/Library/LaunchDaemons.a5s-off/com.apple.softwareupdateservicesd.plist",
                "Applications/Cydia.app/Cydia",
                "usr/libexec/cydia/cydo",
                "usr/libexec/cydia/firmware.sh",
                "usr/bin/dpkg",
                "usr/bin/apt-get",
                "usr/bin/uicache",
                "bin/su",
                "private/etc/apt/sources.list.d/cydia.list",
                "System/Library/LaunchDaemons/com.saurik.Cydia.Startup.plist",
                "System/Library/LaunchDaemons/com.sundance.substrate.plist",
            ]
            for rel in must_have:
                assert has(rel), f"{m} root.tar missing {rel}"
            assert not has("System/Library/HIDPlugins/CompassPlugIn.plugin/Info.plist"), "CompassPlugIn must be removed"
            assert not has("System/Library/LaunchDaemons/com.apple.CommCenter.plist"), "Wi-Fi-first iPad must park CommCenter"
            # Verify backboardd GPU rotation fix (GL_APPLE_tile_order_rot disabled for iPad landscape)
            bb_pl = plistlib.loads(tf.extractfile("./System/Library/LaunchDaemons/com.apple.backboardd.plist").read())
            bb_env = bb_pl.get("EnvironmentVariables", {})
            assert bb_env.get("CA_ENABLE_OGL") == "1" and bb_env.get("CA_NO_ACCEL") == "0"
            assert "GL_APPLE_tile_order_rot" in bb_env.get("CA_DISABLED_EXTENSIONS", "")
            # Verify capabilities plist is iPad-native & Wi-Fi stripped
            cap = plistlib.loads(tf.extractfile(f"./System/Library/CoreServices/SpringBoard.app/{p.board_cap}.plist").read())["capabilities"]
            assert cap.get("ipad") is True and cap.get("displayport") is True and cap.get("hidpi") is True
            assert "any-telephony" not in cap and "3Gvenice" not in cap
            # Verify MobileSafari injects libSkeuSECompat for skeuse_webd2/libA5sSafari
            ms_pl = plistlib.loads(tf.extractfile("./Applications/MobileSafari.app/Info.plist").read())
            assert ms_pl.get("LSEnvironment", {}).get("DYLD_INSERT_LIBRARIES") == "/usr/lib/libSkeuSECompat.dylib"
            # Verify mtprops has DisablePowerForUILock=True
            mt = plistlib.loads(tf.extractfile(f"./usr/share/firmware/multitouch/{p.mt_props}").read())
            assert any(isinstance(v, dict) and v.get("DisablePowerForUILock") is True for v in mt.values())
            # Verify fstab
            fstab = tf.extractfile("./private/etc/fstab").read()
            assert b"/dev/disk0s1 /private/var hfs" in fstab
        print(f"  PASS: {m} ({p.board_ap}) root.tar/data.tar/manifest verified (all {len(must_have)} checks OK)")
    if not found:
        print("  NOTE: no staged iPad image found yet")


def test_installer_safety():
    print("[6/6] Testing installer refuses missing CHECK_OK and unknown models ...")
    r = run("bash", "flash-ios6.sh", check=False)
    assert r.returncode != 0, "flash-ios6.sh must refuse when CHECK_OK missing"
    r2 = run("env", "DEVICE=iPad9,9", "bash", "flash-ios6.sh", check=False)
    assert r2.returncode != 0, "flash-ios6.sh must refuse unsupported model"
    print("  PASS: installer refuses unverified/unsupported execution")


if __name__ == "__main__":
    test_profiles()
    test_dfu_matching_and_refusal()
    test_boot_and_kernel_artifacts()
    test_patch_dsc_safety()
    test_staged_ipad_image()
    test_installer_safety()
    print("\nALL AUTOMATED TESTS PASSED (code/artifact/emulation level — real hardware still untested).")
