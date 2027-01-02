#!/usr/bin/env python3
# Sundance-XL — A7 iPad hardware step for an iPad iOS 6.1.3 (10B329) rootfs.
# Copyright (C) 2026  KiwiOnGit, RosemaryDude, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Stage a native iPad iOS 6.1.3 (10B329) rootfs for an A7 iPad (iPad4,1..iPad4,9).

Unlike the iPhone 5s port (which applies Skeuse's iPhone 6.1.4 overlay), this starts
from real iPad 6.1.3 (`--ios6 work/rootfs/ios6_ipad`), keeping native ~ipad apps,
2048x1536 assets, multitasking gestures, Smart Cover support, and 4K pages, then
layers on:
  - device/ipad/patch_dsc_613.py (non-16K Skeuse + security + board-ID patches)
  - Cross-platform Skeuse shims/assets extracted from release/skeuse-overlay.tar
  - Target iPad's own iOS 10.2.1 firmware & drivers (Wi-Fi BCM4324B5, BlueTool HCDs,
    multitouch .mtprops with DisablePowerForUILock, M7 Oscar, Audio Tunings, ColorSync,
    AGXCompilerCore, dyld64 + patch_dsc64_xpc6.py)
  - Built A7 binaries (libA5sTouch, a5s_gpu/glcd, a5s_video/vdec, H6ISP camera,
    a5s_oscar, a5s_clock, a5s_wifi_link/dhcp, libA5sInstall, libA5sLockbot,
    skeuse_webd2/tlsd + libA5sSafari)
  - Wi-Fi-only capability stripping (no cellular/telephony/SMS/baseband daemons)
  - OTA update disable + /etc/hosts block

usage:
  port_rootfs_ipad.py --model iPad4,1 --ios6 work/rootfs/ios6_ipad \
      --ios10 work/rootfs/ios10_ipad --stage work/rootfs/stage_j71 \
      --owners work/rootfs/owners_j71.json [--device-dir work/device/j71]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import shutil
import stat
import struct
import subprocess
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "third_party/Skeuse/tools"))

import profiles  # noqa: E402
from camera_720p import fix as camera_720p_fix  # noqa: E402
import overlay as sk_overlay  # noqa: E402

# Pinned SHA-256 prefixes verified from iPad_64bit & iPad_64bit_TouchID 10.2.1 BlueTool (offsets resolved dynamically).
BLUETOOL_HCD_SHA256 = {
    "Syrah": {
        "BCM4324B5_14.2.756.1335_Syrah_OS_MUR_20160926.hcd": (61674, "ef35dea653526412"),
        "BCM4324B5_14.2.756.1336_Syrah_OS_USI_20160926.hcd": (61674, "0d448e0b7261b4fc"),
    },
    "Dureza": {
        "BCM4324B5_14.2.756.1325_Dureza_OS_MUR_20160926.hcd": (61676, "8f28112953bf1006"),
        "BCM4324B5_14.2.756.1326_Dureza_OS_USI_20160926.hcd": (61676, "7d73b896ad0ed544"),
    },
    "Vidal": {
        "BCM4324B5_14.2.756.1339_Vidal_OS_MUR_20160926.hcd": (61675, "4712466166f3c536"),
        "BCM4324B5_14.2.756.1340_Vidal_OS_USI_20160926.hcd": (61675, "8ddbe79a55f74b22"),
    },
    "Seyval": {
        "BCM4324B5_14.2.756.1329_Seyval_OS_MUR_20160926.hcd": (61676, "0dc19baea72bc718"),
        "BCM4324B5_14.2.756.1330_Seyval_OS_USI_20160926.hcd": (61676, "d7d3912a8a7053d0"),
    },
}

