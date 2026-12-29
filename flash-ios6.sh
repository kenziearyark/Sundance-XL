#!/bin/bash
# Install legacy iOS on a supported A7 device as its only OS. ERASES THE WHOLE DEVICE. Based on Skeuse tools/flash_skeuse.sh.
#   disk0s2 = root (3 GiB, HFS+)   disk0s1 = /private/var (the rest)
#   DEVICE=iPad4,1 ./flash-ios6.sh [--yes]
# Run after ./boot-ssh.sh install: run 1 writes the partition table and reboots; boot the ramdisk again; run 2 writes the system.
set -Eeuo pipefail
trap 'echo "FAILED at line $LINENO: $BASH_COMMAND" | cut -c1-200; echo "Stop here and send this output."' ERR
P=$(cd "$(dirname "$0")" && pwd); cd "$P"; . tools/ssh.sh
DEV=${DEVICE:-iPhone6,1}
BOARD=$(python3 -I device/profiles.py get "$DEV" board)
IDIOM=$(python3 -I device/profiles.py get "$DEV" idiom)
NAME=$(python3 -I device/profiles.py get "$DEV" name)
if [ "$BOARD" = "n51" ]; then IMG=$P/work/rootfs/image; W=$P/work/flash/gpt; else IMG=$P/work/rootfs/image_$BOARD; W=$P/work/flash/gpt_$BOARD; fi
mkdir -p "$W"
GPT() { python3 -I third_party/Skeuse/tools/skeuse_gpt.py "$@"; }
YES=
for arg in "$@"; do
  case "$arg" in
    --yes) YES=--yes;;
    *) echo "usage: $0 [--yes]" >&2; exit 2;;
  esac
done
for t in root.tar data.tar manifest.txt; do [ -s "$IMG/$t" ] || { echo "missing $IMG/$t: run build-rootfs.sh"; exit 1; }; done
[ -s work/flash/CHECK_OK ] || { echo "storage check not accepted yet (./boot-ssh.sh check, ./disk-check.sh)"; exit 1; }
echo "verifying the image for $NAME ($DEV / $BOARD)"
while read -r f _ _ h; do [ "$(sha256sum "$IMG/$f" | cut -d' ' -f1)" = "${h#sha256=}" ] || { echo "$f is damaged"; exit 1; }; done < "$IMG/manifest.txt"
ACTUAL=$(R '/usr/sbin/sysctl -n hw.machine' | tr -d '\r')
[ "$ACTUAL" = "$DEV" ] || { echo "REFUSING: connected device is '$ACTUAL', expected '$DEV' ($NAME)"; exit 1; }
R '[ -c /dev/rdisk0 ] && /usr/bin/sw_vers -productVersion' | grep -q '^12\.' || { echo "not the iOS 12 SSH ramdisk"; exit 1; }
R '/usr/sbin/sysctl -n kern.bootargs' | grep -q 'nand-enable-reformat=1' || { echo "ramdisk is in check mode: use ./boot-ssh.sh install"; exit 1; }

read_gpt() {
  R "/bin/dd if=/dev/rdisk0 bs=4096 count=6 2>/dev/null" > "$W/head.bin"
  ALT=$(python3 -c 'import struct,sys;print(struct.unpack_from("<Q",open(sys.argv[1],"rb").read(),4096+32)[0])' "$W/head.bin")
  R "/bin/dd if=/dev/rdisk0 bs=4096 skip=$((ALT - 4)) count=5 2>/dev/null" > "$W/tail.bin"
}
read_gpt
STATE=$(GPT state "$W/head.bin" "$W/tail.bin")
GPT show "$W/head.bin"
echo "GPT state: $STATE"

