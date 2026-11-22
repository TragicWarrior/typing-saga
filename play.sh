#!/usr/bin/env bash
# play.sh: boot Typing Saga in VICE (NTSC, stock C64, 1541).
#
#   ./play.sh [DISK]              play the disk (default build/typingsaga.d64)
#   ./play.sh --slow [DISK]       no Epyx FastLoad cartridge
#   ./play.sh --mouse [DISK]      1351 mouse in control port 1
#   ./play.sh --printer [DISK]    device 4 text file under build/print/
#   ./play.sh --positional [DISK] positional keymap (closest to a real C64)
#
# The default keymap is VICE's own (symbolic). A real machine does not
# need either flag: PC mode is a position table inside the program.
# If Epyx_FastLoad_1984_v3.crt is in the repo root it is used unless
# --slow is given. FASTLOAD_CRT=path picks another file.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
X64="${X64:-x64sc}"

slow=0
mouse=0
printer=0
positional=0
disk=""
for arg in "$@"; do
    case "$arg" in
        --slow) slow=1 ;;
        --mouse) mouse=1 ;;
        --printer) printer=1 ;;
        --positional) positional=1 ;;
        -h|--help) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        -*) echo "play.sh: unknown option $arg" >&2; exit 2 ;;
        *) disk="$arg" ;;
    esac
done
disk="${disk:-$HERE/build/typingsaga.d64}"
if [ ! -f "$disk" ]; then
    echo "play.sh: no disk at $disk (make builds one)" >&2
    exit 1
fi

args=(-ntsc +confirmonexit -drive8truedrive)
if [ "$positional" = 1 ]; then
    args+=(-keymap 1)
fi
if [ "$mouse" = 1 ]; then
    # VICE 3.x device 3 on a control port is "Mouse (1351)".
    args+=(-controlport1device 3)
fi
if [ "$printer" = 1 ]; then
    mkdir -p "$HERE/build/print"
    # -device4 1 selects the filesystem printer. On VICE 3.9 that
    # printer stays off the IEC bus until -iecdevice4, so CHKOUT
    # reports device not present.
    args+=(
        -device4 1
        -iecdevice4
        -pr4drv ascii
        -pr4output text
        -pr4txtdev 0
        -prtxtdev1 "$HERE/build/print/device4.txt"
    )
fi

crt="${FASTLOAD_CRT:-$HERE/Epyx_FastLoad_1984_v3.crt}"
if [ "$slow" = 0 ] && [ -f "$crt" ]; then
    # The cartridge has to come first. Autostart cannot type LOAD past
    # its banner, so the keyboard buffer does it.
    exec "$X64" -cartcrt "$crt" "${args[@]}" \
        -8 "$disk" -keybuf 'load"*",8,1\nrun\n'
fi
exec "$X64" "${args[@]}" -autostartprgmode 1 "$disk"
