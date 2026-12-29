#!/bin/bash
# Fetch and unpack everything build-kernel.sh and build-iboot.sh need.
#   DEVICE=iPad4,1 ./prepare.sh   A7 iPad 10.2.1 kernel, DeviceTree, decrypted iBSS/iBEC (keys fetched from public list)
#   ./prepare.sh                  5s/SE 10.2.1 kernels and 5s boot files from Apple, Skeuse release files, ported kernel patch
#   ./prepare.sh ssh DIR          installer boot files from the SSH ramdisk (iOS 12.0, 16A366) that Legacy iOS Kit built in DIR
# Note: keys are fetched to boot[/<board>]/keys.txt (gitignored) and are never committed.
set -euo pipefail
P=$(cd "$(dirname "$0")" && pwd); cd "$P"
K=${KIT:-$P/third_party/Legacy-iOS-Kit}; [ -x "$K/bin/linux/x86_64/img4" ] || K=$HOME/Legacy-iOS-Kit
B=$K/bin/linux/x86_64; M=$K/resources/sshrd/IM4M7
PY=venv/bin/python
REL=https://github.com/KiwiOnGit/Skeuse/releases/download/v1.2.9

if [ "${1:-}" = ssh ]; then
  S=${2:?usage: ./prepare.sh ssh DIR}
  DEV=${DEVICE:-iPhone6,1}
  BOARD=$(python3 -I device/profiles.py get "$DEV" board)
  OUT=$([ "$BOARD" = "n51" ] && echo boot/ssh || echo "boot/ssh/$BOARD")
  mkdir -p "$OUT"
  cp "$S/iBSS.im4p" "$OUT/iBSS.img4"
  cp "$S"/{DeviceTree,Kernelcache,RestoreRamdisk,Trustcache}.img4 "$S/iBEC.dec" "$OUT/"
  T=$(mktemp); trap 'rm -f "$T"' EXIT
  for m in "check:rd=md0 debug=0x2014e -v wdt=-1 nand-readonly=1" "install:rd=md0 debug=0x2014e -v wdt=-1 nand-enable-reformat=1 -restore"; do
    "$B/iBoot64Patcher" "$OUT/iBEC.dec" "$T" -b "${m#*:}" >/dev/null
    "$B/img4" -i "$T" -o "$OUT/iBEC.${m%%:*}.img4" -M "$M" -T ibec -A >/dev/null
  done
  echo "$OUT ready"; exit 0
fi

DEV=${DEVICE:-iPhone6,1}
BOARD=$(python3 -I device/profiles.py get "$DEV" board)
BOARD_AP=$(python3 -I device/profiles.py get "$DEV" board_ap)
KGRP=$(python3 -I device/profiles.py get "$DEV" kernel_group)
IDIOM=$(python3 -I device/profiles.py get "$DEV" idiom)

mkdir -p work/{fw,raw,release,v2,out,rootfs} release ipsw

if [ "$IDIOM" = "pad" ]; then
  OUT="boot/$BOARD"; mkdir -p "$OUT"
  [ -s release/skeuse-overlay.tar ] || { curl -fL --retry 3 -o release/overlay.part "$REL/skeuse-overlay.tar" && mv release/overlay.part release/skeuse-overlay.tar; }
  [ -s work/release/skeuse-kernel.delta ] || { curl -fL --retry 3 -o work/release/kernel.part "$REL/skeuse-kernel.delta" && mv work/release/kernel.part work/release/skeuse-kernel.delta; }
  # Fetch public iBSS/iBEC keys for this exact board if missing
  if [ ! -s "$OUT/keys.txt" ]; then
    (umask 077; python3 -I tools/fwkeys.py --device "$DEV" 14D27 iBSS iBEC > "$OUT/keys.part")
    mv "$OUT/keys.part" "$OUT/keys.txt"
  fi
  # Ensure iBSS/iBEC/DT/kernelcache extracted from local IPSW (or remotezip for TouchID mini 3)
  $PY - "$DEV" <<'P'
import os, sys, zipfile
from remotezip import RemoteZip
sys.path.insert(0, "device")
import profiles
prof = profiles.resolve(sys.argv[1])
ipsw_path = os.path.join("ipsw", prof.ipsw_10_2_1["filename"])
want = [
    (f"kernelcache.release.{prof.kernel_group}", f"work/fw/{prof.kernel_group}_kernelcache.release.{prof.kernel_group}"),
    (f"Firmware/all_flash/all_flash.{prof.board_ap}.production/DeviceTree.{prof.board_ap}.im4p", f"work/fw/{prof.board}_DeviceTree.{prof.board_ap}.im4p"),
    (f"Firmware/dfu/iBSS.{prof.board}.RELEASE.im4p", f"work/fw/{prof.board}_iBSS.{prof.board}.RELEASE.im4p"),
    (f"Firmware/dfu/iBEC.{prof.board}.RELEASE.im4p", f"work/fw/{prof.board}_iBEC.{prof.board}.RELEASE.im4p"),
]
todo = [(s, d) for s, d in want if not os.path.exists(d)]
if todo:
    if os.path.exists(ipsw_path):
        with zipfile.ZipFile(ipsw_path) as z:
            for s, d in todo:
                open(d, "wb").write(z.read(s)); print("extracted", d)
    else:
        with RemoteZip(prof.ipsw_10_2_1["url"], support_suffix_range=False) as z:
            for s, d in todo:
                open(d, "wb").write(z.read(s)); print("downloaded", d)