case "$STATE" in
stock|dualboot|replaced)
  if R /sbin/mount | grep -qE 'disk0s|disk1s'; then echo "a device volume is mounted in the ramdisk; unmount it first"; exit 1; fi
  TS=$(date +%Y%m%d-%H%M%S)
  cp "$W/head.bin" "$W/gpt_${STATE}_${TS}_head.bin"; cp "$W/tail.bin" "$W/gpt_${STATE}_${TS}_tail.bin"
  GPT build "$W/head.bin" clean "$W/new" --root-mib 3072
  if [ "$YES" != "--yes" ]; then
    echo; echo "WARNING: This ERASES THE WHOLE $NAME ($DEV) — every OS and all data — and installs legacy iOS only."
    echo "Recovery: restore latest supported iOS via Finder, iTunes, or Legacy iOS Kit."
    read -r -p "Type ERASE to continue: " ans; [ "$ans" = ERASE ] || { echo "cancelled"; exit 1; }
  fi
  # Trial write: put the same bytes back first, so a storage driver that refuses writes fails before the layout changes.
  tail -c 20480 "$W/tail.bin" | R "/bin/dd of=/dev/rdisk0 ibs=4096 obs=4096 seek=$((ALT - 4)) conv=notrunc 2>/dev/null"; R /bin/sync
  cp "$W/tail.bin" "$W/tail.before"; read_gpt; cmp -s "$W/tail.bin" "$W/tail.before" || { echo "TRIAL WRITE MISMATCH, layout not changed yet"; exit 1; }
  echo "trial write ok, writing the new layout"
  R "/bin/dd of=/dev/rdisk0 ibs=4096 obs=4096 seek=1 conv=notrunc 2>/dev/null" < "$W/new/primary.bin"
  R "/bin/dd of=/dev/rdisk0 ibs=4096 obs=4096 seek=$((ALT - 4)) conv=notrunc 2>/dev/null" < "$W/new/backup.bin"
  R /bin/sync
  read_gpt
  cmp -s <(tail -c +4097 "$W/head.bin" | head -c 20480) "$W/new/primary.bin" && cmp -s "$W/tail.bin" "$W/new/backup.bin" \
    || { echo "READ-BACK MISMATCH; old GPT is in $W/gpt_${STATE}_${TS}_*.bin. Do not reboot."; exit 1; }
  echo "clean GPT written and read back. Rebooting; then DFU -> DEVICE=$DEV ./boot-ssh.sh install -> DEVICE=$DEV ./flash-ios6.sh again."
  R /sbin/reboot || true
  exit 0;;
clean)
  if [ "$YES" != "--yes" ]; then
    read -r -p "Layout is ready on $NAME ($DEV). This formats both partitions and writes legacy iOS. Type ERASE to continue: " ans; [ "$ans" = ERASE ] || { echo "cancelled"; exit 1; }
  fi
  ;;
*) echo "unknown GPT layout; refusing"; exit 1;;
esac

NROOT=$(awk '/^root.tar/{sub("entries=","",$2); print $2}' "$IMG/manifest.txt")
NDATA=$(awk '/^data.tar/{sub("entries=","",$2); print $2}' "$IMG/manifest.txt")
R /bin/sh -s <<'EOF'
set -e
[ -c /dev/rdisk0s1 ] && [ -c /dev/rdisk0s2 ] || { echo "disk0s1/disk0s2 missing: reboot the ramdisk after run 1"; exit 1; }
if /bin/ls /dev/disk1s1 >/dev/null 2>&1; then echo "an APFS container is attached; reboot the ramdisk"; exit 1; fi
for m in /mnt1 /mnt2; do /sbin/umount $m 2>/dev/null || true; [ -d $m ] || /bin/mkdir $m; done
/bin/dd if=/dev/zero of=/dev/rdisk0s2 bs=1048576 count=8 2>/dev/null
/bin/dd if=/dev/zero of=/dev/rdisk0s1 bs=1048576 count=8 2>/dev/null
/sbin/newfs_hfs -s -v SkeuSE_Root /dev/rdisk0s2
/sbin/newfs_hfs -s -J -v Data /dev/rdisk0s1
/sbin/mount_hfs /dev/disk0s2 /mnt1
/sbin/mount_hfs /dev/disk0s1 /mnt2
EOF
echo "writing root.tar ($(du -h "$IMG/root.tar" | cut -f1))..."
gzip -1 -c "$IMG/root.tar" | R "cd /mnt1 && /usr/bin/gunzip -c | /usr/bin/tar --numeric-owner -xpf -"
echo "writing data.tar..."
gzip -1 -c "$IMG/data.tar" | R "cd /mnt2 && /usr/bin/gunzip -c | /usr/bin/tar --numeric-owner -xpf -"

