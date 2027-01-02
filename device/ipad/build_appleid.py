#!/usr/bin/env python3
# Sundance-XL — Build native Apple ID (Anisette + GrandSlam 2FA + App Store) stack for A7 iPads.
# Copyright (C) 2026  KiwiOnGit, Sundance-XL contributors
# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the on-device Apple ID components for A7 iPads into OUT:
  - private/etc/ssl/apple_root_ca.der (extracted from ios10_ipad DSC64, SHA-256 verified)
  - usr/lib/libSkeuSEAdidShim.dylib (arm64, LC_DYLD_INFO addend-preserving)
  - usr/lib/libSkeuSEAkd10Shim.dylib (arm64, pinned Apple Root CA + 0600 socket)
  - usr/libexec/skeuse_xpc6launch (armv7s)
  - usr/libexec/skeuse_adid10 (arm64, from iOS 10.2.1 adid)
  - usr/libexec/skeuse_akd10 (arm64, from iOS 10.2.1 akd)
  - usr/libexec/sundance_gsad (arm64, GrandSlam SRP-6a + 2FA helper)
  - Library/MobileSubstrate/DynamicLibraries/SundanceAppleID.{dylib,plist} (armv7s)
  - System/Library/LaunchDaemons/com.sundance.{adid10,akd10,gsad}.plist

usage: build_appleid.py --ios10 <ios10_ipad_dir> --out <out_dir>
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(HERE, "appleid")
THEOS = os.environ.get("THEOS", os.path.join(ROOT, "third_party/theos"))
BIN = os.path.join(THEOS, "toolchain/linux/iphone/bin")
RELINK = os.path.join(ROOT, "third_party/Skeuse/tools/ondevice/macho64_relink.py")
XPC6_SRC = os.path.join(ROOT, "third_party/Skeuse/tools/ondevice/skeuse_xpc6launch.c")

APPLE_ROOT_CA_LEN = 1215
APPLE_ROOT_CA_SHA256 = "b0b1730ecbc7ff4505142c49f1295e6eda6bcaed7e2c68c5be91b5a11001f024"
# Public X.509 header prefix of Apple Root CA (used only to locate it inside ios10_ipad DSC64).
APPLE_ROOT_CA_PREFIX = bytes.fromhex("308204bb308203a3a003020102020102300d06092a864886f70d010105050030")


def find_sdk() -> str:
    sdks = sorted(glob.glob(os.path.join(THEOS, "sdks/iPhoneOS*.sdk")))
    if not sdks:
        raise SystemExit(f"No iPhoneOS*.sdk found under {THEOS}/sdks")
    return sdks[-1]


def write_tbd(path: str, install_name: str, syms: list[str]) -> None:
    with open(path, "w") as f:
        f.write(
            "--- !tapi-tbd\n"
            "tbd-version: 4\n"
            "targets: [ arm64-ios ]\n"
            f"install-name: {install_name}\n"
            "exports:\n"
            "  - targets: [ arm64-ios ]\n"
            f"    symbols: [ {', '.join(syms)} ]\n"
            "...\n"
        )


def gen_arm64_tbds(obj_path: str, tmp: str, tag: str) -> list[str]:
    out = subprocess.check_output([os.path.join(BIN, "nm"), "-u", obj_path], text=True)
    syms = sorted({l.strip() for l in out.splitlines() if l.strip()})
    groups = {
        "cf": [s for s in syms if s.startswith(("_CF", "_kCF", "___CF"))],
        "cc": [s for s in syms if s.startswith("_CC_")],
        "sec": [s for s in syms if s.startswith(("_Sec", "_kSec"))],
        "io": [s for s in syms if s.startswith(("_IO", "_kIO"))],
    }
    used = set().union(*groups.values())
    other = [s for s in syms if s not in used]
    if "dyld_stub_binder" not in other:
        other.append("dyld_stub_binder")
    tbds = []
    t_sys = os.path.join(tmp, f"{tag}_sys.tbd")
    write_tbd(t_sys, "/usr/lib/libSystem.B.dylib", other)
    tbds.append(t_sys)
    mapping = [
        ("cf", "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"),
        ("cc", "/usr/lib/libSystem.B.dylib"),
        ("sec", "/System/Library/Frameworks/Security.framework/Security"),
        ("io", "/System/Library/Frameworks/IOKit.framework/Versions/A/IOKit"),
    ]
    for k, inst in mapping:
        if groups[k]:
            p = os.path.join(tmp, f"{tag}_{k}.tbd")
            write_tbd(p, inst, groups[k])
            tbds.append(p)
    return tbds


def extract_apple_root_ca(ios10_dir: str, out_der: str) -> None:
    dsc = os.path.join(ios10_dir, "System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64")
    if not os.path.isfile(dsc):
        raise SystemExit(f"Missing {dsc}")
    with open(dsc, "rb") as f:
        data = f.read()
    pos = 0
    while True:
        idx = data.find(APPLE_ROOT_CA_PREFIX, pos)
        if idx < 0:
            break
        cand = data[idx:idx + APPLE_ROOT_CA_LEN]
        if hashlib.sha256(cand).hexdigest() == APPLE_ROOT_CA_SHA256:
            os.makedirs(os.path.dirname(out_der), exist_ok=True)
            with open(out_der, "wb") as out:
                out.write(cand)
            os.chmod(out_der, 0o644)
            print(f"  extracted apple_root_ca.der ({len(cand)}B, sha256 ok)")
            return
        pos = idx + 1
    raise SystemExit("Apple Root CA DER not found in ios10_ipad dyld_shared_cache_arm64")


