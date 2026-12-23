#!/bin/sh
# IRONCLAD installer for Linux. Builds a private virtualenv, installs the CLI,
# optionally installs a systemd unit, and creates the bootstrap token.
#
# Usage:
#   ./scripts/install.sh                 # user install in ~/.local
#   ./scripts/install.sh --system        # system install (needs root)
#   PREFIX=/opt/ironclad ./scripts/install.sh
#   NO_START=1 ./scripts/install.sh      # prepare files, do not start the service
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PREFIX=${PREFIX:-"$HOME/.local"}
SYSTEM=0
for arg in "$@"; do
  case "$arg" in
    --system) SYSTEM=1; PREFIX=${PREFIX_SYSTEM:-/opt/ironclad} ;;
    --prefix=*) PREFIX=${arg#--prefix=} ;;
    -h|--help)
      sed -n '2,9p' "$0"
      exit 0
      ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

if [ "$SYSTEM" = "1" ] && [ "$(id -u)" != "0" ]; then
  echo "system install needs root. Re-run with sudo, or omit --system." >&2
  exit 1
fi

command -v python3 >/dev/null 2>&1 || { echo "python3 is required" >&2; exit 1; }
PYTHON=${PYTHON:-python3}
if ! "$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Python 3.11 or newer is required" >&2
  exit 1
fi

LIB="$PREFIX/lib/ironclad"
VENV="$LIB/venv"
BIN="$PREFIX/bin"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/ironclad"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/ironclad"
RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/ironclad"

if [ "$SYSTEM" = "1" ]; then
  CONFIG_DIR=/etc/ironclad
  DATA_DIR=/var/lib/ironclad
  RUNTIME_DIR=/run/ironclad
fi

echo "IRONCLAD installer"
echo "  prefix:  $PREFIX"
echo "  config:  $CONFIG_DIR"
echo "  data:    $DATA_DIR"
echo "  restic:  ${RESTIC_BIN:-auto-detected}"

mkdir -p "$LIB" "$BIN" "$CONFIG_DIR" "$DATA_DIR" "$RUNTIME_DIR"
chmod 700 "$CONFIG_DIR" "$DATA_DIR" "$RUNTIME_DIR"

echo "Creating virtualenv…"
"$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip wheel
echo "Installing IRONCLAD…"
"$VENV/bin/python" -m pip install --quiet "$ROOT"

SITE=$("$VENV/bin/python" -c 'import site; print(site.getsitepackages()[0])')
if [ -d "$ROOT/frontend/dist" ]; then
  echo "Installing dashboard…"
  rm -rf "$SITE/ironclad/webui"
  cp -r "$ROOT/frontend/dist" "$SITE/ironclad/webui"
fi

ln -sf "$VENV/bin/ironclad" "$BIN/ironclad"
echo "CLI installed at $BIN/ironclad"

if [ ! -x "${RESTIC_BIN:-}" ] && ! command -v restic >/dev/null 2>&1 && [ ! -x "$ROOT/.tools/restic" ]; then
  echo "WARNING: restic is not installed. IRONCLAD will report CRITICAL until it is."
  echo "         Install restic 0.20.0+ and set IRONCLAD_RESTIC_BIN if it is not on PATH."
fi

IRONCLAD_CONFIG_DIR="$CONFIG_DIR" IRONCLAD_DATA_DIR="$DATA_DIR" IRONCLAD_RUNTIME_DIR="$RUNTIME_DIR" \
  "$BIN/ironclad" init-auth >/dev/null
echo "Bootstrap token created at $CONFIG_DIR/api_token (mode 0600)."

if command -v systemctl >/dev/null 2>&1; then
  UNIT_NAME=ironclad.service
  if [ "$SYSTEM" = "1" ]; then
    UNIT_DIR=/etc/systemd/system
  else
    UNIT_DIR=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
  fi
  mkdir -p "$UNIT_DIR"
  sed \
    -e "s|@VENV@|$VENV|g" \
    -e "s|@CONFIG@|$CONFIG_DIR|g" \
    -e "s|@DATA@|$DATA_DIR|g" \
    -e "s|@RUNTIME@|$RUNTIME_DIR|g" \
    -e "s|@USER@|$(id -un)|g" \
    "$ROOT/packaging/ironclad.service.in" > "$UNIT_DIR/$UNIT_NAME"
  chmod 644 "$UNIT_DIR/$UNIT_NAME"
  echo "systemd unit written to $UNIT_DIR/$UNIT_NAME"

  if [ "${NO_START:-0}" != "1" ]; then
    if [ "$SYSTEM" = "1" ]; then
      systemctl daemon-reload
      systemctl enable --now ironclad.service
      echo "Service started. Check: systemctl status ironclad"
    else
      systemctl --user daemon-reload
      systemctl --user enable --now ironclad.service
      echo "Service started. Check: systemctl --user status ironclad"
      echo "Enable timers after logout with: loginctl enable-linger $USER"
    fi
  fi
else
  echo "systemd not found. Start the API manually with:"
  echo "  IRONCLAD_CONFIG_DIR=$CONFIG_DIR IRONCLAD_DATA_DIR=$DATA_DIR $BIN/ironclad serve"
fi

echo
echo "Next steps:"
echo "  1. Read the token: cat $CONFIG_DIR/api_token"
echo "  2. Open http://127.0.0.1:8742 and sign in."
echo "  3. Create a mode-0600 restic password file, then add a repository."
echo "  4. Run a backup, verify it, and run a restore drill before you trust it."
