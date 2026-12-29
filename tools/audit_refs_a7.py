#!/usr/bin/env python3
# Sundance-XL — Parameterized reference auditor for ported A7 kernels.
# Copyright (C) 2026  KiwiOnGit, RosemaryDude, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Audit every pointer, branch, and cave reference introduced in a ported A7 kernel.

usage: audit_refs_a7.py TARGET_RAW DELTA_JSON PATCHED_RAW
"""
import importlib.util
import json
import os
import struct
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sp = importlib.util.spec_from_file_location("p", os.path.join(ROOT, "third_party/Skeuse/tools/port_kernel_n71.py"))
p = importlib.util.module_from_spec(sp)
sp.loader.exec_module(p)


def v2f(S, v):
    return next((v - vm + fo for _, vm, _, fo, fs in S if fs and vm <= v < vm + fs), None)


def seg(S, v):
    return next((n for n, vm, vs, fo, fs in S if vm <= v < vm + vs), "NONE")


def shape(w):
    if w & 0x7c000000 == 0x14000000:
        return w & 0xfc000000
    if w & 0x1f000000 == 0x10000000:
        return w & 0x9f00001f
    if w & 0xff000000 in (0x91000000, 0xf9000000, 0xb9000000, 0x39000000):
        return w & 0xffc003ff
    return w


def target(w, pc):
    if w & 0x7c000000 == 0x14000000:
        i = w & 0x3ffffff
        i -= (i >> 25) << 26
        return "b/bl", pc + 4 * i
    if w & 0xff000010 == 0x54000000 or w & 0x7e000000 == 0x34000000:
        i = (w >> 5) & 0x7ffff
        i -= (i >> 18) << 19
        return "b.cond", pc + 4 * i
    if w & 0x7e000000 == 0x36000000:
        i = (w >> 5) & 0x3fff
        i -= (i >> 13) << 14
        return "tb", pc + 4 * i


# Reviewed by hand (core kernel is byte-identical across n51, j71, j85, j85m):
# - 7411e08: reads page_shift_user32
# - 74fc2f0: unused commpage cave
# - 74fcad0/74fcae8: commpage mirror, stock bytes intentionally restored
REVIEWED = {0xfffffff007411e08, 0xfffffff0074fc2f0, 0xfffffff0074fcad0, 0xfffffff0074fcae8}


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    tgt_path, json_path, patched_path = sys.argv[1:4]
    A = open(os.path.join(ROOT, "work/raw/n69.raw"), "rb").read()
    N = open(tgt_path, "rb").read()
    Q = open(patched_path, "rb").read()
    SA, SN = p.segments(A), p.segments(N)
    AP = bytearray(A)
    for o, x in p.runs(open(os.path.join(ROOT, "work/release/skeuse-kernel.delta"), "rb").read()):
        AP[o:o + len(x)] = x
    recs = json.load(open(json_path))
    caves = [(r["src"], r["dst"], r["n"]) for r in recs if r.get("dst") and r["n"] >= 32]

    def mapcave(v):
        return next((d + v - s for s, d, n in caves if s <= v < s + n), None)

    def same(a, b, n=12):
        x, y = v2f(SA, a), v2f(SN, b)
        if x is None or y is None:
            return -1
        return sum(shape(struct.unpack_from("<I", AP, x + 4 * i)[0]) == shape(struct.unpack_from("<I", Q, y + 4 * i)[0]) for i in range(n))

    bad = 0
    total = 0
    for r in recs:
        s, d = r["src"], r.get("dst")
        if not r["ok"] or not d:
            continue
        a, b = v2f(SA, s), v2f(SN, d)
        if N[b:b + r["n"]] == Q[b:b + r["n"]]:
            continue
        if "TEXT_EXEC" in seg(SA, s):
            for k in range(0, r["n"] & ~3, 4):
                x, y = struct.unpack_from("<I", AP, a + k)[0], struct.unpack_from("<I", Q, b + k)[0]
                tx, ty = target(x, s + k), target(y, d + k)
                if tx is None and ty is None:
                    continue
                total += 1
                if d + k in REVIEWED:
                    continue
                if tx is None or ty is None or tx[0] != ty[0]:
                    print("KIND", hex(s + k), hex(d + k), tx, ty)
                    bad += 1
                    continue
                c = mapcave(tx[1])
                ok = (c == ty[1]) if c else (tx[1] - s == ty[1] - d and s <= tx[1] < s + r["n"]) or same(tx[1], ty[1]) >= 9
                if not ok:
                    print("CODE", r["kext"], hex(d + k), ty[0], "SE", hex(tx[1]), "-> tgt", hex(ty[1]),
                          "cave expects", hex(c) if c else None, "match", same(tx[1], ty[1]), "/12")
                    bad += 1
        else:
            for k in range(-(s & 7), r["n"], 8):
                x, y = struct.unpack_from("<Q", AP, a + k)[0], struct.unpack_from("<Q", Q, b + k)[0]
                if x >> 32 != 0xfffffff0 and y >> 32 != 0xfffffff0:
                    continue
                total += 1
                c = mapcave(x)
                ok = (c == y) if c else same(x, y) >= 9
                print("PTR", "ok " if ok else "BAD", r["kext"], hex(d + k), "SE", hex(x), "-> tgt", hex(y),
                      "expected", hex(c) if c else f"by code {same(x, y)}/12")
                bad += int(not ok)
    print("targets checked:", total, "suspicious:", bad)
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
