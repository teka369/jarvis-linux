#!/usr/bin/env bash
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "$0")" && pwd)"
VENV="$HOME/.local/share/jarvis-linux/venv"
BIN="$HOME/.local/bin"
CFG="$HOME/.config/jarvis-linux"

echo "==> Instalando Jarvis en $VENV"
mkdir -p "$VENV" "$BIN" "$CFG" "$HOME/.local/share/applications"

python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install -r "$ROOT/requirements.txt"

SITE="$("$VENV/bin/python" -c 'import site; print(site.getsitepackages()[0])')"
if ! "$VENV/bin/python" -c 'from PySide6 import QtWidgets' 2>/dev/null; then
  "$VENV/bin/python" -m pip install 'PySide6-Essentials>=6.6'
fi

cat > "$BIN/jarvis" <<EOF
#!/usr/bin/env bash
exec "$VENV/bin/python" -I -m jarvis "\$@"
EOF
chmod +x "$BIN/jarvis"

echo "$ROOT" > "$SITE/jarvis-linux.pth"

if [[ ! -f "$CFG/.env" ]]; then
  cp "$ROOT/.env.example" "$CFG/.env"
fi
if [[ ! -f "$CFG/config.yaml" ]]; then
  cp "$ROOT/config.example.yaml" "$CFG/config.yaml"
fi
chmod 600 "$CFG/.env"

cp "$ROOT/packaging/jarvis.desktop" "$HOME/.local/share/applications/jarvis.desktop"
sed -i "s|^Exec=jarvis |Exec=$BIN/jarvis |" "$HOME/.local/share/applications/jarvis.desktop" || true

mkdir -p "$HOME/.config/systemd/user"
cp "$ROOT/systemd/jarvis.service" "$HOME/.config/systemd/user/jarvis.service"
cp "$ROOT/systemd/jarvis-ui.service" "$HOME/.config/systemd/user/jarvis-ui.service"
systemctl --user daemon-reload || true

echo
echo "Listo."
echo "Vista previa:        jarvis preview"
echo "Voz local opcional:  jarvis setup-voice && jarvis listen"
echo "Integración:         jarvis adapt"
echo "Avatar:              jarvis ui"
echo "Atajo KDE:           $BIN/jarvis trigger   (Meta+Shift+J)"
echo "Autostart UI:        systemctl --user enable --now jarvis-ui.service"
