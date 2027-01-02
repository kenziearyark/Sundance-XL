#!/bin/bash
# A7 tethered boot of the patched 10.2.1 kernel. Nothing is written to the device.
#   ./boot-ios6.sh [ios6|screen|full|stage1|stage2|stage3|stock] [MODEL|BOARD]
#   DEVICE=iPad4,1 ./boot-ios6.sh full
#   full = installed iOS 6 from flash (disk0s2), stage3 kernel, after flash-ios6.sh
#   screen = stage2 kernel (all driver patches) + the same ramdisk: display test (ramdisk/fbtest)
#   ios6 = stage1 kernel + iOS 6 test ramdisk (build-ramdisk.sh)
# Device must be in DFU: hold Power+Home 10 s, release Power, keep Home ~10 s more; the screen stays black.
set -euo pipefail
P=$(cd "$(dirname "$0")" && pwd)
K=${KIT:-$P/third_party/Legacy-iOS-Kit}; [ -x "$K/bin/linux/x86_64/irecovery" ] || K=$HOME/Legacy-iOS-Kit
B=$K/bin/linux/x86_64; M=${1:-ios6}; WANT=${2:-${DEVICE:-}}
[ -d /sys/module/apple_mfi_fastcharge ] && { echo "run: sudo rmmod apple_mfi_fastcharge (and block auto-reload; see README/WORKLOG)"; exit 1; }
q=$("$B/irecovery" -q 2>&1 || true); echo "$q" | grep -E '^(MODE|PRODUCT|MODEL|CPID|BDID):' || true
grep -q 'MODE: DFU' <<<"$q" || { echo "The device is not in DFU mode."; exit 1; }
DEV=$(python3 -I "$P/device/profiles.py" match-irecovery ${WANT:+"$WANT"} <<<"$q")
BOARD=$(python3 -I "$P/device/profiles.py" get "$DEV" board)
NAME=$(python3 -I "$P/device/profiles.py" get "$DEV" name)
echo "Verified DFU target: $NAME ($DEV / $BOARD)"
if [ "$BOARD" = "n51" ]; then cd "$P/boot"; else cd "$P/boot/$BOARD"; fi
RD=; IB=iBEC.img4
case $M in
  ios6) M=stage1; RD=ramdisk.img4;;
  screen) M=stage2; RD=ramdisk.img4;;
  full) M=stage3; IB=iBEC.full.img4;;
esac
KC=kernel.$M.img4
for f in iBSS.img4 $IB DeviceTree.img4 "$KC" $RD; do [ -s "$f" ] || { echo "missing $PWD/$f"; exit 1; }; done
if grep -q 'PWND:' <<<"$q"; then
  echo "Already pwned; resetting DFU state..."
  "$B/gaster" reset
else
  echo "Running checkm8 (gaster pwn). If prompted 'Unplug and replug', unplug the cable until disconnected, then plug it back in (usually 2 times)."
  "$B/gaster" pwn; "$B/gaster" reset
fi
echo "[1/4] iBSS"; "$B/irecovery" -f iBSS.img4; sleep 3
echo "[2/4] iBEC"; "$B/irecovery" -f $IB
for i in $(seq 60); do "$B/irecovery" -q 2>/dev/null | grep -q 'MODE: Recovery' && break; [ "$i" = 60 ] && { echo "iBEC did not come up; replug the cable and retry from DFU"; exit 1; }; sleep 1; done; sleep 2
# The secure coprocessor's nonce of this boot: get-sep.sh needs it for a ticket that is valid until restart (Touch ID).
sn=$("$B/irecovery" -q 2>/dev/null | sed -n 's/^SNON: *//p' | tr -d ' \r') || sn=
[ -z "$sn" ] || { (umask 077; echo "$sn" > sep-nonce.txt); echo "SEP nonce saved to $PWD/sep-nonce.txt"; }
[ -z "$RD" ] || { echo "[3/4] iOS 6 ramdisk"; "$B/irecovery" -f "$RD"; "$B/irecovery" -c ramdisk; }
echo "[3/4] DeviceTree"; "$B/irecovery" -f DeviceTree.img4; "$B/irecovery" -c devicetree
echo "[4/4] $KC"; "$B/irecovery" -f "$KC"; "$B/irecovery" -c bootx || true
echo ">> Sent to $NAME ($DEV). Watch the device screen as it starts. To exit: hold Power+Home until the Apple logo."
