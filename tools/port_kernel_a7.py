#!/usr/bin/env python3
# Sundance-XL — Unified A7 kernel delta porter (fixes split-cave reporting bug in port_fine.py).
# Copyright (C) 2026  KiwiOnGit, RosemaryDude, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Port the Skeuse n69 kernel delta one changed-instruction cluster at a time.

usage: port_kernel_a7.py TARGET_RAW NAME OUT.delta [--base-n69 work/raw/n69.raw] [--delta work/release/skeuse-kernel.delta]

Fixes port_fine.py's split-cave alignment bug: when port_kernel_n71.port() splits
a cave run into multiple pieces (as happens for cave 0x136e8c0 on iPad mini 2 j85),
we track cumulative byte length across output runs instead of zipping fine and res.
"""
import argparse
import importlib.util
import json
import os
import sys

import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target_raw")
    ap.add_argument("name")
    ap.add_argument("out_delta")
    ap.add_argument("--base-n69", default="work/raw/n69.raw")
    ap.add_argument("--delta", default="work/release/skeuse-kernel.delta")
    ap.add_argument("--names", default="work/out/names_se.txt")
    ap.add_argument("--porter", default="third_party/Skeuse/tools/port_kernel_n71.py")
    a = ap.parse_args()

    sp = importlib.util.spec_from_file_location("p", a.porter)
    p = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(p)

    S = open(a.base_n69, "rb").read()
    T = open(a.target_raw, "rb").read()
    base = p.runs(open(a.delta, "rb").read())
    names = {}
    if os.path.exists(a.names):
        names = {int(l.split()[0], 16): l.split('"')[1] for l in open(a.names) if '"' in l}

    is_cave = lambda o, x: len(x) >= 16 and S[o:o + len(x)].count(0) >= 0.9 * len(x)
    fine = []
    for o, x in base:
        if is_cave(o, x) or o >= 0x1600000:
            fine.append((o, x))
            continue
        start = o & ~3
        end = (o + len(x) + 3) & ~3
        new = S[start:o] + x + S[o + len(x):end]
        ch = [i for i in range(0, end - start, 4) if new[i:i + 4] != S[start + i:start + i + 4]]
        cl = [[ch[0], ch[0]]]
        for i in ch[1:]:
            if i - cl[-1][1] <= 16:
                cl[-1][1] = i
            else:
                cl.append([i, i])
        fine += [(start + s, new[s:t + 4]) for s, t in cl]

    log = []
    blob = p.port(S, T, list(fine), a.name, log=lambda *args: log.append(" ".join(map(str, args))))
    open(a.out_delta, "wb").write(blob)
    res = p.runs(blob)

    assert sum(len(x) for _, x in fine) == sum(len(y) for _, y in res), (
        f"byte length mismatch: fine={sum(len(x) for _, x in fine)} res={sum(len(y) for _, y in res)}"
    )

    # Pair res runs back to fine runs accurately, handling split caves!
    pairs = []
    fi = 0
    foff = 0
    for o2, y in res:
        o, x = fine[fi]
        assert foff + len(y) <= len(x), f"run split mismatch at fine[{fi}] {o:#x} len={len(x)}, got off={foff} + {len(y)}"
        pairs.append((o + foff, x[foff:foff + len(y)], o2, y, is_cave(o, x), foff > 0 or len(y) < len(x)))
        foff += len(y)
        if foff == len(x):
            fi += 1
            foff = 0
    assert fi == len(fine) and foff == 0, "did not consume all fine runs"

    if len(res) != len(fine):
        print(f"NOTE: split cave handled cleanly ({len(fine)} input runs -> {len(res)} output runs)")

    _, mS = p.masked(S)
    _, mT = p.masked(T)
    segS, rS = p.kext_map(S)
    segT, rT = p.kext_map(T)
    va = lambda segs, f: next((vm + f - fo for _, vm, _, fo, fs in segs if fs and fo <= f < fo + fs), 0)

    rep = []
    for o, x, o2, y, cave_flag, split_flag in pairs:
        if cave_flag:
            ok = T[o2:o2 + len(y)].count(0) == len(y)
            old = ctx = float(ok)
        else:
            aw, bw, k = o // 4, o2 // 4, max(1, len(x) // 4)
            old = float(np.mean(mS[aw:aw + k] == mT[bw:bw + k]))
            ctx = float(np.mean(np.r_[mS[aw - 16:aw] == mT[bw - 16:bw], mS[aw + k:aw + k + 16] == mT[bw + k:bw + k + 16]]))
            ok = (old == 1.0 and ctx >= 0.8)
        v = va(segS, o)
        nm = next((n for q, n in names.items() if o < 0x500000 and v <= q < v + len(x)), "")
        rep.append(dict(
            ok=bool(ok), src=v, dst=va(segT, o2), so=o, to=o2, n=len(x),
            old=round(old, 2), ctx=round(ctx, 2), name=nm,
            cave=bool(cave_flag), split=bool(split_flag),
            kext=p.owner(rS, o)[0].replace("com.apple.", ""),
            tkext=p.owner(rT, o2)[0].replace("com.apple.", ""),
        ))

    json.dump(rep, open(a.out_delta + ".json", "w"), indent=1)
    bad = [r for r in rep if not r["ok"]]
    print(f"{a.name}: {len(rep) - len(bad)} ok, {len(bad)} need work")
    for r in bad:
        print(f"  {r['src']:#x} -> {r['dst']:#x} n={r['n']:4d} old={r['old']:.2f} ctx={r['ctx']:.2f} {r['kext']} -> {r['tkext']} {r['name']}")
    for l in log:
        if any(k in l for k in ("stats", "problems", "moved", "piece")):
            print(l)


if __name__ == "__main__":
    main()
