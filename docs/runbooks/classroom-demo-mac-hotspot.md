# Classroom demo: Pi, Jetson, MacBook and hotspot

This is a reproducibility checklist for the configuration inspected on 13–14 November 2026. A full classroom rehearsal remains necessary; successful health checks at home do not establish that the venue's hotspot, VPN, power or remote services will work there.

## What must travel

- Pi and power supply, JOUNIVO USB speakerphone, Jetson and power supply, MacBook, hotspot phone, Ethernet switch, three Ethernet cables, and a compatible Mac Ethernet adapter if needed.
- Connect all three computers to the switch. Pi `192.168.5.12/24` and Jetson `192.168.5.11/24` have static addresses and no wired gateway; both profiles are set to autoconnect. Give the Mac a unique address such as `192.168.5.10` with subnet mask `255.255.255.0`, provided it is unused; leave its Ethernet router/gateway blank. Check for conflicts before assigning it. Do not assume a switch supplies DHCP.
- The Mac is for SSH and the dashboard. The ThinkPad is not required for the dashboard tunnel. The Pi itself connects to the SHARC VPN and owns the DGX TTS tunnel; a Mac SSH tunnel does not replace them.
- Active speech recognition was Deepgram, which needs internet. The Laya router and small model were running on the Jetson; the selected DGX TTS service needs the Pi VPN and remote service. Other cloud tools may also require internet and valid credentials. The current run is not offline-capable.

## Before leaving

1. Confirm the Pi can join the intended phone hotspot for internet while its Ethernet connection remains active. The Mac reaches the Pi over the wired switch and does not need to join the hotspot for the dashboard. Verify the Pi still routes remote traffic through Wi-Fi and reaches the Jetson over Ethernet.
   The saved `vivo V29` hotspot profile was verified with autoconnect enabled and priority 100 on 14 November. A Wi-Fi outage can cause the Pi to fall back to another saved network; inspect the active connection when rehearsing recovery.
2. Ensure the Mac has a working SSH login for `aldwinrpi4` on the Pi. The ThinkPad's `rpi4` SSH alias and private key are not automatically available on the Mac. Set up a Mac-specific SSH key in advance or verify password login; verify the Pi's host-key fingerprint through a trusted channel. Do not copy credentials into Git or share them in chat.
3. Confirm the Pi VPN profile, authentication, remote DGX access, Deepgram, and any demo-specific cloud/tool credentials are still valid. Confirm the Pi and Jetson user services start after a reboot. As inspected, Pi bot/dashboard/TTS tunnel and Jetson Laya/Llama were enabled with user lingering. Jetson Whisper was disabled and the current Pi ASR selection was Deepgram.
4. Back up the current Pi and Jetson configurations, local application changes, and required data securely. Git does not contain private credentials or necessarily all live changes. The deployed audio configuration and limitations are recorded in `audio-handover-20261113.md`.

## At the classroom

1. Power the Jetson and Pi; connect the Pi, Jetson and Mac to the Ethernet switch. Connect the speakerphone to the Pi and join the Pi to the hotspot. On the Mac set the Ethernet address to the rehearsed unused address and subnet mask, leaving the Ethernet router/gateway blank.
2. On the Pi terminal, check the wired and hotspot addresses:

   ```bash
   ip -4 -br address
   ```

   `eth0` should retain `192.168.5.12/24`; `wlan0` should have a hotspot-assigned IPv4 address. The Mac should use the Pi's **Ethernet** address, not its hotspot address.
3. On the Pi start the pipeline:

   ```bash
   ~/voice-agent/me3-start.sh --pi
   ```

   The VPN may ask for the Pi user's sudo password. The script starts/checks the Pi's VPN, DGX TTS tunnel, audio and dashboard. The bot may autostart before the TTS tunnel is ready; if speech fails at startup, run the script once the network is up and check the log. Its default `ME3_REQUIRE_JETSON=0` skips Jetson checks, so a successful startup is not a full dependency check.
4. On the Pi, verify the two Jetson endpoints and the Pi's TTS tunnel and dashboard:

   ```bash
   curl -fsS --max-time 3 http://192.168.5.11:8083/health
   curl -fsS --max-time 3 http://192.168.5.11:8084/health
   curl -fsS --max-time 3 http://127.0.0.1:18002/health
   curl -fsS --max-time 3 http://127.0.0.1:9010/api/state > /dev/null && echo 'Dashboard ready'
   ```

   An HTTP health response does not prove speech recognition, tool access, output audio, or a full end-to-end request. If Laya or Llama fails, check the Ethernet link and Jetson user services. The optional `ME3_REQUIRE_JETSON=1` script mode also requires the Jetson Whisper service, which was disabled in the inspected configuration even though Deepgram was selected.
5. On the Mac, open the dashboard tunnel over Ethernet:

   ```bash
   ssh -N -o ExitOnForwardFailure=yes -L 9010:127.0.0.1:9010 aldwinrpi4@192.168.5.12
   ```

   Keep the terminal open and browse to `http://localhost:9010`. If an SSH key is needed, use `ssh -i /path/to/mac_key ...`. If local port 9010 is occupied, use `-L 9011:127.0.0.1:9010` and open `http://localhost:9011`. The `rpi4` alias from the ThinkPad only works on the Mac after it is configured there.
6. Perform a complete voice test: a normal question, a Jetson-routed request, an intended tool action, a longer response, and an interruption. Check the dashboard. Confirm any external destination or demo service is reachable. Test at the intended speaker volume and classroom noise level.

For troubleshooting on the Pi:

```bash
systemctl --user --no-pager status me3-local-audio me3-dashboard me3-dgx-tts-tunnel
tail -n 100 ~/voice-agent/me3-local-audio.log
ip route get 10.153.60.233
```

Logs may contain conversation and tool output. Avoid sharing them publicly without review. A VPN route or running service is not by itself an end-to-end success. The last known echo test showed limited cancellation, and the RMS barge-in bypass was disabled; verify interruption and near-end speech at the venue.
