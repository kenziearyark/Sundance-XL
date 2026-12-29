#!/bin/bash
# Patch iBSS/iBEC (decrypted in boot/ for iPhone6,1 or boot/<board>/ for A7 iPads) and set the kernel boot-args.
#   DEVICE=iPad4,1 ./build-iboot.sh    (omitting DEVICE builds legacy iPhone6,1 / n51 in boot/)
#   radar_20804515=0 -use_hwpagesize : 32-bit programs get 4K pages like on real iOS 6 hardware. By default 10.2.1 on a
#   1 GB device runs a 4K kernel but forces 16K on them, and dyld fails: "mmap() error 22 ... segment=__LINKEDIT".
#   No serial=3: it moves the console off the screen.
set -euo pipefail
P=$(cd "$(dirname "$0")" && pwd); cd "$P"
DEV=${DEVICE:-iPhone6,1}
BOARD=$(python3 -I device/profiles.py get "$DEV" board)
K=${KIT:-$P/third_party/Legacy-iOS-Kit}; [ -x "$K/bin/linux/x86_64/img4" ] || K=$HOME/Legacy-iOS-Kit
B=$K/bin/linux/x86_64; M=$K/resources/sshrd/IM4M7
if [ "$BOARD" = "n51" ]; then OUT=boot; else OUT="boot/$BOARD"; fi
mkdir -p "$OUT"
ARGS=${ARGS:-"rd=md0 -v debug=0x14e wdt=-1 radar_20804515=0 -use_hwpagesize cs_enforcement_disable=1 amfi_get_out_of_my_way=1"}
[ -s "$OUT/iBSS.$BOARD.dec" ] && [ -s "$OUT/iBEC.$BOARD.dec" ] || { echo "missing $OUT/iB{SS,EC}.$BOARD.dec"; exit 1; }
"$B/iBoot64Patcher" "$OUT/iBSS.$BOARD.dec" "$OUT/iBSS.patched" >/dev/null
"$B/iBoot64Patcher" "$OUT/iBEC.$BOARD.dec" "$OUT/iBEC.patched" -b "$ARGS" >/dev/null
for t in iBSS iBEC; do "$B/img4" -i "$OUT/$t.patched" -o "$OUT/$t.img4" -M "$M" -T "${t,,}" -A >/dev/null; done
python3 - "$OUT" "$BOARD" "$ARGS" <<'PY'
import sys
out, board, args = sys.argv[1:4]
a = args.encode()
d = open(f"{out}/iBEC.patched", "rb").read()
o = open(f"{out}/iBEC.{board}.dec", "rb").read()
p = d.find(a + b"\0")
assert p > 0, f"boot-args not found in {out}/iBEC.patched"
print(f"{board} boot-args at {p:#x} length {len(a)}")
print("  replaced stock bytes:", o[p:p + len(a) + 1])
print("  words changed:", sum(d[i:i + 4] != o[i:i + 4] for i in range(0, len(o), 4)))
PY

# iBEC.full: same arguments, root on flash
"$B/iBoot64Patcher" "$OUT/iBEC.$BOARD.dec" "$OUT/iBEC.patched.full" -b "${ARGS/rd=md0/rd=disk0s2}" >/dev/null
"$B/img4" -i "$OUT/iBEC.patched.full" -o "$OUT/iBEC.full.img4" -M "$M" -T ibec -A >/dev/null
grep -aq 'rd=disk0s2' "$OUT/iBEC.full.img4" || { echo "rd=disk0s2 missing from $OUT/iBEC.full.img4"; exit 1; }
echo "$OUT: iBSS.img4, iBEC.img4, iBEC.full.img4 ready for $DEV ($BOARD)"
