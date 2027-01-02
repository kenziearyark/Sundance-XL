#!/bin/bash
# Boot the iOS 12 SSH ramdisk on a supported A7 device and wait for SSH on localhost:2242 (root/alpine).
#   ./boot-ssh.sh check [MODEL|BOARD]    storage forced read-only by the driver (nand-readonly=1)
#   ./boot-ssh.sh install [MODEL|BOARD]  storage writable; booting alone writes nothing
set -euo pipefail
P=$(cd "$(dirname "$0")" && pwd)
K=${KIT:-$P/third_party/Legacy-iOS-Kit}; [ -x "$K/bin/linux/x86_64/irecovery" ] || K=$HOME/Legacy-iOS-Kit
B=$K/bin/linux/x86_64; M=${1:-check}; WANT=${2:-${DEVICE:-}}
case $M in check|install) ;; *) echo "usage: $0 check|install [MODEL|BOARD]"; exit 1;; esac
[ -d /sys/module/apple_mfi_fastcharge ] && { echo "run: sudo rmmod apple_mfi_fastcharge (and block auto-reload; see README/WORKLOG)"; exit 1; }
q=$("$B/irecovery" -q 2>&1 || true); echo "$q" | grep -E '^(MODE|PRODUCT|MODEL|CPID|BDID):' || true
grep -q 'MODE: DFU' <<<"$q" || { echo "The device is not in DFU mode."; exit 1; }
DEV=$(python3 -I "$P/device/profiles.py" match-irecovery ${WANT:+"$WANT"} <<<"$q")
BOARD=$(python3 -I "$P/device/profiles.py" get "$DEV" board)
NAME=$(python3 -I "$P/device/profiles.py" get "$DEV" name)
if [ "$BOARD" = "n51" ]; then cd "$P/boot/ssh"; else cd "$P/boot/ssh/$BOARD"; fi
for f in iBSS iBEC.$M RestoreRamdisk DeviceTree Trustcache Kernelcache; do [ -s $f.img4 ] || { echo "missing $PWD/$f.img4"; exit 1; }; done
"$P/usb-ssh.sh"   # ask for sudo now, not in the middle
echo "Verified DFU target: $NAME ($DEV / $BOARD)"
if grep -q 'PWND:' <<<"$q"; then
  echo "Already pwned; resetting DFU state..."
  "$B/gaster" reset
else
  echo "Running checkm8 (gaster pwn). If prompted 'Unplug and replug', unplug the cable until disconnected, then plug it back in (usually 2 times)."
  "$B/gaster" pwn; "$B/gaster" reset
fi
echo "[1/6] iBSS"; "$B/irecovery" -f iBSS.img4; sleep 3
echo "[2/6] iBEC ($M)"; "$B/irecovery" -f iBEC.$M.img4
for i in $(seq 60); do "$B/irecovery" -q 2>/dev/null | grep -q 'MODE: Recovery' && break; [ "$i" = 60 ] && { echo "iBEC did not come up; replug and retry from DFU"; exit 1; }; sleep 1; done; sleep 2
echo "[3/6] ramdisk (140 MB)"; "$B/irecovery" -f RestoreRamdisk.img4; "$B/irecovery" -c ramdisk
echo "[4/6] DeviceTree"; "$B/irecovery" -f DeviceTree.img4; "$B/irecovery" -c devicetree
echo "[5/6] Trustcache"; "$B/irecovery" -f Trustcache.img4; "$B/irecovery" -c firmware
echo "[6/6] kernel"; "$B/irecovery" -f Kernelcache.img4; "$B/irecovery" -c bootx || true
. "$P/tools/ssh.sh"; echo "waiting for SSH (replug the cable if nothing happens for a minute)"
for i in $(seq 90); do R 'echo ok' 2>/dev/null | grep -q ok && { echo "SSH is up"; exit 0; }; sleep 2; done; echo "SSH did not come up"; exit 1