P
  # Ensure base n69 raw kernel exists for porting
  if [ ! -s work/raw/n69.raw ]; then
    [ -s work/fw/n69_kernelcache.release.n69 ] || $PY - <<'P'
from remotezip import RemoteZip
SE = "http://appldnld.apple.com/ios10.2.1/031-96769-20170112-61558B4E-D81D-11E6-9610-F301D55B5B9D/iPhoneSE_10.2.1_14D27_Restore.ipsw"
with RemoteZip(SE, support_suffix_range=False) as z:
    open("work/fw/n69_kernelcache.release.n69", "wb").write(z.read("kernelcache.release.n69"))
P
  fi
  $PY - "$KGRP" <<'P'
import os, pyimg4, sys
for n in ("n69", sys.argv[1]):
    raw_p = f"work/raw/{n}.raw"
    if os.path.exists(raw_p): continue
    p = pyimg4.IM4P(open(f"work/fw/{n}_kernelcache.release.{n}", "rb").read())
    k = bytes(p.payload.extra or b"")
    p.payload.decompress()
    d = bytes(p.payload.data)
    if k: open(f"work/v2/kpp_{n}.bin", "wb").write(k)
    open(raw_p, "wb").write(d if not k or d.endswith(k) else d + k)
    print(n, len(d), "KPP", len(k))
P
  while read -r n key; do
    "$B/img4" -i "work/fw/${BOARD}_${n}.${BOARD}.RELEASE.im4p" -o "$OUT/$n.$BOARD.dec" -k "${key// /}" >/dev/null
  done < <(tr -d '\r' < "$OUT/keys.txt" | grep -E '^iB(SS|EC) ')
  "$B/img4" -i "work/fw/${BOARD}_DeviceTree.${BOARD_AP}.im4p" -o "$OUT/DeviceTree.img4" -M "$M" -T rdtr >/dev/null
  $PY tools/port_kernel_a7.py "work/raw/$KGRP.raw" "$KGRP" "work/v2/$KGRP.delta"
  echo "ready for $DEV ($BOARD_AP): now DEVICE=$DEV ./build-iboot.sh, DEVICE=$DEV ./build-kernel.sh, DEVICE=$DEV ./build-rootfs.sh"
  exit 0
fi

# ---- Upstream iPhone 5s (iPhone6,1 / n51ap) ----
mkdir -p boot/ssh
[ -s boot/keys.txt ] || { echo "missing boot/keys.txt, see the top of this script"; exit 1; }
[ -e work/fw/done ] || { $PY tools/fetch.py work/fw && touch work/fw/done; }
[ -s release/skeuse-overlay.tar ] || { curl -fL --retry 3 -o release/overlay.part $REL/skeuse-overlay.tar && mv release/overlay.part release/skeuse-overlay.tar; }
[ -s work/release/skeuse-kernel.delta ] || { curl -fL --retry 3 -o work/release/kernel.part $REL/skeuse-kernel.delta && mv work/release/kernel.part work/release/skeuse-kernel.delta; }
$PY - <<'P'
import pyimg4
for n in ("n51", "n69"):
    p = pyimg4.IM4P(open(f"work/fw/{n}_kernelcache.release.{n}", "rb").read()); k = bytes(p.payload.extra or b""); p.payload.decompress(); d = bytes(p.payload.data)
    if n == "n51": open("work/v2/kpp.bin", "wb").write(k)
    open(f"work/raw/{n}.raw", "wb").write(d if not k or d.endswith(k) else d + k); print(n, len(d), "KPP", len(k))
P
while read -r n key; do "$B/img4" -i work/fw/n51_$n.n51.RELEASE.im4p -o boot/$n.n51.dec -k "${key// /}" >/dev/null; done < <(tr -d '\r' < boot/keys.txt | grep -E '^iB(SS|EC) ')
"$B/img4" -i work/fw/n51_DeviceTree.n51ap.im4p -o boot/DeviceTree.img4 -M "$M" -T rdtr >/dev/null
$PY tools/port_fine.py work/raw/n51.raw n51 work/v2/n51.delta >/dev/null   # reports 3 "problems", same as in the build that boots
echo "ready: now ./build-iboot.sh, ./build-kernel.sh, ./build-rootfs.sh"