# Cross-platform files extracted from release/skeuse-overlay.tar (never iPhone apps/plists/caches!).
OVERLAY_EXTRACT = (
    "usr/lib/libSkeuSECompat.dylib",
    "usr/lib/libSkeuSELockdownShim.dylib",
    "usr/lib/libSkeuSEBTFix.dylib",
    "usr/lib/libSkeuSELog10.dylib",
    "usr/share/skeuse/cacert.pem",
    "private/var/Keychains/TrustStore.sqlite3",
    "System/Library/LaunchDaemons/com.skeuse.tlsd.plist",
    "System/Library/LaunchDaemons/com.skeuse.webd2.plist",
    # POSIX shell + coreutils needed by a5s_wifi_dhcp.sh, sshd-keygen-wrapper, and SSH sessions
    "bin/bash",
    "bin/cat",
    "bin/chgrp",
    "bin/chmod",
    "bin/chown",
    "bin/cp",
    "bin/date",
    "bin/dd",
    "bin/echo",
    "bin/egrep",
    "bin/false",
    "bin/fgrep",
    "bin/grep",
    "bin/gunzip",
    "bin/gzip",
    "bin/kill",
    "bin/ln",
    "bin/ls",
    "bin/mkdir",
    "bin/mktemp",
    "bin/mv",
    "bin/ping",
    "bin/pwd",
    "bin/readlink",
    "bin/rm",
    "bin/rmdir",
    "bin/sed",
    "bin/sleep",
    "bin/stty",
    "bin/sync",
    "bin/tar",
    "bin/touch",
    "bin/true",
    "bin/uname",
    "sbin/dmesg",
    "sbin/reboot",
    "usr/sbin/sysctl",
    "usr/bin/basename",
    "usr/bin/cut",
    "usr/bin/df",
    "usr/bin/dirname",
    "usr/bin/du",
    "usr/bin/env",
    "usr/bin/find",
    "usr/bin/head",
    "usr/bin/hostname",
    "usr/bin/id",
    "usr/bin/killall",
    "usr/bin/openssl",
    "usr/bin/scp",
    "usr/bin/sftp",
    "usr/bin/ssh",
    "usr/bin/ssh-keygen",
    "usr/bin/stat",
    "usr/bin/tail",
    "usr/bin/tee",
    "usr/bin/tr",
    "usr/bin/uptime",
    "usr/bin/wc",
    "usr/bin/which",
    "usr/bin/whoami",
    "usr/bin/xargs",
    # OpenSSH daemon & libs (plus bash readline/ncurses and PAM modules)
    "usr/lib/libreadline.6.0.dylib",
    "usr/lib/libhistory.6.0.dylib",
    "usr/lib/libncurses.5.dylib",
    "usr/lib/libcrypto.0.9.8.dylib",
    "usr/lib/libssl.0.9.8.dylib",
    "usr/lib/libpam.1.dylib",
    "usr/lib/pam/pam_deny.so",
    "usr/lib/pam/pam_nologin.so",
    "usr/lib/pam/pam_permit.so",
    "usr/lib/pam/pam_rootok.so",
    "usr/lib/pam/pam_unix.so",
    "usr/libexec/sftp-server",
    "usr/libexec/sshd-keygen-wrapper",
    "usr/sbin/sshd",
    "private/etc/pam.d/sshd",
    "private/etc/ssh/moduli",
    "private/etc/ssh/ssh_config",
    "private/etc/ssh/sshd_config",
    "System/Library/LaunchDaemons/com.openssh.sshd.plist",
)
OVERLAY_SYMLINKS = (
    ("bin/sh", "bash"),
    ("sbin/halt", "reboot"),
    ("usr/bin/false", "/bin/false"),
    ("usr/bin/true", "/bin/true"),
    ("usr/lib/libcrypto.dylib", "libcrypto.0.9.8.dylib"),
    ("usr/lib/libssl.dylib", "libssl.0.9.8.dylib"),
    ("usr/lib/libpam.dylib", "libpam.1.dylib"),
    ("usr/lib/libreadline.6.dylib", "libreadline.6.0.dylib"),
    ("usr/lib/libreadline.dylib", "libreadline.6.0.dylib"),
    ("usr/lib/libhistory.6.dylib", "libhistory.6.0.dylib"),
    ("usr/lib/libhistory.dylib", "libhistory.6.0.dylib"),
)

# Keep coreaudio! Only strip actual cellular/telephony keys:
WIFI_ONLY_STRIP_CAPS = (
    "3Gvenice", "any-telephony", "telephony", "telephony-maximum-generation",
    "personal-hotspot", "sms", "mms", "gps", "cellular-data", "lte",
)

SB = "System/Library/CoreServices/SpringBoard.app"
MT = "System/Library/Frameworks/MediaToolbox.framework"
TUN = "Library/Audio/Tunings"
LD = "System/Library/LaunchDaemons"
OFF = "System/Library/LaunchDaemons.a5s-off"


