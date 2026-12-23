#!/bin/sh
# Remove IRONCLAD binaries and units. Data, configuration and restic
# repositories are NOT deleted. Remove them yourself after you take a final backup.
set -eu

PREFIX=${PREFIX:-"$HOME/.local"}
SYSTEM=0
for arg in "$@"; do
  case "$arg" in
    --system) SYSTEM=1; PREFIX=${PREFIX_SYSTEM:-/opt/ironclad} ;;
    --prefix=*) PREFIX=${arg#--prefix=} ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

if [ "$SYSTEM" = "1" ]; then
  UNIT=/etc/systemd/system/ironclad.service
  if [ -f "$UNIT" ]; then
    systemctl disable --now ironclad.service || true
    rm -f "$UNIT"
    systemctl daemon-reload
  fi
  rm -rf "$PREFIX/lib/ironclad"
  rm -f "$PREFIX/bin/ironclad"
else
  UNIT=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/ironclad.service
  if [ -f "$UNIT" ]; then
    systemctl --user disable --now ironclad.service || true
    rm -f "$UNIT"
    systemctl --user daemon-reload
  fi
  rm -rf "$PREFIX/lib/ironclad"
  rm -f "$PREFIX/bin/ironclad"
fi

echo "IRONCLAD binaries and units removed."
echo "Kept: configuration, data directory and all restic repositories."