R /bin/sh -s "$NROOT" "$NDATA" "$IDIOM" <<'EOF'
set -e
X='^\./(\.journal|\.journal_info_block|\.fseventsd|\.Trashes)(/|$)'
a=$(cd /mnt1 && /usr/bin/find . | /usr/bin/grep -vE "$X"| /usr/bin/wc -l)
b=$(cd /mnt2 && /usr/bin/find . | /usr/bin/grep -vE "$X"| /usr/bin/wc -l)
echo "root entries $a (tar $1), data entries $b (tar $2)"
[ "$a" -eq "$1" ] && [ "$b" -eq "$2" ] || { echo "ENTRY COUNT MISMATCH"; exit 1; }
chk() { v=$(/usr/bin/stat -f '%u:%g' "$1"); echo "  $1 $v"; [ "$v" = "$2" ] || { echo "WRONG OWNER (want $2)"; exit 1; }; }
chk /mnt1/sbin/launchd 0:0
chk /mnt1/System/Library/LaunchDaemons/com.apple.SpringBoard.plist 0:0
chk /mnt1/Applications 0:80
chk /mnt2/mobile 501:501
chk /mnt2/Keychains 64:0
chk /mnt2/wireless 25:25
C=/mnt1/System/Library/Caches/com.apple.dyld/dyld_shared_cache_armv7s
want() { v=$(/usr/bin/xxd -s $1 -l $2 -p $C); echo "  cache @$1: $v"; [ "$v" = "$3" ] || { echo "UNEXPECTED CACHE BYTES (want $3)"; exit 1; }; }
if [ "$3" = "pad" ]; then
  want 156475888 4 00207047                     # iPad 6.1.3 _sandbox_check
  want 156231416 4 0000a0e1                     # iPad 6.1.3 gettimeofday
  want 155453624 12 48f6b820c0f2b71078447047    # iPad 6.1.3 NXGetLocalArchInfo
  want 48822790 4 002000bf                      # iPad 6.1.3 SecTask
  want 2639952 2 0ad1                           # iPad 6.1.3 IOHIDLib
else
  want 47927670 1 40                            # iPhone 6.1.4 round 4 QuartzCore Shmem
  want 154776048 4 00207047                     # iPhone 6.1.4 round 5 _sandbox_check
  want 154531576 4 0000a0e1                     # iPhone 6.1.4 round 5 gettimeofday
  want 153753784 12 48f6b820c0f2b71078447047    # iPhone 6.1.4 round 6 NXGetLocalArchInfo
  want 48822790 4 002000bf                      # iPhone 6.1.4 round 6 SecTask
  want 2639952 2 0ad1                           # iPhone 6.1.4 round 6 IOHIDLib
fi
/usr/bin/grep -q '^/dev/disk0s1 /private/var hfs' /mnt1/private/etc/fstab || { echo "fstab is not the clean layout"; exit 1; }
/bin/sync
/sbin/umount /mnt2 && /sbin/umount /mnt1 && echo unmounted || { echo "umount failed; do NOT reboot"; exit 1; }
/bin/sync
for dev in /dev/rdisk0s2 /dev/rdisk0s1; do
  /sbin/fsck_hfs -n "$dev" || { echo "FSCK VERIFY FAILED on $dev"; exit 1; }
done
EOF
echo "Flashed $NAME ($DEV). Rebooting the ramdisk; then boot with DEVICE=$DEV ./boot-ios6.sh full"
R /sbin/reboot || true