def copytree_clean(src: str, dst: str) -> None:
    if os.path.exists(dst):
        shutil.rmtree(dst)
    print(f"copying base iPad 6.1.3 tree -> {dst} ...", flush=True)
    sk_overlay._copytree(src, dst)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--ios6", required=True)
    ap.add_argument("--ios6-owners", required=True)
    ap.add_argument("--ios10", required=True)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--owners", required=True)
    ap.add_argument("--overlay", default=os.path.join(ROOT, "release/skeuse-overlay.tar"))
    ap.add_argument("--device-dir", default="")
    ap.add_argument("--skip-copy", action="store_true", help="Reuse existing --stage dir (for incremental testing)")
    ap.add_argument("--with-cellular", action="store_true", help="Keep cellular caps/CommCenter enabled (baseband not yet implemented on iPad)")
    a = ap.parse_args()

    prof = profiles.resolve(a.model)
    if prof.idiom != "pad":
        raise SystemExit(f"port_rootfs_ipad.py refuses non-iPad model {prof.model}")
    wifi_only_mode = (not prof.has_cellular) or (not a.with_cellular)
    if prof.has_cellular and wifi_only_mode:
        print(f"NOTE: {prof.model} ({prof.board_ap}) is a cellular variant; building in Wi-Fi-first mode (cellular caps/CommCenter parked; baseband deferred).")

    devdir = a.device_dir or os.path.join(ROOT, "work/device", prof.board)
    S = lambda rel: os.path.join(a.stage, rel)
    T = lambda rel: os.path.join(a.ios10, rel)
    LDID = os.path.join(os.environ.get("THEOS", os.path.join(ROOT, "third_party/theos")), "toolchain/linux/iphone/bin/ldid")
    warn: list[str] = []

    if not a.skip_copy:
        copytree_clean(a.ios6, a.stage)
    own = json.load(open(a.ios6_owners))

    def put(rel: str, data: bytes, mode: int = 0o644, uid: int = 0, gid: int = 0) -> None:
        p = S(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if os.path.lexists(p):
            os.remove(p)
        with open(p, "wb") as f:
            f.write(data)
        os.chmod(p, mode)
        own[rel] = [uid, gid, mode, stat.S_IFREG]

    def link(rel: str, target: str) -> None:
        p = S(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if os.path.lexists(p):
            os.remove(p)
        os.symlink(target, p)
        own[rel] = [0, 0, 0o755, stat.S_IFLNK]

    def copy_tree_from_dir(src_root: str, dst_rel_prefix: str = "", default_exec: bool = False) -> int:
        cnt = 0
        for r, ds, fs in os.walk(src_root):
            for f in fs:
                full = os.path.join(r, f)
                rel = os.path.join(dst_rel_prefix, os.path.relpath(full, src_root)).lstrip("/")
                if os.path.islink(full):
                    link(rel, os.readlink(full))
                else:
                    mode = 0o755 if (default_exec or (os.stat(full).st_mode & 0o111) or not f.endswith((".plist", ".bin", ".txt", ".trx", ".hcd", ".icc", ".dat", ".ttf"))) else 0o644
                    put(rel, open(full, "rb").read(), mode)
                    cnt += 1
        return cnt

    def park_daemon(label: str) -> None:
        src = S(f"{LD}/{label}.plist")
        dst_rel = f"{OFF}/{label}.plist"
        if os.path.exists(src):
            os.makedirs(S(OFF), exist_ok=True)
            own[OFF] = [0, 0, 0o755, stat.S_IFDIR]
            os.rename(src, S(dst_rel))
            own[dst_rel] = own.pop(f"{LD}/{label}.plist", [0, 0, 0o644, stat.S_IFREG])
            print("  parked:", label)

    # 1. Extract cross-platform Skeuse shims/assets from skeuse-overlay.tar
    print("[1/12] Extracting cross-platform Skeuse shims and TLS assets ...")
    with tarfile.open(a.overlay) as tf:
        man = json.load(tf.extractfile("manifest.json"))
        by_path = {e["p"]: e for e in man["entries"]}
        for rel in OVERLAY_EXTRACT:
            e = by_path.get(rel)
            if not e or e.get("how") != "whole":
                raise SystemExit(f"overlay missing expected whole entry: {rel}")
            data = tf.extractfile(f"blobs/{e['blob']}").read()
            assert hashlib.sha1(data).hexdigest() == e["h"], f"overlay hash mismatch: {rel}"
            put(rel, data, e["m"] & 0o7777, e["u"], e["g"])
        for d_rel in ("private/etc/pam.d", "private/etc/ssh", "usr/lib/pam", "usr/share/skeuse"):
            own.setdefault(d_rel, [0, 0, 0o755, stat.S_IFDIR])
        for rel, tgt in OVERLAY_SYMLINKS:
            link(rel, tgt)
        # dyld64 from ios10_ipad/usr/lib/dyld + overlay SKZ1 delta
        e64 = by_path["usr/lib/dyld64"]
        dyld64 = sk_overlay.apply_delta(open(T("usr/lib/dyld"), "rb").read(), tf.extractfile(f"blobs/{e64['blob']}").read())
        assert hashlib.sha1(dyld64).hexdigest() == e64["h"], "dyld64 hash mismatch"
        put("usr/lib/dyld64", dyld64, 0o755)
    # Remove any old iPhone-only file references if present; keep private/etc/hosts clean
    hosts_p = S("private/etc/hosts")
    hosts = open(hosts_p, "rb").read()
    if b"apple-mobile.query.yahooapis.com" not in hosts:
        hosts += b"\n127.0.0.1\tapple-mobile.query.yahooapis.com\n"
    if b"# a5s-ota-block" not in hosts:
        hosts += b"\n# a5s-ota-block\n" + b"".join(
            f"0.0.0.0 {h}\n".encode() for h in ("mesu.apple.com", "updates.cdn-apple.com", "appldnld.apple.com", "oscdn.apple.com")
        )
    put("private/etc/hosts", hosts, 0o644)

    # 2. Patch iOS 6.1.3 dyld_shared_cache_armv7s (4K pages, keep stock usr/lib/dyld!)
    print("[2/12] Patching iPad 6.1.3 dyld_shared_cache_armv7s ...")
    dsc_rel = "System/Library/Caches/com.apple.dyld/dyld_shared_cache_armv7s"
    subprocess.run([sys.executable, os.path.join(HERE, "patch_dsc_613.py"), S(dsc_rel), "--model", prof.model], check=True)

    # 3. Native iPad SpringBoard capabilities, fairplayd.P102, MediaToolbox, Audio/Tunings
    print(f"[3/12] Installing iPad capabilities & tunings for {prof.model}/{prof.board_cap} ...")
    caps = plistlib.load(open(S(f"{SB}/P102AP.plist"), "rb"))
    cap_d = caps.setdefault("capabilities", {})
    cap_d["ipad"] = True
    cap_d["hidpi"] = True
    cap_d["displayport"] = True
    cap_d["hall-effect-sensor"] = True
    cap_d["multitasking-gestures"] = True
    cap_d["device-name"] = "iPad"
    cap_d["marketing-name"] = prof.name
    if wifi_only_mode:
        for k in WIFI_ONLY_STRIP_CAPS:
            cap_d.pop(k, None)
    cap_bytes = plistlib.dumps(caps, fmt=plistlib.FMT_BINARY)
    for alias in prof.cap_aliases:
        put(f"{SB}/{alias}.plist", cap_bytes)
    # FairPlay: allow fairplayd.P102 on this iPad4,x model
    fpd_rel = f"{LD}/com.apple.fairplayd.P102.plist"
    if os.path.exists(S(fpd_rel)):
        fpd = plistlib.load(open(S(fpd_rel), "rb"))
        mach = fpd.setdefault("LimitLoadToHardware", {}).setdefault("machine", [])
        if prof.model not in mach:
            mach.append(prof.model)
        put(fpd_rel, plistlib.dumps(fpd, fmt=plistlib.FMT_BINARY))
    # MediaToolbox AVCaptureSession (720p encoding cap — A7 VXE380 hangs at 1080p)
    av_p = f"{MT}/P102/AVCaptureSession.plist"
    put(av_p, camera_720p_fix(open(S(av_p), "rb").read()))
    link(f"{MT}/{prof.target_type}", "P102")
    # Native iPad Audio Tunings from iOS 10.2.1 (fallback to P102 if board dir absent in non-TouchID IPSW)
    tun_src = T(f"{TUN}/{prof.audio_tuning}")
    if os.path.isdir(tun_src):
        n_tun = copy_tree_from_dir(tun_src, f"{TUN}/{prof.audio_tuning}")
        print(f"  audio tunings: {prof.audio_tuning} ({n_tun} files from iOS 10.2.1)")
    else:
        link(f"{TUN}/{prof.audio_tuning}", "P102")
        warn.append(f"audio tunings {prof.audio_tuning} absent in ios10 dir; linked to P102")

    # 4. Multitouch firmware (.mtprops + DisablePowerForUILock=True)
    print(f"[4/12] Installing multitouch firmware {prof.mt_props} ...")
    mt_src = T(f"usr/share/firmware/multitouch/{prof.mt_props}")
    if not os.path.isfile(mt_src):
        raise SystemExit(f"missing {mt_src} (never fall back to iPhone mtprops!)")
    mt_d = plistlib.loads(open(mt_src, "rb").read())
    ctl = [v for v in mt_d.values() if isinstance(v, dict)]
    if not ctl:
        warn.append(f"{prof.mt_props}: no touch controller dict entries found")
    for v in ctl:
        v["DisablePowerForUILock"] = True
    put(f"usr/share/firmware/multitouch/{prof.mt_props}", plistlib.dumps(mt_d))
    # Also install the DT-compatible name (e.g. J72.mtprops for J71AP since DT says multi-touch,j72)
    dt_mt_name = prof.mt_compat.upper() + ".mtprops"
    if dt_mt_name != prof.mt_props and os.path.isfile(T(f"usr/share/firmware/multitouch/{dt_mt_name}")):
        mt2 = plistlib.loads(open(T(f"usr/share/firmware/multitouch/{dt_mt_name}"), "rb").read())
        for v in mt2.values():
            if isinstance(v, dict):
                v["DisablePowerForUILock"] = True
        put(f"usr/share/firmware/multitouch/{dt_mt_name}", plistlib.dumps(mt2))

    # 5. Wi-Fi (BCM4324B5 firmware + patched wifiFirmwareLoaderLegacy + DHCP helper)
    print("[5/12] Installing BCM4324B5 Wi-Fi firmware & loader ...")
    wifi_dir = T("usr/share/firmware/wifi/4324b5")
    if not os.path.isdir(wifi_dir):
        raise SystemExit(f"missing {wifi_dir} (refusing to use iPhone Wi-Fi firmware)")
    n_wifi = copy_tree_from_dir(wifi_dir, "usr/share/firmware/wifi/4324b5")
    if prof.wlan_module.startswith("villard"):
        warn.append(f"{prof.model} uses {prof.wlan_module} Wi-Fi fw from iPad_64bit_TouchID_10.2.1 IPSW")
    print(f"  wifi/4324b5: {n_wifi} files")

    wl_rel = "usr/libexec/wifiFirmwareLoaderLegacy"
    wl = bytearray(open(T(wl_rel), "rb").read())
    q = 32
    for _ in range(struct.unpack_from("<I", wl, 16)[0]):
        c, sz = struct.unpack_from("<II", wl, q)
        if c == 0xe:
            wl[q + 12:q + 28] = b"/usr/lib/dyld64\0"
        q += sz
    sb_calls = [
        i for i in range(0x4000, 0x6500, 4)
        if (w := struct.unpack_from("<I", wl, i)[0]) >> 26 == 0x25
        and i + (((w & 0x3ffffff) ^ 0x2000000) - 0x2000000) * 4 == 0x6950
    ]
    assert sb_calls == [0x5858, 0x58b8], f"unexpected wifiFirmwareLoaderLegacy sandbox_init sites: {sb_calls}"
    for i in sb_calls:
        struct.pack_into("<I", wl, i, 0x52800000)  # mov w0, #0
    os.makedirs(devdir, exist_ok=True)
    put(wl_rel, bytes(wl), 0o755)
    ent = subprocess.run([LDID, "-e", T(wl_rel)], capture_output=True, check=True).stdout
    ent_p = os.path.join(devdir, "wifi.ent")
    open(ent_p, "wb").write(ent)
    subprocess.run([LDID, f"-S{ent_p}", S(wl_rel)], check=True)
    wl_pl = plistlib.load(open(S(f"{LD}/com.apple.wifiFirmwareLoader.plist"), "rb"))
    wl_pl.update(ProgramArguments=["/" + wl_rel], ThrottleInterval=10)
    put(f"{LD}/com.apple.wifiFirmwareLoader.plist", plistlib.dumps(wl_pl))
    put("usr/libexec/a5s_wifi_dhcp.sh", open(os.path.join(ROOT, "device/a5s_wifi_dhcp.sh"), "rb").read(), 0o755)
    put("usr/libexec/a5s_wifi_link", open(os.path.join(devdir, "a5s_wifi_link"), "rb").read(), 0o755)
    put(f"{LD}/com.a5s.wifi-dhcp.plist", open(os.path.join(ROOT, "device/com.a5s.wifi-dhcp.plist"), "rb").read())

    # 6. Bluetooth (BCM4324B5 HCD from iPad BlueTool + DT product-id scripts)
    print(f"[6/12] Installing BCM4324B5 Bluetooth firmware ({prof.bt_hcd_prefix}) ...")
    bt = open(T("usr/sbin/BlueTool"), "rb").read()
    pinned = BLUETOOL_HCD_SHA256.get(prof.bt_hcd_prefix, {})
    out = subprocess.run(
        [sys.executable, os.path.join(HERE, "extract_bluetool_hcd.py"), T("usr/sbin/BlueTool"), prof.bt_product_id],
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    hcd_blobs: list[tuple[str, bytes]] = []
    for line in out:
        toks = line.split()
        if len(toks) == 6 and toks[3].startswith("off=") and toks[4].startswith("len=") and toks[5].startswith("sha256="):
            fname = toks[2]
            off = int(toks[3][4:], 16)
            ln = int(toks[4][4:])
            sha_pre = toks[5][7:]
            blob = bt[off:off + ln]
            if pinned:
                assert fname in pinned, f"unexpected HCD {fname} for {prof.bt_hcd_prefix}"
                exp_ln, exp_sha = pinned[fname]
                assert ln == exp_ln and hashlib.sha256(blob).hexdigest().startswith(exp_sha), f"{fname}: BlueTool pinned hash/len mismatch"
            else:
                assert hashlib.sha256(blob).hexdigest().startswith(sha_pre), f"{fname}: dynamic BlueTool hash mismatch"
            hcd_blobs.append((fname, blob))
    if not hcd_blobs:
        raise SystemExit(f"{prof.model}: BlueTool HCD for {prof.bt_hcd_prefix} ({prof.bt_product_id}) not found")
    for fname, blob in hcd_blobs:
        put(f"private/etc/bluetool/{fname}", blob)
    sl = "bcm -s 0x01,0x00,0x00,0x01,0x01,0x00,0x01,0x00,0x00,0x00,0x00,0x01"
    bd = "private/etc/bluetool"
    put(f"{bd}/{prof.bt_product_id}.boot.script", (
        f"device -D\nwake on\npower off\nmsleep 100\npower on\nmsleep 100\nhci reset\nbcm -B\nmsleep 200\n"
        f"bcm -w /etc/bluetool/{hcd_blobs[0][0]}\nmsleep 200\ndevice -s 115200\nmsleep 200\nbcm -B\nmsleep 200\n"
        f"hci reset\nbcm -A\nbcm -N\n{sl}\nmsleep 200\nquit\n"
    ).encode())
    put(f"{bd}/{prof.bt_product_id}.init.script", b"quit\n")
    put(f"{bd}/{prof.bt_product_id}.deepsleep.script", f"device -D -S\nwake on\nhci reset\n{sl}\nwake off\nquit\n".encode())
    # Inject libSkeuSEBTFix into BTServer (same as Skeuse)
    bt_pl_rel = f"{LD}/com.apple.BTServer.plist"
    bt_pl = plistlib.load(open(S(bt_pl_rel), "rb"))
    bt_pl.setdefault("EnvironmentVariables", {})["DYLD_INSERT_LIBRARIES"] = "/usr/lib/libSkeuSEBTFix.dylib"
    put(bt_pl_rel, plistlib.dumps(bt_pl, fmt=plistlib.FMT_BINARY))

    # 7. M7 Oscar motion coprocessor + remove legacy CompassPlugIn.plugin (prevents backboardd crash)
    print("[7/12] Installing M7 Oscar firmware & removing incompatible CompassPlugIn ...")
    m7_rel = "usr/standalone/firmware/oscar/CoreMotionOscarFirmware.image"
    put(m7_rel, open(T(m7_rel), "rb").read())
    put("usr/libexec/a5s_oscar", open(os.path.join(devdir, "a5s_oscar"), "rb").read(), 0o755)
    put(f"{LD}/com.a5s.oscar.plist", open(os.path.join(ROOT, "device/com.a5s.oscar.plist"), "rb").read())
    cp_rel = "System/Library/HIDPlugins/CompassPlugIn.plugin"
    if os.path.isdir(S(cp_rel)):
        shutil.rmtree(S(cp_rel))
        for k in list(own):
            if k == cp_rel or k.startswith(cp_rel + "/"):
                own.pop(k, None)

    # 8. GPU, Video, Camera, Processor Clock, Touch power fix
    print("[8/12] Installing A7 GPU, Video, Camera, clock, and touch-power fix ...")
    put("usr/lib/libA5sTouch.dylib", open(os.path.join(devdir, "libA5sTouch.dylib"), "rb").read(), 0o755)
    for sub_t in ("gpu", "video", "camera"):
        src_t = os.path.join(devdir, sub_t)
        if os.path.isdir(src_t):
            copy_tree_from_dir(src_t)
        else:
            warn.append(f"missing built artifact dir: {src_t}")
    # OpenGLES (iOS 10) loads GLEngin1.bundle relative to its own framework dir
    link("System/Library/Frameworks/OpenGLES.framework/GLEngin1.bundle", "/System/Library/Frameworks/OpenGLE1.framework/GLEngin1.bundle")
    # AGXCompilerCore (arm64 shader compiler framework needed by a5s_glcd!)
    agxc = "System/Library/PrivateFrameworks/AGXCompilerCore.framework"
    copy_tree_from_dir(T(agxc), agxc)
    put(f"{LD}/com.a5s.glcd.plist", open(os.path.join(ROOT, "device/com.a5s.glcd.plist"), "rb").read())
    put(f"{LD}/com.a5s.clock.plist", open(os.path.join(ROOT, "device/com.a5s.clock.plist"), "rb").read())
    put("usr/libexec/a5s_clock", open(os.path.join(devdir, "a5s_clock"), "rb").read(), 0o755)
    # backboardd: native A7 GPU + libA5sTouch at launch.
    # Disable GL_APPLE_tile_order_rot because iOS 6.1.3 QuartzCore enables it (0x8A79 -> 0x8A7D)
    # on 90°/270° landscape rotations when width/height are multiples of 32 (1536x2048), causing
    # a 180° clipped frame and frozen rows 1536..2047 with iOS 10 GLEngin1/AGXGLDriver.
    bb_rel = f"{LD}/com.apple.backboardd.plist"
    bb = plistlib.load(open(S(bb_rel), "rb"))
    bb_env = bb.setdefault("EnvironmentVariables", {})
    bb_env.update(
        CA_NO_ACCEL="0", CA_ENABLE_OGL="1",
        CA_ENABLE_TILING="0", CA_DISABLE_DETACHED="1",
        CA_DISABLED_EXTENSIONS="GL_APPLE_tile_order_rot",
        DYLD_INSERT_LIBRARIES="/usr/lib/libA5sTouch.dylib",
    )
    put(bb_rel, plistlib.dumps(bb, fmt=plistlib.FMT_BINARY))

    # 9. VirtualAudio & locationd board IDs (repurpose P103 slot -> exact 4-char prefix!)
    print(f"[9/12] Patching VirtualAudio and locationd for {prof.target_type}/{prof.board_cap[:4]} ...")
    va_rel = "Library/Audio/Plug-Ins/HAL/VirtualAudio.plugin/VirtualAudio"
    va = bytearray(open(S(va_rel), "rb").read())
    t4 = prof.target_type.encode("ascii").ljust(4, b"\0") + b"\0"
    if va[0x20d404:0x20d409] == b"P103\0":
        va[0x20d404:0x20d409] = t4
        put(va_rel, bytes(va), 0o755)
        subprocess.run([LDID, "-S", "-Cadhoc", "-IVirtualAudio", S(va_rel)], check=True)
    elif va[0x20d404:0x20d409] != t4:
        warn.append(f"VirtualAudio: unexpected bytes at 0x20d404: {va[0x20d404:0x20d409]!r}")

    lo_rel = "usr/libexec/locationd"
    lo = bytearray(open(S(lo_rel), "rb").read())
    p4 = prof.board_cap[:4].encode("ascii") + b"\0"
    hw_b = bytes([0x1a if wifi_only_mode else 0x1b, 0x20])
    if lo[0x38a06a:0x38a06f] == b"P103\0" and lo[0xfac40:0xfac42] == b"\x1c\x20":
        lo_ent = subprocess.run([LDID, "-e", S(lo_rel)], capture_output=True, check=True).stdout
        lo[0x38a06a:0x38a06f] = p4
        lo[0xfac40:0xfac42] = hw_b
        put(lo_rel, bytes(lo), 0o755)
        lo_ent_p = os.path.join(devdir, "location.ent")
        open(lo_ent_p, "wb").write(lo_ent)
        subprocess.run([LDID, f"-S{lo_ent_p}", S(lo_rel)], check=True)
    elif lo[0x38a06a:0x38a06f] != p4:
        warn.append(f"locationd: unexpected bytes at 0x38a06a: {lo[0x38a06a:0x38a06f]!r}")
    if wifi_only_mode:
        # Wi-Fi-first mode has no baseband daemon; keep locationd from attempting modem lookups safely.
        put("usr/lib/libA5sLocGuard.dylib", open(os.path.join(devdir, "libA5sLocGuard.dylib"), "rb").read(), 0o755)
        lp_rel = f"{LD}/com.apple.locationd.plist"
        lp = plistlib.load(open(S(lp_rel), "rb"))
        lp.setdefault("EnvironmentVariables", {})["DYLD_INSERT_LIBRARIES"] = "/usr/lib/libA5sLocGuard.dylib"
        put(lp_rel, plistlib.dumps(lp, fmt=plistlib.FMT_BINARY))

    # 10. Install USB app signing & lockbot fixes + lockdownd hactivation shim
    print("[10/12] Installing installd, lockbot, and lockdownd shims ...")
    for job, lib in (("com.apple.mobile.installd", "libA5sInstall"), ("com.apple.mobile.lockbot", "libA5sLockbot")):
        put(f"usr/lib/{lib}.dylib", open(os.path.join(devdir, f"{lib}.dylib"), "rb").read(), 0o755)
        jp = f"{LD}/{job}.plist"
        jd = plistlib.load(open(S(jp), "rb"))
        jd.setdefault("EnvironmentVariables", {})["DYLD_INSERT_LIBRARIES"] = f"/usr/lib/libSkeuSECompat.dylib:/usr/lib/{lib}.dylib"
        put(jp, plistlib.dumps(jd, fmt=plistlib.FMT_BINARY))
    ld_rel = f"{LD}/com.apple.mobile.lockdown.plist"
    ld_pl = plistlib.load(open(S(ld_rel), "rb"))
    ld_pl.setdefault("EnvironmentVariables", {})["DYLD_INSERT_LIBRARIES"] = "/usr/lib/libSkeuSELockdownShim.dylib"
    put(ld_rel, plistlib.dumps(ld_pl, fmt=plistlib.FMT_BINARY))

    # 11. iOS 10 arm64 shared cache (patched with patch_dsc64_xpc6.py) + Safari WebKit engine & assets
    print("[11/12] Installing iOS 10 arm64 shared cache, ColorSync, and Safari engine ...")
    dsc64_rel = "System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64"
    os.makedirs(os.path.dirname(S(dsc64_rel)), exist_ok=True)
    shutil.copyfile(T(dsc64_rel), S(dsc64_rel))
    os.chmod(S(dsc64_rel), 0o644)
    own[dsc64_rel] = [0, 0, 0o644, stat.S_IFREG]
    subprocess.run([sys.executable, os.path.join(ROOT, "third_party/Skeuse/tools/patch_dsc64_xpc6.py"), S(dsc64_rel), "--apply"], check=True)
    copy_tree_from_dir(T("System/Library/ColorSync"), "System/Library/ColorSync")
    os.makedirs(S("usr/share/skeuse/fonts"), exist_ok=True)
    own["usr/share/skeuse/fonts"] = [0, 0, 0o755, stat.S_IFDIR]
    put("usr/share/skeuse/icudt57l.dat", open(T("usr/share/icu/icudt57l.dat"), "rb").read())
    for font in ("SFUIText.ttf", "SFUITextItalic.ttf", "SFUIDisplay.ttf"):
        put(f"usr/share/skeuse/fonts/{font}", open(T(f"System/Library/Fonts/CoreUI/{font}"), "rb").read())
    web_dir = os.path.join(devdir, "web")
    if os.path.isdir(web_dir):
        for binf in ("skeuse_webd2", "skeuse_tlsd"):
            if os.path.isfile(os.path.join(web_dir, binf)):
                put(f"usr/libexec/{binf}", open(os.path.join(web_dir, binf), "rb").read(), 0o755)
        for sf in ("libA5sSafari.dylib", "libA5sSafari.plist"):
            if os.path.isfile(os.path.join(web_dir, sf)):
                put(f"Library/MobileSubstrate/DynamicLibraries/{sf}", open(os.path.join(web_dir, sf), "rb").read(),
                    0o755 if sf.endswith("dylib") else 0o644)
        # Inject libSkeuSECompat into MobileSafari directly so libSkeuSESafari + libA5sSafari load
        # without globally setting DYLD_INSERT_LIBRARIES on SpringBoard (deferred until hardware test).
        ms_plist_rel = "Applications/MobileSafari.app/Info.plist"
        if os.path.isfile(S(ms_plist_rel)):
            ms_pl = plistlib.load(open(S(ms_plist_rel), "rb"))
            ms_pl.setdefault("LSEnvironment", {})["DYLD_INSERT_LIBRARIES"] = "/usr/lib/libSkeuSECompat.dylib"
            put(ms_plist_rel, plistlib.dumps(ms_pl, fmt=plistlib.FMT_BINARY))
    os.makedirs(S("private/var/mobile/Library/Caches/skeuse_webd2"), exist_ok=True)
    own["private/var/mobile/Library/Caches/skeuse_webd2"] = [501, 501, 0o755, stat.S_IFDIR]

    # 12. Disable cc_fips_test (10.2.1 corecrypto.kext already runs FIPS POST; iOS 6 launchd skips if missing),
    #     add stdMuxPTPEthValIDA USB configuration (all A7 iPad DTs request it),
    #     add AdditionalLanguages.plist & purplebuddy defaults,
    #     park OTA/broken daemons & cellular daemons (for Wi-Fi-first mode), ensure FairPlay/Logs dirs
    print("[12/12] Finalizing launchd and USB configuration ...")
    addlang_rel = "System/Library/PrivateFrameworks/Preferences.framework/AdditionalLanguages.plist"
    if os.path.isdir(S(os.path.dirname(addlang_rel))) and not os.path.exists(S(addlang_rel)):
        put(addlang_rel, plistlib.dumps({"AdditionalLanguages": []}, fmt=plistlib.FMT_XML), 0o644)
    usbc_rel = "System/Library/AppleUSBDevice/USBDeviceConfiguration.plist"
    if os.path.isfile(S(usbc_rel)):
        usbc = plistlib.load(open(S(usbc_rel), "rb"))
        cfgs = usbc.setdefault("configurations", {})
        if "standardMuxOnly" in cfgs and "stdMuxPTPEthValIDA" not in cfgs:
            cfgs["stdMuxPTPEthValIDA"] = cfgs["standardMuxOnly"]
            put(usbc_rel, plistlib.dumps(usbc, fmt=plistlib.FMT_XML))
            print("  added USB configuration: stdMuxPTPEthValIDA")
    fips_rel = "usr/libexec/cc_fips_test"
    if os.path.lexists(S(fips_rel)):
        fips_orig = fips_rel + ".orig"
        if not os.path.lexists(S(fips_orig)):
            os.rename(S(fips_rel), S(fips_orig))
            own[fips_orig] = own.pop(fips_rel, [0, 0, 0o755, stat.S_IFREG])
        else:
            os.remove(S(fips_rel))
            own.pop(fips_rel, None)
        print("  disabled: usr/libexec/cc_fips_test -> .orig")
    for d in (
        "com.apple.softwareupdateservicesd",
        "com.apple.mobile.softwareupdated",
        "com.apple.OTATaskingAgent",
        "com.apple.ubd",
        "com.apple.itdbprep.server",
        "com.apple.nfsconf",
        "com.apple.lskdrl",
    ):
        park_daemon(d)
    # CommCenterLite (CommCenterClassic -L) is modem-less and required even without cellular:
    # without com.apple.commcenter(.xpc), apps using CoreTelephony (e.g. YouTube, games) crash at
    # CoreTelephony + 0x2f912. Drop LimitLoadToHardware so cellular models running Wi-Fi-first load it.
    ccl_rel = f"{LD}/com.apple.CommCenterLite.plist"
    if os.path.isfile(S(ccl_rel)):
        ccl = plistlib.load(open(S(ccl_rel), "rb"))
        if "LimitLoadToHardware" in ccl:
            ccl.pop("LimitLoadToHardware", None)
            with open(S(ccl_rel), "wb") as f:
                plistlib.dump(ccl, f, fmt=plistlib.FMT_XML)
            print("  enabled: com.apple.CommCenterLite.plist for all A7 iPad models")
    if wifi_only_mode:
        for d in ("com.apple.CommCenter", "com.apple.CommCenterClassic", "com.apple.CommCenterRootHelper", "com.apple.CommCenterMobileHelper"):
            park_daemon(d)
    for mdir in (
        "private/var/mobile/Library/FairPlay",
        "private/var/mobile/Library/Logs",
        "private/var/mobile/Library/Caches/com.apple.adid",
        "private/var/mobile/Library/Caches/com.apple.akd",
        "private/var/mobile/Media/iTunes_Control/iTunes",
    ):
        os.makedirs(S(mdir), exist_ok=True)
        own[mdir] = [501, 501, 0o755, stat.S_IFDIR]
    appleid_dir = os.path.join(devdir, "appleid")
    if os.environ.get("NO_APPLEID") != "1" and os.path.isdir(appleid_dir):
        print("[appleid] Installing native Apple ID (Anisette + GrandSlam 2FA) stack ...")
        copy_tree_from_dir(appleid_dir)
    json.dump(own, open(a.owners, "w"))
    for w in warn:
        print("WARNING:", w)
    print(f"DONE: staged native iPad 6.1.3 rootfs for {prof.model} ({prof.board_cap}) at {a.stage}")


if __name__ == "__main__":
    main()
