#!/usr/bin/env python3
# Sundance-XL - Legacy iOS on A7 iPads.
# Adapted from Skeuse tools/build_jb_bootstrap.py
# Copyright (C) 2026  KiwiOnGit, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Build the Cydia + dpkg + apt7 + base CLI jailbreak bootstrap for A7 iPad iOS 6.1.3.

Linux-native port of Skeuse's build_jb_bootstrap.py:
  - Auto-downloads & MD5-verifies pinned Telesphoreo debs from device/ipad/jb_packages.json.
  - Thins fat arm64+32-bit binaries (Cydia, cydo, cydia postinst) using Theos lipo and
    re-signs ad-hoc with ldid while preserving original entitlements.
  - Preserves pre-installed files in --stage (so working OpenSSH, bash, tar, coreutils,
    PAM, readline, ncurses, etc. from port_rootfs_ipad.py are never clobbered).
  - Patches usr/libexec/cydia/firmware.sh so `uname -p == unknown` on iPad maps to `arm`.
  - Copies Library/LaunchDaemons/*.plist -> System/Library/LaunchDaemons/ (iOS 6 launchd).
  - Optional --merge-image DIR appends root.tar/data.tar directly into an existing flash
    image directory (never overwriting existing files) and rewrites manifest.txt.
"""
import argparse
import glob
import hashlib
import io
import json
import lzma
import os
import plistlib
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_MANIFEST = os.path.join(ROOT, "device/ipad/jb_packages.json")
DEFAULT_DEBS = os.path.join(ROOT, "work/jb/debs")
SCRIPTS = ("preinst", "postinst", "extrainst_", "prerm", "postrm", "md5sums", "conffiles", "triggers")
GID = {"root": 0, "wheel": 0, "daemon": 1, "sys": 3, "staff": 20, "admin": 80, "mobile": 501}
KEEP_APPLE = {
    "sbin/fsck", "sbin/fsck_hfs", "sbin/fstyp", "sbin/fstyp_hfs",
    "sbin/mount", "sbin/mount_hfs", "sbin/newfs_hfs", "usr/sbin/nvram",
}
NEW_VAR = ("lib/apt", "lib/dpkg", "lib/cydia", "lib/misc", "cache/apt", "cache/findutils", "log/apt")
CYDIA_SOURCES = (
    b"deb http://apt.saurik.com/ ios/793.00 main\n"
    b"deb http://apt.thebigboss.org/repofiles/cydia/ stable main\n"
)


def toolchain_bin():
    theos = os.environ.get("THEOS", os.path.join(ROOT, "third_party/theos"))
    bin_dir = os.path.join(theos, "toolchain/linux/iphone/bin")
    return os.path.join(bin_dir, "lipo"), os.path.join(bin_dir, "ldid")


def ensure_debs(manifest_path, debs_dir):
    man = json.load(open(manifest_path))
    base_url = man["base_url"]
    os.makedirs(debs_dir, exist_ok=True)
    paths = []
    for pkg in man["packages"]:
        fname = os.path.basename(pkg["filename"]).replace(":", "_")
        out = os.path.join(debs_dir, fname)
        if not os.path.isfile(out):
            url = base_url + pkg["filename"]
            print(f"  downloading {pkg['package']} {pkg['version']} ...")
            blob = urllib.request.urlopen(url, timeout=60).read()
            md5 = hashlib.md5(blob).hexdigest()
            if md5 != pkg["md5"]:
                raise SystemExit(f"MD5 mismatch for {pkg['package']}: got {md5}, expected {pkg['md5']}")
            with open(out, "wb") as f:
                f.write(blob)
        else:
            md5 = hashlib.md5(open(out, "rb").read()).hexdigest()
            if md5 != pkg["md5"]:
                raise SystemExit(f"cached deb MD5 mismatch for {out}: got {md5}, expected {pkg['md5']}")
        paths.append(out)
    return paths


def ar_members(path):
    b = open(path, "rb").read()
    assert b[:8] == b"!<arch>\n", path
    off, members = 8, {}
    while off < len(b):
        hdr = b[off:off + 60]
        name = hdr[:16].decode().strip().rstrip("/")
        size = int(hdr[48:58])
        members[name] = b[off + 60:off + 60 + size]
        off += 60 + size + (size & 1)
    return members


def open_tar_blob(name, data):
    if name.endswith(".lzma"):
        data, mode = lzma.decompress(data, format=lzma.FORMAT_ALONE), "r:"
    elif name.endswith(".xz"):
        data, mode = lzma.decompress(data), "r:"
    else:
        mode = "r:*"
    return tarfile.open(fileobj=io.BytesIO(data), mode=mode)


def norm_path(name):
    if name.startswith("./"):
        name = name[2:]
    else:
        name = name.lstrip("/")
    name = name.rstrip("/")
    assert ".." not in name.split("/"), name
    return name


def numeric_owner(ti):
    ti.uid = 0 if ti.uid not in (0, 501) else ti.uid
    ti.gid = GID.get(ti.gname, ti.gid if ti.gid in GID.values() else 0)
    ti.uname = ti.gname = ""
    return ti


def thin32(data, lipo, ldid):
    """iOS 10 arm64 kernel selects the arm64 slice of fat binaries if present (Cydia 1.1.30, cydo,
    cydia postinst). Keep only the 32-bit slice and re-sign with ldid, preserving entitlements."""
    if len(data) < 8 or data[:4] not in (b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):
        return data
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "bin")
        open(src, "wb").write(data)
        r = subprocess.run([lipo, "-archs", src], capture_output=True, text=True)
        archs = r.stdout.split()
        if "arm64" not in archs:
            return data
        keep = next((a for a in ("armv7s", "armv7", "armv6") if a in archs), None)
        if not keep:
            return data
        thinned = src + ".thin"
        subprocess.run([lipo, "-thin", keep, src, "-output", thinned], check=True)
        ent = subprocess.run([ldid, "-e", thinned], capture_output=True).stdout
        if ent.strip():
            ent_p = os.path.join(td, "ent.plist")
            open(ent_p, "wb").write(ent)
            subprocess.run([ldid, f"-S{ent_p}", thinned], check=True)
        else:
            subprocess.run([ldid, "-S", thinned], check=True)
        print(f"  thinned arm64 fat binary -> {keep} (ent={len(ent)}B)")
        return open(thinned, "rb").read()


def add_bytes(tf, ti, data=None):
    tf.addfile(ti, io.BytesIO(data) if data is not None else None)


def mkdir(tf, name, mode=0o755, uid=0, gid=0):
    ti = tarfile.TarInfo(name)
    ti.type = tarfile.DIRTYPE
    ti.mode, ti.uid, ti.gid = mode, uid, gid
    ti.mtime = int(time.time())
    add_bytes(tf, ti)


def mkfile(tf, name, data, mode=0o644, uid=0, gid=0):
    ti = tarfile.TarInfo(name)
    ti.size = len(data)
    ti.mode, ti.uid, ti.gid = mode, uid, gid
    ti.mtime = int(time.time())
    add_bytes(tf, ti, data)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_bootstrap(deb_paths, stage_dir, out_dir, global_compat=False):
    lipo, ldid = toolchain_bin()
    if not (os.path.isfile(lipo) and os.path.isfile(ldid)):
        raise SystemExit(f"missing lipo/ldid under Theos toolchain ({lipo}, {ldid})")
    os.makedirs(out_dir, exist_ok=True)
    rt_path = os.path.join(out_dir, "root.tar")
    dt_path = os.path.join(out_dir, "data.tar")
    rt = tarfile.open(rt_path, "w", format=tarfile.PAX_FORMAT)
    dt = tarfile.open(dt_path, "w", format=tarfile.PAX_FORMAT)

    status, made, nfiles, skipped = [], set(), 0, 0
    for deb in deb_paths:
        m = ar_members(deb)
        dk = next(k for k in m if k.startswith("data.tar"))
        ck = next(k for k in m if k.startswith("control.tar"))
        data_tf = open_tar_blob(dk, m[dk])
        ctl_tf = open_tar_blob(ck, m[ck])
        cm = {norm_path(x.name): x for x in ctl_tf.getmembers()}
        control = ctl_tf.extractfile(cm["control"]).read().decode("utf-8", "replace").strip()
        pkg = next(l.split(":", 1)[1].strip() for l in control.splitlines() if l.startswith("Package:"))
        listing = ["/."]
        for ti in data_tf.getmembers():
            n = norm_path(ti.name)
            if not n:
                continue
            listing.append("/" + n)
            if n in KEEP_APPLE or n in ("tmp", "var", "etc"):
                continue
            ti = numeric_owner(ti)
            if n.startswith("var/"):
                vn = n[4:]
                if ti.isdir() and not vn.startswith(NEW_VAR):
                    continue
                if vn == "run/utmp":
                    continue
                stage_p = os.path.join(stage_dir, "private/var", vn)
                if ti.isdir() and (os.path.isdir(stage_p) or vn in made):
                    continue
                if not ti.isdir() and os.path.lexists(stage_p):
                    skipped += 1
                    continue
                if vn in made:
                    continue
                if ti.isdir():
                    made.add(vn)
                ti.name = vn
                dest = dt
            else:
                if n.startswith("etc/"):
                    n = "private/" + n
                stage_p = os.path.join(stage_dir, n)
                if ti.isdir() and (os.path.isdir(stage_p) or n in made):
                    continue
                if not ti.isdir() and os.path.lexists(stage_p):
                    # Preserve pre-installed files from port_rootfs_ipad.py (OpenSSH, bash, coreutils, PAM, etc.)
                    skipped += 1
                    continue
                if n in made:
                    continue
                if ti.isdir():
                    made.add(n)
                ti.name = n
                dest = rt
            blob = data_tf.extractfile(ti).read() if ti.isfile() else None
            if blob is not None:
                blob = thin32(blob, lipo, ldid)
                if n == "usr/libexec/cydia/firmware.sh" and b"cpu=$(uname -p)" in blob and b"iPhone*|iPad*|iPod*" not in blob:
                    blob = blob.replace(
                        b"cpu=$(uname -p)\n",
                        b"cpu=$(uname -p)\nif [[ ${cpu} == unknown ]]; then\n    case $(uname -m) in\n"
                        b"        iPhone*|iPad*|iPod*) cpu=arm ;;\n    esac\nfi\n",
                        1,
                    )
                ti.size = len(blob)
            add_bytes(dest, ti, blob)
            nfiles += 1
            if n.startswith("Library/LaunchDaemons/") and n.endswith(".plist") and blob is not None:
                # Stock iOS 6 launchd only scans /System/Library/LaunchDaemons at boot.
                sys_pl = "System/" + n
                if not os.path.lexists(os.path.join(stage_dir, sys_pl)):
                    mkfile(rt, sys_pl, blob, 0o644)
                    nfiles += 1
        info = f"lib/dpkg/info/{pkg}"
        mkfile(dt, info + ".list", ("\n".join(listing) + "\n").encode())
        for s in SCRIPTS:
            if s in cm:
                sblob = thin32(ctl_tf.extractfile(cm[s]).read(), lipo, ldid)
                mode = 0o755 if s not in ("md5sums", "conffiles", "triggers") else 0o644
                mkfile(dt, f"{info}.{s}", sblob, mode)
        if "\nStatus:" not in control:
            control = control.replace("\nVersion:", "\nStatus: install ok installed\nVersion:", 1)
        status.append(control)

    mkfile(dt, "lib/dpkg/status", ("\n\n".join(status) + "\n\n").encode())
    mkfile(dt, "lib/dpkg/available", b"")
    mkfile(dt, "lib/dpkg/lock", b"", 0o640)
    for d in ("lib/dpkg/updates", "lib/dpkg/triggers", "lib/cydia"):
        mkdir(dt, d)
    for d in ("mobile/Library/Cydia", "mobile/Library/Caches/com.saurik.Cydia"):
        mkdir(dt, d, 0o755, 501, 501)
    # J86AP/J71AP/J85AP set hide-non-default-apps=True; without this flag, SpringBoard hides Cydia,
    # Veteris, and other /Applications/*.app packages whenever IconState.plist is rebuilt.
    sb_prefs = "mobile/Library/Preferences/com.apple.springboard.plist"
    if not os.path.lexists(os.path.join(stage_dir, "private/var", sb_prefs)):
        mkfile(dt, sb_prefs, plistlib.dumps({"SBShowNonDefaultSystemApps": True}, fmt=plistlib.FMT_BINARY), 0o600, 501, 501)
    mkdir(rt, "private/etc/apt/sources.list.d")
    mkfile(rt, "private/etc/apt/sources.list.d/cydia.list", CYDIA_SOURCES)

    # Load /Library/LaunchDaemons (tweaks/daemons installed via Cydia) since stock iOS 6 launchd ignores it.
    cmd = "[ -d /Library/LaunchDaemons ] && /bin/launchctl load /Library/LaunchDaemons; true"
    if global_compat:
        cmd = "/bin/launchctl setenv DYLD_INSERT_LIBRARIES /usr/lib/libSkeuSECompat.dylib; " + cmd
    mkfile(rt, "System/Library/LaunchDaemons/com.sundance.substrate.plist", plistlib.dumps({
        "Label": "com.sundance.substrate",
        "ProgramArguments": ["/bin/sh", "-c", cmd],
        "RunAtLoad": True,
    }))
    rt.close()
    dt.close()
    print(f"Built JB bootstrap: {len(status)} packages, {nfiles} new entries, {skipped} stage overlaps kept")
    for p in (rt_path, dt_path):
        print(f"  {p}: {os.path.getsize(p)} B  sha256={sha256_file(p)[:16]}")
    return rt_path, dt_path


def merge_tar_no_overwrite(base_tar, jb_tar, stage_base, out_tar):
    """Stream base_tar + non-existing entries from jb_tar into out_tar (GNU format)."""
    base_names = set()
    with tarfile.open(out_tar, "w", format=tarfile.GNU_FORMAT) as out:
        with tarfile.open(base_tar, "r:") as bt:
            for m in bt:
                rel = m.name.lstrip("./").rstrip("/")
                base_names.add(rel)
                out.addfile(m, bt.extractfile(m) if m.isreg() else None)
        added = 0
        seen = set()
        with tarfile.open(jb_tar, "r:") as jt:
            for m in jt:
                rel = m.name.lstrip("./").rstrip("/")
                if not rel or ".." in rel.split("/"):
                    raise SystemExit(f"{jb_tar}: unsafe member {m.name!r}")
                if rel in seen or rel in base_names:
                    continue
                here = os.path.join(stage_base, rel)
                if m.isdir() and os.path.isdir(here):
                    continue
                if not m.isdir() and os.path.lexists(here):
                    continue
                seen.add(rel)
                parts = rel.split("/")[:-1]
                for i in range(1, len(parts) + 1):
                    d = "/".join(parts[:i])
                    if d not in seen and d not in base_names and not os.path.isdir(os.path.join(stage_base, d)):
                        seen.add(d)
                        pi = tarfile.TarInfo("./" + d)
                        pi.type, pi.mode, pi.uid, pi.gid, pi.mtime = tarfile.DIRTYPE, 0o755, 0, 0, m.mtime
                        out.addfile(pi)
                        added += 1
                m.name = "./" + rel
                if m.islnk():
                    m.linkname = "./" + m.linkname.lstrip("./")
                out.addfile(m, jt.extractfile(m) if m.isreg() else None)
                added += 1
    return added


def merge_image(image_dir, stage_dir, jb_root, jb_data):
    for name, jb_tar, st_sub in (
        ("root.tar", jb_root, stage_dir),
        ("data.tar", jb_data, os.path.join(stage_dir, "private/var")),
    ):
        src = os.path.join(image_dir, name)
        tmp = src + ".jbpart"
        added = merge_tar_no_overwrite(src, jb_tar, st_sub, tmp)
        os.replace(tmp, src)
        print(f"  merged {added} JB entries into {src}")
    man_path = os.path.join(image_dir, "manifest.txt")
    with open(man_path, "w") as mf:
        for name in ("root.tar", "data.tar"):
            p = os.path.join(image_dir, name)
            with tarfile.open(p) as tf:
                count = sum(1 for _ in tf)
            mf.write(f"{name} entries={count} bytes={os.path.getsize(p)} sha256={sha256_file(p)}\n")
    print(open(man_path).read(), end="")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST)
    ap.add_argument("--debs", default=DEFAULT_DEBS)
    ap.add_argument("--stage", required=True, help="staged iPad rootfs directory")
    ap.add_argument("--out", required=True, help="output directory for root.tar and data.tar")
    ap.add_argument("--merge-image", help="optional work/rootfs/image_<board> dir to merge JB into")
    ap.add_argument("--global-compat", action="store_true",
                    help="inject /usr/lib/libSkeuSECompat.dylib globally via launchctl setenv")
    args = ap.parse_args()
    debs = ensure_debs(args.manifest, args.debs)
    jb_root, jb_data = build_bootstrap(debs, args.stage, args.out, global_compat=args.global_compat)
    if args.merge_image:
        merge_image(args.merge_image, args.stage, jb_root, jb_data)


if __name__ == "__main__":
    main()
