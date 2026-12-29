#!/bin/bash
# Rebuild kernel.stage{1,2,3}.img4 from the stock 10.2.1 kernel and the Skeuse A7 patches.
#   DEVICE=iPad4,1 ./build-kernel.sh    (omitting DEVICE builds iPhone6,1 / n51 into boot/)
set -euo pipefail
P=$(cd "$(dirname "$0")" && pwd); cd "$P"
DEV=${DEVICE:-iPhone6,1}
BOARD=$(python3 -I device/profiles.py get "$DEV" board)
KGRP=$(python3 -I device/profiles.py get "$DEV" kernel_group)
K=${KIT:-$P/third_party/Legacy-iOS-Kit}; [ -x "$K/bin/linux/x86_64/img4" ] || K=$HOME/Legacy-iOS-Kit
if [ "$BOARD" = "n51" ]; then OUT=boot; else OUT="boot/$BOARD"; fi
mkdir -p "$OUT"
export PYTHONPATH=$(echo venv/lib/python3*/site-packages)
if [ "$KGRP" = "n51" ]; then
  python3 tools/make_n51.py
  python3 tools/make_nosep.py
  for s in 1 2; do python3 -I tools/audit_refs.py "work/v2/n51.stage$s.raw"; done
else
  [ -s "work/v2/$KGRP.delta" ] || venv/bin/python tools/port_kernel_a7.py "work/raw/$KGRP.raw" "$KGRP" "work/v2/$KGRP.delta"
  venv/bin/python tools/make_kernel_a7.py "$KGRP"
  for s in 1 2; do venv/bin/python tools/audit_refs_a7.py "work/raw/$KGRP.raw" "work/v2/$KGRP.delta.json" "work/v2/$KGRP.stage$s.raw"; done
fi
for s in 1 2 3; do
  venv/bin/python - "$KGRP" "$OUT" "$s" <<'PY'
import os, pyimg4, sys
kgrp, out, s = sys.argv[1:4]
raw = open(f"work/v2/{kgrp}.stage{s}.raw", "rb").read()
kpp_path = f"work/v2/kpp_{kgrp}.bin" if os.path.exists(f"work/v2/kpp_{kgrp}.bin") else "work/v2/kpp.bin"
kpp = open(kpp_path, "rb").read()
stock = pyimg4.IM4P(open(f"work/fw/{kgrp}_kernelcache.release.{kgrp}", "rb").read())
if raw.endswith(kpp):
    raw = raw[:-len(kpp)]
p = pyimg4.IM4P(fourcc="rkrn", description=stock.description, payload=raw)
p.payload.compress(pyimg4.Compression.LZSS)
p.payload.extra = kpp
open(f"{out}/kernel.stage{s}.im4p", "wb").write(p.output())
q = pyimg4.IM4P(open(f"{out}/kernel.stage{s}.im4p", "rb").read())
e = q.payload.extra
q.payload.decompress()
d = bytes(q.payload.data)
if d.endswith(kpp) and not raw.endswith(kpp):
    d = d[:-len(kpp)]
assert d == raw and bytes(e) == kpp, "round trip failed"
print(f"{kgrp} stage{s}: packed, round trip and KPP OK ({q.fourcc}, {len(raw)}, {len(kpp)})")
PY
  "$K/bin/linux/x86_64/img4" -i "$OUT/kernel.stage$s.im4p" -o "$OUT/kernel.stage$s.img4" -M "$K/resources/sshrd/IM4M7" -T rkrn
done
echo "$OUT: kernel.stage{1,2,3}.img4 ready for $DEV ($BOARD, group $KGRP)"
