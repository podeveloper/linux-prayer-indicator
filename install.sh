#!/usr/bin/env bash
# Linux Prayer Indicator — installer
#
# Checks system dependencies, then installs the package into your user site
# via pipx (preferred) or pip --user, and registers an autostart entry plus a
# systemd --user unit so the indicator launches on login.

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
SYSTEMD_USER_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/prayer-indicator"

echo "==> Checking system packages (PyGObject + AppIndicator + libnotify)"
required_pkgs=(
    python3-gi
    gir1.2-ayatanaappindicator3-0.1
    gir1.2-notify-0.7
    libnotify-bin
)
missing=()
for pkg in "${required_pkgs[@]}"; do
    if ! dpkg -s "$pkg" >/dev/null 2>&1; then
        missing+=("$pkg")
    fi
done
if (( ${#missing[@]} > 0 )); then
    echo "Missing system packages: ${missing[*]}"
    echo "Install them with:"
    echo "  sudo apt install ${missing[*]}"
    exit 2
fi

echo "==> Installing the Python package"
if command -v pipx >/dev/null 2>&1; then
    pipx install --system-site-packages --force "$REPO_DIR"
    BIN="$HOME/.local/bin/prayer-indicator"
else
    echo "(pipx not found, falling back to 'pip install --user')"
    python3 -m pip install --user --upgrade "$REPO_DIR"
    BIN="$HOME/.local/bin/prayer-indicator"
fi

if [[ ! -x "$BIN" ]]; then
    echo "Warning: $BIN not found on PATH. Make sure ~/.local/bin is in your PATH."
fi

echo "==> Installing default config (only if missing)"
mkdir -p "$CONFIG_DIR"
if [[ ! -f "$CONFIG_DIR/config.toml" ]]; then
    cp "$REPO_DIR/examples/config.toml" "$CONFIG_DIR/config.toml"
    echo "    wrote $CONFIG_DIR/config.toml"
else
    echo "    keeping existing $CONFIG_DIR/config.toml"
fi

echo "==> Installing XDG autostart entry"
mkdir -p "$AUTOSTART_DIR"
sed "s|@BIN@|$BIN|g" "$REPO_DIR/packaging/prayer-indicator.desktop" \
    > "$AUTOSTART_DIR/prayer-indicator.desktop"

echo "==> Installing systemd --user unit"
mkdir -p "$SYSTEMD_USER_DIR"
sed "s|@BIN@|$BIN|g" "$REPO_DIR/packaging/prayer-indicator.service" \
    > "$SYSTEMD_USER_DIR/prayer-indicator.service"

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || true
fi

cat <<EOF

==> Done.

Start now:
  systemctl --user start prayer-indicator         # via systemd
  # or directly:
  $BIN

Enable on login (already done via autostart .desktop; systemd is optional):
  systemctl --user enable --now prayer-indicator

Stop / remove:
  systemctl --user stop prayer-indicator
  rm $AUTOSTART_DIR/prayer-indicator.desktop
  pipx uninstall linux-prayer-indicator     # if installed with pipx
EOF
