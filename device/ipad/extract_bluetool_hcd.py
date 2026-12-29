#!/usr/bin/env python3
# Sundance-XL — Extract BCM4324B5 HCD blob locations from an iPad iOS 10.2.1 BlueTool binary.
# Copyright (C) 2026  KiwiOnGit, RosemaryDude, Sundance-XL contributors
# GPL-2.0-or-later, see LICENSE.
"""Parse ARM64 BlueTool register-init stubs to locate exact BCM4324B5 HCD firmware
file offsets, lengths, and SHA-256 prefixes for any A7 iPad product-id.

In iOS 10.2.1 BlueTool (ARM64):
  [sp] (via x8) = blob VA, w7 = blob length,
  x0 = 40-hex product-id, x1 = chipset ("BCM4324B5"), x6 = HCD filename.

usage:
  extract_bluetool_hcd.py <BlueTool> [product_id ...]
"""
from __future__ import annotations

import hashlib
import struct
import sys

import capstone


def parse_macho_segments(bt: bytes):
    magic = struct.unpack_from("<I", bt, 0)[0]
    if magic != 0xFEEDFACF:
        raise SystemExit(f"expected 64-bit Mach-O (0xfeedfacf), got {magic:#x}")
    ncmds = struct.unpack_from("<I", bt, 16)[0]
    segs = []
    t_off = t_size = t_va = 0
    q = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", bt, q)
        if cmd == 0x19:  # LC_SEGMENT_64
            name = bt[q + 8:q + 24].rstrip(b"\0").decode("ascii", "replace")
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", bt, q + 24)
            segs.append((name, vmaddr, vmsize, fileoff, filesize))
            nsects = struct.unpack_from("<I", bt, q + 64)[0]
            sq = q + 72
            for _ in range(nsects):
                if bt[sq:sq + 16].rstrip(b"\0") == b"__text":
                    t_va, t_size, t_off = struct.unpack_from("<QQI", bt, sq + 32)
                sq += 80
        q += cmdsize
    return segs, (t_va, t_size, t_off)


def va_to_off(segs, va: int) -> int | None:
    for _, vmaddr, _, fileoff, filesize in segs:
        if vmaddr <= va < vmaddr + filesize:
            return fileoff + (va - vmaddr)
    return None


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    bt = open(sys.argv[1], "rb").read()
    want = {a.lower() for a in sys.argv[2:]}
    segs, (t_va, t_size, t_off) = parse_macho_segments(bt)

    def cstr(va: int) -> str:
        off = va_to_off(segs, va)
        if off is None:
            return ""
        end = bt.find(b"\0", off)
        return bt[off:end].decode("ascii", "replace") if end > off else ""

    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    md.skipdata = True
    regs: dict[str, int] = {}
    stack_ptr: int | None = None
    seen = set()
    for ins in md.disasm(bt[t_off:t_off + t_size], t_va):
        op = ins.op_str
        if ins.mnemonic == "adrp":
            r, imm = op.split(", ")
            regs[r.strip()] = int(imm.lstrip("#"), 16)
        elif ins.mnemonic == "add" and "#" in op:
            parts = [x.strip() for x in op.split(",")]
            if len(parts) == 3 and parts[1] in regs:
                regs[parts[0]] = regs[parts[1]] + int(parts[2].lstrip("#"), 16)
        elif ins.mnemonic == "str" and "[sp" in op:
            src = op.split(",")[0].strip()
            if src in regs:
                stack_ptr = regs[src]
        elif ins.mnemonic in ("mov", "movz"):
            parts = [x.strip() for x in op.split(",")]
            if len(parts) == 2 and parts[1].startswith("#"):
                try:
                    regs[parts[0]] = int(parts[1].lstrip("#"), 16)
                except ValueError:
                    regs.pop(parts[0], None)
        elif ins.mnemonic == "bl":
            pid = cstr(regs.get("x0", 0))
            chip = cstr(regs.get("x1", 0))
            hcd = cstr(regs.get("x6", 0))
            if len(pid) == 40 and all(c in "0123456789abcdef" for c in pid) and hcd.endswith(".hcd"):
                if (not want or pid in want) and (pid, hcd) not in seen:
                    seen.add((pid, hcd))
                    va = stack_ptr if stack_ptr is not None else regs.get("x8", 0)
                    ln = regs.get("w7", regs.get("x7", 0))
                    off = va_to_off(segs, va)
                    if off is not None and 1000 < ln < 500000 and off + ln <= len(bt):
                        sh = hashlib.sha256(bt[off:off + ln]).hexdigest()[:16]
                        print(f"{pid} {chip} {hcd} off={off:#x} len={ln} sha256={sh}")
                    else:
                        print(f"{pid} {chip} {hcd} UNRESOLVED va={va:#x} len={ln}")
            regs.clear()
            stack_ptr = None


if __name__ == "__main__":
    main()
