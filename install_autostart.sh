#!/usr/bin/env bash
set -euo pipefail
ROOT="/workspace/shopee_assistant"
mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/shopee-assistant.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Shopee Scheduled Assistant
Comment=Open scheduled Shopee product pages for manual checkout
Exec=/usr/bin/python3 $ROOT/app.py --config $ROOT/config.json
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
echo "Autostart entry installed. It runs only while the Box desktop session is active."