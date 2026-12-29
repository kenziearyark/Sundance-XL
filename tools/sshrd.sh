#!/bin/bash
# tools/sshrd.sh: builds the installer's boot files from Apple's iOS 12.0 (16A366) for iPhone6,1 (default) or any A7 iPad.
#   DEVICE=iPad4,1 ./tools/sshrd.sh    -> boot/ssh/j71/
set -euo pipefail; P=$(cd "$(dirname "$0")/.." && pwd); cd "$P"
DEV=${DEVICE:-iPhone6,1}
BOARD=$(python3 -I device/profiles.py get "$DEV" board)
BOARD_AP=$(python3 -I device/profiles.py get "$DEV" board_ap)
SCLASS=$(python3 -I device/profiles.py get "$DEV" sshrd_class)
URL=$(python3 -I device/profiles.py get "$DEV" ipsw_12_0 | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("url",""))')
if [ -z "$URL" ]; then
  URL=https://updates.cdn-apple.com/2018FallFCS/fullrestores/091-63009/116F8BD8-AC8E-11E8-A3AF-9B7076D145D8/iPhone_4.0_64bit_12.0_16A366_Restore.ipsw
fi
K=${KIT:-$P/third_party/Legacy-iOS-Kit}; [ -x "$K/bin/linux/x86_64/img4" ] || K=$HOME/Legacy-iOS-Kit
B=$K/bin/linux/x86_64; M=$K/resources/sshrd/IM4M7
if [ "$BOARD" = "n51" ]; then OUT="$P/boot/ssh"; D="$P/work/sshrd"; else OUT="$P/boot/ssh/$BOARD"; D="$P/work/sshrd/$BOARD"; fi
mkdir -p "$D" "$OUT"
TAR=https://raw.githubusercontent.com/LukeZGD/sshtars/eed9dcb6aa7562c185eb8b3b66c6035c0b026d47/ssh.tar.gz

# Discover exact RestoreRamdisk DMG name from BuildManifest.plist via remotezip!
R=$(venv/bin/python -I - "$URL" "$BOARD_AP" <<'P'
import plistlib, sys
from remotezip import RemoteZip
url, board_ap = sys.argv[1:3]
with RemoteZip(url, support_suffix_range=False) as z:
    bm = plistlib.loads(z.read("BuildManifest.plist"))
    for bi in bm["BuildIdentities"]:
        if bi["Info"]["DeviceClass"].lower() == board_ap.lower() and "Erase" in bi["Info"]["Variant"]:
            print(bi["Manifest"]["RestoreRamDisk"]["Info"]["Path"])
            break
    else:
        raise SystemExit(f"no Erase identity for {board_ap} in {url}")
P
)
echo "sshrd ($DEV / $BOARD_AP): class=$SCLASS ramdisk=$R"
venv/bin/python -I - "$URL" "$D" "Firmware/dfu/iBSS.$SCLASS.RELEASE.im4p" "Firmware/dfu/iBEC.$SCLASS.RELEASE.im4p" \
  "Firmware/all_flash/DeviceTree.$BOARD_AP.im4p" "Firmware/$R.trustcache" "kernelcache.release.$SCLASS" "$R" <<'P'
import os, shutil, sys
from remotezip import RemoteZip
url, out, *names = sys.argv[1:]
todo = [n for n in names if not os.path.exists(f"{out}/{os.path.basename(n)}")]
if todo:
    with RemoteZip(url, support_suffix_range=False) as z:
        for n in todo:
            p = f"{out}/{os.path.basename(n)}"
            print("downloading", os.path.basename(n), z.getinfo(n).file_size, flush=True)
            with z.open(n) as s, open(p + ".part", "wb") as d:
                shutil.copyfileobj(s, d, 1 << 20)
            os.replace(p + ".part", p)
P
ok() { echo "61975423c096d5f21fd9f8a48042fffd3828708b  $D/ssh.tar.gz" | sha1sum -c --status 2>/dev/null; }
ok || curl -fL --retry 3 -sS -o "$D/ssh.tar.gz" $TAR; ok || { echo "ssh.tar.gz is damaged"; exit 1; }
key() { python3 -I tools/fwkeys.py --device "$DEV" 16A366 "$1" | cut -d' ' -f2; }
img4() { "$B/img4" "$@" >/dev/null; }
for c in iBSS iBEC; do k=$(key $c); img4 -i "$D/$c.$SCLASS.RELEASE.im4p" -o "$D/$c.dec" -k "$k"; done
"$B/iBoot64Patcher" "$D/iBSS.dec" "$D/iBSS.pat" >/dev/null; img4 -i "$D/iBSS.pat" -o "$OUT/iBSS.img4" -M "$M" -T ibss -A
img4 -i "$D/kernelcache.release.$SCLASS" -o "$D/k.raw"; "$B/KPlooshFinder" "$D/k.raw" "$D/k.pat" >/dev/null; (cd "$D"; "$B/kerneldiff" k.raw k.pat k.bpatch >/dev/null)
img4 -i "$D/kernelcache.release.$SCLASS" -o "$OUT/Kernelcache.img4" -M "$M" -T rkrn -P "$D/k.bpatch"
img4 -i "$D/DeviceTree.$BOARD_AP.im4p" -o "$OUT/DeviceTree.img4" -M "$M" -T rdtr
img4 -i "$D/$R.trustcache" -o "$OUT/Trustcache.img4" -M "$M" -T rtsc
img4 -i "$D/$R" -o "$D/rd.dmg"; gzip -dc "$D/ssh.tar.gz" > "$D/ssh.tar"
"$B/hfsplus" "$D/rd.dmg" grow 140000000 >/dev/null; for t in "$D/ssh.tar" "$K/resources/sshrd/sbplist.tar"; do "$B/hfsplus" "$D/rd.dmg" untar "$t" >/dev/null; done
img4 -i "$D/rd.dmg" -o "$OUT/RestoreRamdisk.img4" -M "$M" -T rdsk -A
T=$(mktemp); trap 'rm -f "$T"' EXIT
for m in "check:rd=md0 debug=0x2014e -v wdt=-1 nand-readonly=1" "install:rd=md0 debug=0x2014e -v wdt=-1 nand-enable-reformat=1 -restore"; do
  "$B/iBoot64Patcher" "$D/iBEC.dec" "$T" -b "${m#*:}" >/dev/null
  img4 -i "$T" -o "$OUT/iBEC.${m%%:*}.img4" -M "$M" -T ibec -A
done
cp "$D/iBEC.dec" "$OUT/iBEC.dec"
rm -f "$D"/{rd.dmg,ssh.tar,k.raw,k.pat}
echo "$OUT ready for $DEV ($BOARD_AP)"
