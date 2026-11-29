#!/usr/bin/env bash
# Point direct document turns at a tested collection, or restore previous settings.
set -euo pipefail
action="${1:?Pass a demo collection ID, or restore}"
dropin="$HOME/.config/systemd/user/me3-local-audio.service.d"
settings="$dropin/99-me4-demo-collection.conf"
envfile="$HOME/me4-demo/voice-collection.env"
if [[ "$action" == restore ]]; then
    rm -f -- "$settings" "$envfile"
else
    [[ "$action" =~ ^[a-f0-9]{32}$ ]]
    curl -fsS --max-time 4 "http://127.0.0.1:8014/status?collection=$action" |
        python3 -c 'import json,sys; assert json.load(sys.stdin)["records"] > 0, "No indexed evidence"'
    mkdir -p "$dropin"
    printf 'ME4_VOICE_ADAPTER_PORT=8014\nME4_VOICE_COLLECTION=%s\n' "$action" >"$envfile.tmp"
    mv -- "$envfile.tmp" "$envfile"
    printf '[Service]\nEnvironmentFile=%s\n' "$envfile" >"$settings.tmp"
    mv -- "$settings.tmp" "$settings"
fi
systemctl --user daemon-reload
systemctl --user restart me3-local-audio.service
systemctl --user is-active me3-local-audio.service
