#!/usr/bin/env bash
set -e
INSTALL_DIR="$HOME/.local/lib/codex-usage-indicator"
BIN_DIR="$HOME/.local/bin"

sudo apt-get update -qq
sudo apt-get install -y -qq python3 python3-gi gir1.2-appindicator3-0.1 gir1.2-notify-0.7 zstd
mkdir -p "$INSTALL_DIR" "$BIN_DIR"
cp codex_indicator.py codex_usage.py dashboard.py "$INSTALL_DIR/"
cp -r dashboard "$INSTALL_DIR/"
cat > "$BIN_DIR/codex-usage" << 'EOF'
#!/usr/bin/env bash
trap '' HUP
nohup /usr/bin/python3 "$HOME/.local/lib/codex-usage-indicator/codex_indicator.py" "$@" >/dev/null 2>&1 </dev/null &
EOF
chmod +x "$BIN_DIR/codex-usage"
cat > "$BIN_DIR/codex-usage-dashboard" << 'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 "$HOME/.local/lib/codex-usage-indicator/dashboard.py" "$@"
EOF
chmod +x "$BIN_DIR/codex-usage-dashboard"
echo "✓ Встановлено. Запуск: codex-usage"
echo "  Вебпанель: codex-usage-dashboard"
echo "  Автозапуск не налаштовано."
