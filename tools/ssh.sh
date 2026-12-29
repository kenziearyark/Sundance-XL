# sourced: R CMD... runs CMD on the device's SSH ramdisk (localhost:2242, root/alpine).
_SSH_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
K=${KIT:-$_SSH_ROOT/third_party/Legacy-iOS-Kit}
[ -x "$K/bin/linux/x86_64/sshpass" ] || K=$HOME/Legacy-iOS-Kit
B=$K/bin/linux/x86_64
R() {
  if ! ss -ltn | grep -q ':2242 '; then
    local u=""
    # Prefer exact bcdDevice for iPhone 5s (0601), then iPad USB PID (12ab), then any single non-DFU/non-recovery Apple iOS device.
    if [ "${DEVICE:-iPhone6,1}" = "iPhone6,1" ]; then
      u=$(for d in /sys/bus/usb/devices/*; do [ "$(cat "$d/idVendor" 2>/dev/null)" = 05ac ] && [ "$(cat "$d/bcdDevice" 2>/dev/null)" = 0601 ] && cat "$d/serial"; done | head -1 || true)
    else
      u=$(for d in /sys/bus/usb/devices/*; do
            [ "$(cat "$d/idVendor" 2>/dev/null)" = 05ac ] || continue
            [ "$(cat "$d/idProduct" 2>/dev/null)" = 12ab ] && cat "$d/serial" 2>/dev/null
          done | head -1 || true)
    fi
    if [ -z "$u" ]; then
      u=$(for d in /sys/bus/usb/devices/*; do
            [ "$(cat "$d/idVendor" 2>/dev/null)" = 05ac ] || continue
            case "$(cat "$d/idProduct" 2>/dev/null)" in 129*|12a*) cat "$d/serial" 2>/dev/null;; esac
          done | head -1 || true)
    fi
    [ -n "$u" ] || return 1
    setsid iproxy -s 127.0.0.1 -u "$u" 2242:22 >/dev/null 2>&1 </dev/null & sleep 1
  fi
  SSHPASS=alpine "$B/sshpass" -e ssh -F /dev/null -p 2242 -o ConnectTimeout=5 -o ServerAliveInterval=15 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
    -o IdentitiesOnly=yes -o PreferredAuthentications=password -o HostKeyAlgorithms=+ssh-rsa root@127.0.0.1 "$@"
}