def extract_entitlements(bin_path: str, ent_path: str) -> None:
    res = subprocess.run([os.path.join(BIN, "ldid"), "-e", bin_path], capture_output=True, text=True, check=True)
    text = res.stdout.strip()
    if "<key>Label</key>" in text and "<key>Program</key>" in text:
        # iOS 10.2.1 adid embeds its LaunchDaemon plist in the entitlements slot; keep only real entitlements.
        with open(ent_path, "w") as f:
            f.write(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                '<plist version="1.0"><dict>\n'
                '<key>com.apple.security.system-container</key><true/>\n'
                '</dict></plist>\n'
            )
    else:
        with open(ent_path, "w") as f:
            f.write(res.stdout)


def write_plist(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        plistlib.dump(obj, f, fmt=plistlib.FMT_XML)
    os.chmod(path, 0o644)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ios10", required=True, help="extracted iOS 10.2.1 iPad rootfs dir")
    ap.add_argument("--out", required=True, help="output staging directory")
    a = ap.parse_args()

    sdk = find_sdk()
    clang = os.path.join(BIN, "clang")
    ld = os.path.join(BIN, "ld")
    ldid = os.path.join(BIN, "ldid")

    for sub in ("private/etc/ssl", "usr/lib", "usr/libexec",
                "Library/MobileSubstrate/DynamicLibraries",
                "System/Library/LaunchDaemons"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)

    print("[appleid] Extracting Apple Root CA & building Sundance-XL Apple ID stack ...")
    extract_apple_root_ca(a.ios10, os.path.join(a.out, "private/etc/ssl/apple_root_ca.der"))

    with tempfile.TemporaryDirectory(prefix="sundance-appleid-") as tmp:
        # 1. arm64 libSkeuSEAdidShim.dylib
        o = os.path.join(tmp, "adid_shim.o")
        subprocess.run([clang, "-target", "arm64-apple-ios10.0", "-isysroot", sdk, "-O1",
                        "-fno-stack-protector", "-w", "-c", os.path.join(SRC, "adid_shim.c"), "-o", o], check=True)
        tbds = gen_arm64_tbds(o, tmp, "adid")
        out_adid_shim = os.path.join(a.out, "usr/lib/libSkeuSEAdidShim.dylib")
        subprocess.run([ld, "-arch", "arm64", "-platform_version", "ios", "10.0", "10.0", "-dylib",
                        "-not_for_dyld_shared_cache", "-no_warn_inits",
                        "-install_name", "/usr/lib/libSkeuSEAdidShim.dylib",
                        "-compatibility_version", "1.0.0", "-current_version", "1.0.0",
                        "-bind_at_load", "-o", out_adid_shim, o, *tbds], check=True)
        subprocess.run([ldid, "-S", out_adid_shim], check=True)

        # 2. arm64 libSkeuSEAkd10Shim.dylib
        o = os.path.join(tmp, "akd_shim.o")
        subprocess.run([clang, "-target", "arm64-apple-ios10.0", "-isysroot", sdk, "-O1",
                        "-fno-stack-protector", "-w", "-I", SRC, "-c", os.path.join(SRC, "akd_shim.c"), "-o", o], check=True)
        tbds = gen_arm64_tbds(o, tmp, "akd")
        out_akd_shim = os.path.join(a.out, "usr/lib/libSkeuSEAkd10Shim.dylib")
        subprocess.run([ld, "-arch", "arm64", "-platform_version", "ios", "10.0", "10.0", "-dylib",
                        "-not_for_dyld_shared_cache", "-no_warn_inits",
                        "-install_name", "/usr/lib/libSkeuSEAkd10Shim.dylib",
                        "-compatibility_version", "1.0.0", "-current_version", "1.0.0",
                        "-bind_at_load", "-o", out_akd_shim, o, *tbds], check=True)
        subprocess.run([ldid, "-S", out_akd_shim], check=True)

        # 3. arm64 sundance_gsad (run via /usr/libexec/skeuse_xpc6launch)
        o = os.path.join(tmp, "gsad.o")
        subprocess.run([clang, "-target", "arm64-apple-ios10.0", "-isysroot", sdk, "-O1",
                        "-fblocks", "-fno-stack-protector", "-w", "-I", SRC,
                        "-c", os.path.join(SRC, "sundance_gsad.c"), "-o", o], check=True)
        tbds = gen_arm64_tbds(o, tmp, "gsad")
        out_gsad = os.path.join(a.out, "usr/libexec/sundance_gsad")
        subprocess.run([ld, "-arch", "arm64", "-platform_version", "ios", "10.0", "10.0",
                        "-bind_at_load", "-e", "_main", "-o", out_gsad, o, *tbds], check=True)
        subprocess.run([sys.executable, "-I", RELINK, out_gsad], check=True)
        gsad_ent = os.path.join(tmp, "gsad.ent")
        with open(gsad_ent, "w") as f:
            f.write(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                '<plist version="1.0"><dict>\n'
                '<key>com.apple.authkit.client.internal</key><true/>\n'
                '<key>adi-client</key><string>572356293</string>\n'
                '</dict></plist>\n'
            )
        subprocess.run([ldid, f"-S{gsad_ent}", out_gsad], check=True)

        # 4. armv7s skeuse_xpc6launch
        o = os.path.join(tmp, "xpc6.o")
        out_xpc6 = os.path.join(a.out, "usr/libexec/skeuse_xpc6launch")
        subprocess.run([clang, "-target", "armv7s-apple-ios6.0", "-isysroot", sdk, "-O1", "-marm",
                        "-w", "-fno-builtin", "-fno-stack-protector", "-D_FORTIFY_SOURCE=0",
                        "-c", XPC6_SRC, "-o", o], check=True)
        subprocess.run([ld, "-arch", "armv7s", "-ios_version_min", "6.0", "-bind_at_load",
                        "-syslibroot", sdk, "-e", "_main", "-o", out_xpc6, o, "-lSystem"], check=True)
        subprocess.run([ldid, "-S", out_xpc6], check=True)

        # 5. Stage iOS 10.2.1 adid + akd (relinked to dyld64 + shims)
        for src_rel, dst_name, shim_name in (
            ("usr/libexec/adid", "skeuse_adid10", "/usr/lib/libSkeuSEAdidShim.dylib"),
            ("System/Library/PrivateFrameworks/AuthKit.framework/akd", "skeuse_akd10", "/usr/lib/libSkeuSEAkd10Shim.dylib"),
        ):
            src_bin = os.path.join(a.ios10, src_rel)
            if not os.path.isfile(src_bin):
                raise SystemExit(f"Missing {src_bin}")
            dst_bin = os.path.join(a.out, "usr/libexec", dst_name)
            shutil.copyfile(src_bin, dst_bin)
            os.chmod(dst_bin, 0o755)
            ent_p = os.path.join(tmp, f"{dst_name}.ent")
            extract_entitlements(src_bin, ent_p)
            subprocess.run([sys.executable, "-I", RELINK, dst_bin, shim_name], check=True)
            subprocess.run([ldid, f"-S{ent_p}", dst_bin], check=True)

        # 6. armv7s SundanceAppleID.dylib + filter plist
        out_tweak = os.path.join(a.out, "Library/MobileSubstrate/DynamicLibraries/SundanceAppleID.dylib")
        subprocess.run([clang, "-target", "armv7s-apple-ios6.0", "-isysroot", sdk, "-O1", "-marm",
                        "-fblocks", "-fno-stack-protector", "-w", "-dynamiclib",
                        "-install_name", "/Library/MobileSubstrate/DynamicLibraries/SundanceAppleID.dylib",
                        "-o", out_tweak, os.path.join(SRC, "sundance_appleid.c"),
                        "-framework", "CoreFoundation"], check=True)
        subprocess.run([ldid, "-S", out_tweak], check=True)
        shutil.copyfile(os.path.join(SRC, "SundanceAppleID.plist"),
                        os.path.join(a.out, "Library/MobileSubstrate/DynamicLibraries/SundanceAppleID.plist"))

    # 7. LaunchDaemons (all run as mobile:501 under skeuse_xpc6launch)
    ld_dir = os.path.join(a.out, "System/Library/LaunchDaemons")
    write_plist(os.path.join(ld_dir, "com.sundance.adid10.plist"), {
        "Label": "com.sundance.adid10",
        "ProgramArguments": ["/usr/libexec/skeuse_xpc6launch", "/usr/libexec/skeuse_adid10"],
        "MachServices": {"com.apple.adid": True},
        "UserName": "mobile",
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 5,
        "StandardErrorPath": "/private/var/mobile/Library/Logs/sundance_adid10.log",
    })
    write_plist(os.path.join(ld_dir, "com.sundance.akd10.plist"), {
        "Label": "com.sundance.akd10",
        "ProgramArguments": ["/usr/libexec/skeuse_xpc6launch", "/usr/libexec/skeuse_akd10"],
        "MachServices": {"com.apple.ak.anisette.xpc": True, "com.apple.ak.auth.xpc": True},
        "UserName": "mobile",
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 5,
        "StandardErrorPath": "/private/var/mobile/Library/Logs/sundance_akd10.log",
    })
    write_plist(os.path.join(ld_dir, "com.sundance.gsad.plist"), {
        "Label": "com.sundance.gsad",
        "ProgramArguments": ["/usr/libexec/skeuse_xpc6launch", "/usr/libexec/sundance_gsad"],
        "UserName": "mobile",
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 5,
        "StandardErrorPath": "/private/var/mobile/Library/Logs/sundance_gsad.log",
    })
    print(f"[appleid] Ready at {a.out}")


if __name__ == "__main__":
    main()
