#!/usr/bin/env bash
pkill -f "$HOME/.local/lib/codex-usage-indicator/codex_indicator.py" 2>/dev/null || true
pkill -f "$HOME/.local/lib/codex-usage-indicator/dashboard.py" 2>/dev/null || true
rm -rf "$HOME/.local/lib/codex-usage-indicator" /tmp/codex-usage-icons
rm -f "$HOME/.local/bin/codex-usage" "$HOME/.local/bin/codex-usage-dashboard"
echo "✓ Codex Usage Indicator видалено"
