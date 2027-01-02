#!/bin/bash
# Rebuild the staged legacy iOS rootfs for iPhone6,1 (default) or any A7 iPad (DEVICE=iPad4,1 ...).
set -euo pipefail
P=$(cd "$(dirname "$0")" && pwd); cd "$P"; W=work/rootfs; T=third_party/Skeuse/tools; PY=venv/bin/python
DEV=${DEVICE:-iPhone6,1}
BOARD=$(python3 -I device/profiles.py get "$DEV" board)
IDIOM=$(python3 -I device/profiles.py get "$DEV" idiom)
export THEOS=${THEOS:-$P/third_party/theos}

if [ "$IDIOM" = "pad" ]; then
  rm -f "$W/image_$BOARD/manifest.txt"
  [ -d "$W/ios6_ipad/System" ] && [ -s "$W/ios6_ipad_owners.json" ] || { echo "missing $W/ios6_ipad (extract iPad3,5 6.1.3 first)"; exit 1; }
  if [ "$BOARD" = "j85m" ] || [ "$BOARD" = "j86m" ] || [ "$BOARD" = "j87m" ]; then
    [ -d "$W/ios10_ipad_touchid/System" ] || { echo "missing $W/ios10_ipad_touchid (extract iPad_64bit_TouchID 10.2.1 first — never use non-TouchID fw for mini 3!)"; exit 1; }
    IOS10_DIR="$W/ios10_ipad_touchid"
  else
    [ -d "$W/ios10_ipad/System" ] || { echo "missing $W/ios10_ipad (extract iPad_64bit 10.2.1 first)"; exit 1; }
    IOS10_DIR="$W/ios10_ipad"
  fi
  DDIR="work/device/$BOARD"
  mkdir -p "$DDIR"
  device/build.sh "$DDIR/libA5sTouch.dylib"
  $PY - <<PY
import json, tarfile
with tarfile.open("release/skeuse-overlay.tar") as t:
    man = json.load(t.extractfile("manifest.json"))
    e = next(x for x in man["entries"] if x["p"] == "usr/lib/libSkeuSECompat.dylib")
    open("$DDIR/libSkeuSECompat.dylib", "wb").write(t.extractfile(f"blobs/{e['blob']}").read())
PY
  rm -rf "$DDIR/gpu"; COMPAT_DYLIB="$P/$DDIR/libSkeuSECompat.dylib" $PY device/build_gpu.py "$IOS10_DIR" "$DDIR/gpu"
  rm -rf "$DDIR/camera"; $PY device/build_camera.py "$IOS10_DIR" "$DDIR/camera" "$DEV"
  rm -rf "$DDIR/video"; VIDEO_ALSO_H4=1 $PY device/build_video.py "$IOS10_DIR" "$W/ios6_ipad" "$DDIR/video"
  mkdir -p "$DDIR/web"; $PY device/build_web.py "$DDIR/web"; $PY device/build_safari.py "$DDIR/libSkeuSECompat.dylib" "$DDIR/web"
  if [ "${NO_APPLEID:-0}" != "1" ]; then
    rm -rf "$DDIR/appleid"; $PY device/ipad/build_appleid.py --ios10 "$IOS10_DIR" --out "$DDIR/appleid"
  fi
  $PY device/ipad/port_rootfs_ipad.py --model "$DEV" --ios6 "$W/ios6_ipad" --ios6-owners "$W/ios6_ipad_owners.json" \
      --ios10 "$IOS10_DIR" --stage "$W/stage_$BOARD" --owners "$W/owners_$BOARD.json" --device-dir "$DDIR"
  $PY $T/build_flash_image.py --no-jb --staging "$P/$W/stage_$BOARD" --owners "$P/$W/owners_$BOARD.json" \
      --stock-mount "$P/$W/ios6_ipad" --stock-owners "$P/$W/ios6_ipad_owners.json" --out "$P/$W/image_$BOARD"
  if [ "${NO_JB:-0}" != "1" ]; then
    $PY device/ipad/build_jb_bootstrap.py --stage "$P/$W/stage_$BOARD" --out "$P/work/jb/out_$BOARD" --merge-image "$P/$W/image_$BOARD"
  fi
  echo "iPad rootfs image ready at $W/image_$BOARD for $DEV ($BOARD)"
  exit 0
fi

# ---- Upstream iPhone 5s (iPhone6,1 / n51ap) build path ----
rm -f $W/image/manifest.txt   # written last: without it the image counts as unfinished
[ -s $W/ios6_owners.json ] || { rm -rf $W/ios6; $PY tools/extract_ios6.py; $PY $T/hfsx.py extract $W/ios6.dmg $W/ios6 $W/ios6_owners.json; }
sys10() { # IPSW NAME: unpack the iOS 10.2.1 system image
  [ -f "$W/$2.done" ] && return; rm -rf "$W/$2"
  $PY - "$1" "$W/$2.dmg" <<'PY'
import plistlib, shutil, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    n = plistlib.loads(z.read("BuildManifest.plist"))["BuildIdentities"][0]["Manifest"]["OS"]["Info"]["Path"]; print("system image", n)
    with z.open(n) as s, open(sys.argv[2], "wb") as d: shutil.copyfileobj(s, d, 1 << 22)
PY
  $PY $T/hfsx.py extract "$W/$2.dmg" "$W/$2" | tail -1; rm -f "$W/$2.dmg"; touch "$W/$2.done"; }
sys10 ipsw/iPhone8,4_10.2.1_14D27.ipsw ios10_se & a=$!
sys10 ipsw/iPhone6,1_10.2.1_14D27.ipsw ios10_5s & b=$!
wait $a; wait $b
$PY $T/overlay.py apply --overlay release/skeuse-overlay.tar --ios6 $W/ios6 --ios10 $W/ios10_se --stage $W/stage --owners $W/owners.json
mkdir -p work/device; device/build.sh work/device/libA5sTouch.dylib
rm -rf work/device/gpu; $PY device/build_gpu.py $W/ios10_5s work/device/gpu
rm -rf work/device/camera; $PY device/build_camera.py $W/ios10_5s work/device/camera
rm -rf work/device/video; $PY device/build_video.py $W/ios10_5s $W/stage work/device/video
rm -rf work/device/cellular; device/build_cellular.sh $W/stage work/device/cellular
device/build_touchid.sh $W/ios10_5s work/device/touchid
mkdir -p work/device/web; $PY device/build_web.py work/device/web; $PY device/build_safari.py $W/stage/usr/lib/libSkeuSECompat.dylib work/device/web
$PY tools/port_rootfs_5s.py --stage $W/stage --ios10 $W/ios10_5s --owners $W/owners.json
cp $W/ios6/usr/lib/dyld $W/stage/usr/lib/dyld   # Apple's original: the 16K-page patch is not needed with 4K pages
$PY -I tools/cache_4k_5s.py $W/stage/System/Library/Caches/com.apple.dyld/dyld_shared_cache_armv7s $W/ios6/System/Library/Caches/com.apple.dyld/dyld_shared_cache_armv7s
$PY $T/build_flash_image.py --no-jb --staging "$P/$W/stage" --owners "$P/$W/owners.json" --stock-mount "$P/$W/ios6" --stock-owners "$P/$W/ios6_owners.json" --out "$P/$W/image"
