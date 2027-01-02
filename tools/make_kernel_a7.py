#!/usr/bin/env python3
# Sundance-XL — Parameterized A7 kernel builder (stage1, stage2, stage3).
# Copyright (C) 2026  KiwiOnGit, RosemaryDude, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Build patched stage1/stage2/stage3 raw kernels for any A7 target (n51, j71, j85, j85m).

Unlike the iPhone 5s-only make_n51.py / make_nosep.py, this resolves IOMFB sMethods[8],
the vsync cave target, and the AppleSEPKeyStore cave/jump/real-entry dynamically from the
ported delta JSON (including split caves like j85's 0x136e8c0), then validates every
branch target and emulates stage3's AppleSEPKeyStore externalMethod + 0x100 door with Unicorn.

usage: make_kernel_a7.py <kernel_group: n51|j71|j85|j85m> [--no-stage3]
"""
import argparse
import ast
import importlib.util
import json
import os
import re
import struct
import sys

PAGE16 = {
    "ustk_hook", "mmap_len_hook", "mmap_phase_check", "mmap_fixed_addr_4k",
    "mmap_fourk_hook", "mprotect_hook", "load_machfile_resid", "hdr_cs_valid_nop",
}
CORE = {"kernel", "driver.AppleMobileFileIntegrity", "security.sandbox", "kec.pthread", "?"}

# Core kernel VAs are byte-identical across n51, j71, j85, j85m (verified in Phase 1).
CORE_FIXES = [
    (0xfffffff0070cb73c, 0x1297ffe1, 0x129dffe1, "commpage pmap_enter -> 0xffff1000"),
    (0xfffffff0070cb750, 0x1297ffe1, 0x129dffe1, "commpage pmap_find_phys -> 0xffff1000"),
]
COMMON_SHIFT_FIXES = (0xfffffff0074b3d64, 0xfffffff0074b5348)
COMMPAGE_MIRROR_RANGES = (
    (0xfffffff0070cba7c, 0xfffffff0070cba80),
    (0xfffffff0074fcab8, 0xfffffff0074fcaec),
)
SYSENT_366_SLOT = (0xfffffff007068830, 0xfffffff0073bbb68, 0xfffffff0073bca54, "sysent[366] -> plain ENOSYS stub")

# n69 (SE) reference VAs inside the ported IOMFB / AKS patches (resolved dynamically for target!).
N69_IOMFB_SMETHOD8_VA = 0xfffffff006ea86e0
N69_IOMFB_VSYNC_CAVE_VA = 0xfffffff006e529c0
N69_AKS_EXTMETHOD_VA = 0xfffffff006b03fac
N69_AKS_JUMP_VA = 0xfffffff006e53390


def adrp(rd, pc, t):
    d = ((t & ~0xfff) - (pc & ~0xfff)) >> 12
    return 0x90000000 | (d & 3) << 29 | (d >> 2 & 0x7ffff) << 5 | rd


def br(frm, to):
    dd = (to - frm) // 4
    assert -(1 << 25) <= dd < (1 << 25), f"branch out of range: {frm:#x} -> {to:#x}"
    return 0x14000000 | (dd & 0x3ffffff)


def decode_b(w, pc):
    assert (w & 0xfc000000) == 0x14000000, f"not unconditional b at {pc:#x}: {w:#x}"
    imm = w & 0x3ffffff
    if imm & (1 << 25):
        imm -= (1 << 26)
    return pc + imm * 4


def map_va_via_rep(rep, src_va):
    for r in rep:
        if r["ok"] and r["src"] <= src_va < r["src"] + r["n"]:
            return r["dst"] + (src_va - r["src"])
    raise RuntimeError(f"could not map n69 VA {src_va:#x} through verified delta JSON")


def find_zero_cave(buf, seg_fo, seg_fs, need, prefer_fo=None):
    """Find an aligned zero run >= need+0x40 inside [seg_fo, seg_fo+seg_fs)."""
    end = seg_fo + seg_fs
    best = None
    i = seg_fo
    pat = b"\0" * (need + 0x20)
    while i < end:
        j = buf.find(pat, i, end)
        if j < 0:
            break
        a = (j + 0x1f) & ~0xf
        if a + need <= end and not any(buf[a:a + need]):
            if prefer_fo is None:
                return a
            if best is None or abs(a - prefer_fo) < abs(best - prefer_fo):
                best = a
        i = j + 0x40
    return best


def verify_aks_emulation(b, f, C, N, J, E, R0, blob_len):
    from unicorn import Uc, UC_ARCH_ARM64, UC_HOOK_CODE, UC_MODE_ARM
    from unicorn.arm64_const import (
        UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP,
        UC_ARM64_REG_W0, UC_ARM64_REG_W1, UC_ARM64_REG_X0,
        UC_ARM64_REG_X1, UC_ARM64_REG_X2,
    )

    pages = sorted({C & ~0xfff, (C + blob_len - 1) & ~0xfff, N & ~0xfff, (N + 11) & ~0xfff, J & ~0xfff, E & ~0xfff})

    def run(sel, nout, sout):
        u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        for a in pages:
            u.mem_map(a, 0x1000)
            u.mem_write(a, bytes(b[f(a):f(a) + 0x1000]))
        u.mem_map(0x10000, 0x4000)
        A, O, D, R = 0x10000, 0x11000, 0x12000, 0x13000
        u.mem_write(R, b"\xc0\x03\x5f\xd6")
        u.mem_write(A + 0x48, struct.pack("<QI", O if nout else 0, nout))
        u.mem_write(A + 0x58, struct.pack("<QI", D if sout else 0, sout))
        u.reg_write(UC_ARM64_REG_X1, sel)
        u.reg_write(UC_ARM64_REG_X2, A)
        u.reg_write(UC_ARM64_REG_LR, R)
        u.reg_write(UC_ARM64_REG_SP, 0x13f00)
        u.emu_start(E, R, count=2000)
        assert u.reg_read(UC_ARM64_REG_PC) == R, f"sel {sel} escaped caves at {u.reg_read(UC_ARM64_REG_PC):#x}"
        return u.reg_read(UC_ARM64_REG_W0)

    for sel in range(64):
        run(sel, 1, 0)
        run(sel, 0, 16)

    for sel in list(range(64)) + [0x100 + i for i in range(64)]:
        u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        seen = []
        for a in pages:
            u.mem_map(a, 0x1000)
            u.mem_write(a, bytes(b[f(a):f(a) + 0x1000]))
        u.mem_map(0x10000, 0x4000)
        u.reg_write(UC_ARM64_REG_X0, 0x1234)
        u.reg_write(UC_ARM64_REG_X1, sel)
        u.reg_write(UC_ARM64_REG_X2, 0x10000)
        u.reg_write(UC_ARM64_REG_LR, 0x13000)
        u.reg_write(UC_ARM64_REG_SP, 0x13f00)
        u.mem_write(0x13000, b"\xc0\x03\x5f\xd6")

        def hook(uc, ad, sz, _):
            if ad == R0:
                seen.append((uc.reg_read(UC_ARM64_REG_X0), uc.reg_read(UC_ARM64_REG_W1), uc.reg_read(UC_ARM64_REG_X2)))
                uc.emu_stop()

        u.hook_add(UC_HOOK_CODE, hook)
        u.emu_start(E, 0x13000, count=2000)
        expect = [(0x1234, sel & 0xff, 0x10000)] if (sel & 0x100) else []
        assert seen == expect, f"AKS door mismatch for {sel:#x}: got {seen}, want {expect}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("group", help="kernel group (n51, j71, j85, j85m)")
    ap.add_argument("--no-stage3", action="store_true")
    a = ap.parse_args()
    g = a.group

    sp = importlib.util.spec_from_file_location("p", "third_party/Skeuse/tools/port_kernel_n71.py")
    p = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(p)

    T = open(f"work/raw/{g}.raw", "rb").read()
    segs = p.segments(T)
    v2f = lambda v: next(v - vm + fo for _, vm, _, fo, fs in segs if fs and vm <= v < vm + fs)
    f2v = lambda o: next(o - fo + vm for _, vm, _, fo, fs in segs if fs and fo <= o < fo + fs)

    rep = json.load(open(f"work/v2/{g}.delta.json"))
    runs = p.runs(open(f"work/v2/{g}.delta", "rb").read())
    assert len(rep) == len(runs), f"rep ({len(rep)}) != runs ({len(runs)})"

    s_exec = T.find(b"\0executable_path=\0") + 1
    assert s_exec == 0x464e4, f"unexpected executable_path= offset {s_exec:#x}"

    # Verify core fixes exist verbatim in target kernel (fails loudly if a future kernel differs)
    for va, old, _, desc in CORE_FIXES:
        got = struct.unpack_from("<I", T, v2f(va))[0]
        assert got == old, f"{g}: {desc}: expected {old:#x} at {va:#x}, got {got:#x}"

    iomfb_slot_dst = map_va_via_rep(rep, N69_IOMFB_SMETHOD8_VA)
    iomfb_vsync_dst = map_va_via_rep(rep, N69_IOMFB_VSYNC_CAVE_VA)
    print(f"{g}: dynamic IOMFB sMethods[8]={iomfb_slot_dst:#x} -> vsync cave={iomfb_vsync_dst:#x}")

    for stage in (1, 2):
        b = bytearray(T)
        used = skipped = 0
        for r, (o, x) in zip(rep, runs):
            why = None if r["ok"] else "unverified"
            if r["name"] in PAGE16:
                why = "16K workaround"
            if stage == 1 and r["kext"] not in CORE:
                why = "later stage"
            if why:
                skipped += 1
                if stage == 2:
                    print(f"  skip {r['src']:#x} {r['kext']} {r['name']}: {why}")
                continue
            b[o:o + len(x)] = x
            used += 1

        # Core 4K commpage fixes (0xffff1000 instead of 0xffff4000)
        for va, old, new, desc in CORE_FIXES:
            f = v2f(va)
            assert struct.unpack_from("<I", T, f)[0] == old, desc
            struct.pack_into("<I", b, f, new)

        # __common page shift (+0x4000 from n69 -> A7 core kernel)
        for v in COMMON_SHIFT_FIXES:
            old = adrp(8, v, 0xfffffff0075b3000)
            new = adrp(8, v, 0xfffffff0075b6000)
            got = struct.unpack_from("<I", b, v2f(v))[0]
            assert got == old, f"{g}: __common adrp at {v:#x}: got {got:#x}, want {old:#x}"
            struct.pack_into("<I", b, v2f(v), new)

        # Restore stock arm64 commpage mirror (SE-only; causes zone_array mutex panic on A7)
        for lo, hi in COMMPAGE_MIRROR_RANGES:
            b[v2f(lo):v2f(hi)] = T[v2f(lo):v2f(hi)]

        b[s_exec] = 0

        # Fix copied SE data pointers: sysent[366] and IOMFB sMethods[8]
        for v, old, new, desc in (
            SYSENT_366_SLOT,
            (iomfb_slot_dst, N69_IOMFB_VSYNC_CAVE_VA, iomfb_vsync_dst, "IOMFB sMethods[8] slot -> vsync cave"),
        ):
            if b[v2f(v):v2f(v) + 8] == T[v2f(v):v2f(v) + 8]:
                continue  # cluster not in this stage
            got = struct.unpack_from("<Q", b, v2f(v))[0]
            assert got == old, f"{g}: {desc}: got {got:#x}, expected {old:#x}"
            struct.pack_into("<Q", b, v2f(v), new)

        # A7 iPads ship /usr/sbin/fairplayd.P102 instead of iPhone's fairplayd.N41.
        # Repoint the aes_bb8 gate's first `adr x1` to "/usr/sbin/fairplayd.P102\0"
        # placed in the cave's 44-byte trailing zero slot (str_fo + 0x2c).
        if g != "n51" and stage == 2:
            fp_old = b"/usr/sbin/fairplayd.N41\0"
            fp_new = b"/usr/sbin/fairplayd.P102\0"
            fp_fo = b.find(fp_old)
            if fp_fo >= 0:
                new_fo = fp_fo + 0x2c
                adr_fo = fp_fo - 0x34
                assert not any(b[new_fo:new_fo + len(fp_new)]), f"{g}: fairplayd.P102 slot not zero at {new_fo:#x}"
                orig_adr = struct.unpack_from("<I", b, adr_fo)[0]
                assert (orig_adr & 0x9f00001f) == 0x10000001, f"{g}: expected adr x1 at {adr_fo:#x}, got {orig_adr:#x}"
                delta = (f2v(new_fo) - f2v(adr_fo))
                new_adr = 0x10000001 | ((delta & 3) << 29) | (((delta >> 2) & 0x7ffff) << 5)
                b[new_fo:new_fo + len(fp_new)] = fp_new
                struct.pack_into("<I", b, adr_fo, new_adr)
                print(f"  aes_bb8 fairplayd gate: {fp_old[:-1].decode()} -> {fp_new[:-1].decode()} (@ {f2v(new_fo):#x})")

        open(f"work/v2/{g}.stage{stage}.raw", "wb").write(b)
        nchg = sum(b[i:i + 4] != T[i:i + 4] for i in range(0, len(T), 4))
        print(f"{g} stage{stage}: {used} clusters + 5 fixes - commpage mirror, {skipped} skipped, {nchg} words changed")

        bad = 0
        for sn, vm, _, fo, fs in segs:
            if "TEXT_EXEC" not in sn:
                continue
            for i in range(0, fs, 4):
                if b[fo + i:fo + i + 4] != T[fo + i:fo + i + 4]:
                    w = struct.unpack_from("<I", b, fo + i)[0]
                    if w & 0x7c000000 == 0x14000000:
                        t = p.pcrel(w, vm + i)
                        try:
                            tf = v2f(t)
                            ok = any("TEXT_EXEC" in q[0] and q[3] <= tf < q[3] + q[4] for q in segs) and b[tf:tf + 4] != b"\0\0\0\0"
                        except StopIteration:
                            ok = False
                        if not ok:
                            bad += 1
                            print(f"  BAD branch {vm + i:#x} -> {t:#x}")
        print(f"  branch targets: {'all valid' if not bad else str(bad) + ' INVALID'}")
        if bad:
            sys.exit(1)

    if a.no_stage3:
        return

    # stage3 = stage2 + SEP-less AppleKeyStore stub + 0x100 pass-through door
    b = bytearray(open(f"work/v2/{g}.stage2.raw", "rb").read())
    src = open("third_party/Skeuse/tools/patch_kernelcache_p28.py").read()
    cave = ast.literal_eval(re.search(r"^P27_CAVE = (\[.*?^\])", src, re.S | re.M).group(1))
    blob = struct.pack(f"<{len(cave)}I", *cave)
    assert len(blob) <= 0x90

    E = map_va_via_rep(rep, N69_AKS_EXTMETHOD_VA)
    J = map_va_via_rep(rep, N69_AKS_JUMP_VA)
    jw = struct.unpack_from("<I", b, v2f(J))[0]
    R0 = decode_b(jw, J)
    # Prefer the exact same relative cave offset as n51 (+0x240 from cave base = 0x6e68b00), else any zero gap in __PLK_TEXT_EXEC.
    plk = next(s for s in segs if s[0] == "__PLK_TEXT_EXEC")
    prefer_va = map_va_via_rep(rep, 0xfffffff006e52b00)
    if not any(b[v2f(prefer_va):v2f(prefer_va) + 0x9c]):
        C = prefer_va
        N = C + 0x90
    else:
        cfo = find_zero_cave(b, plk[3], plk[4], 0x9c, prefer_fo=v2f(J))
        assert cfo is not None, f"{g}: no free cave space for AKS P27_CAVE + door"
        C = f2v(cfo)
        N = C + 0x90
    assert not any(b[v2f(C):v2f(C) + len(blob)]) and not any(b[v2f(N):v2f(N) + 12])
    b[v2f(C):v2f(C) + len(blob)] = blob
    door = struct.pack("<3I", 0x36400001 | (((C - N) // 4 & 0x3fff) << 5), 0x12001c21, br(N + 8, R0))
    b[v2f(N):v2f(N) + 12] = door
    struct.pack_into("<I", b, v2f(J), br(J, N))
    open(f"work/v2/{g}.stage3.raw", "wb").write(b)

    o2 = open(f"work/v2/{g}.stage2.raw", "rb").read()
    diff = [i for i in range(0, len(b), 4) if b[i:i + 4] != o2[i:i + 4]]
    allowed = set(range(v2f(C), v2f(C) + len(blob), 4)) | {v2f(J)} | set(range(v2f(N), v2f(N) + 12, 4))
    assert set(diff) <= allowed, f"{g}: stage3 modified bytes outside AKS stub!"
    print(f"{g} stage3: AKS E={E:#x} J={J:#x} R0={R0:#x} C={C:#x} N={N:#x} ({len(diff)} words changed)")
    verify_aks_emulation(b, v2f, C, N, J, E, R0, len(blob))
    print(f"{g} stage3: Unicorn verified selectors 0..63 & 0x100..0x13f OK")


if __name__ == "__main__":
    main()
