
## 2026-11-28 — Desktop takeover

### 1. STATE SNAPSHOT

WSL2 Ubuntu, user aldlinux, checkout /home/aldlinux/.hermes/projects/me3,
branch memory-layer, starting HEAD 505bfdef4c4c22aa15633800806ad6dc6bdc364e.
Pre-existing untracked paths: laya_router_use.py, laya_v1_PRECISION.md,
v5/, voxtral_jetson_SETUP.md. Benchmark sibling pinned at
eef79dd7a35edd1df27b7f8884e28c5a8e9754fc, transferred to
~/me4-rag-bench on the Pi via git archive. Pi installer started. No changes
to the voice modules, conversation memory tables, or environment flags.
Port 8000 and proxy port 8790 had no listener before installation.

### 2. DECISIONS & MEASUREMENTS

Default Windows sandbox returned Wsl/E_ACCESSDENIED for wsl.exe --list
--verbose. Desktop command escalation succeeded. BatchMode SSH from WSL
returned raspberrypi and jetson. Pi reported Python 3.13.5, tmux, and about
44 GB free. No nonempty ~/.config/crb/env was present at inspection.

### 3. OPEN ITEMS

1. Complete installation and reference smoke using benchmark
   scripts/install_pi.sh:1 and examples/baseline_adapter.py:430.
2. Implement the shared BM25 core and SSE adapter from
   examples/adapter_template.py:36 and verify all four endpoints.
3. Add mixed-format ingestion and voice MCP integration, then evaluate and
   rehearse. Start with pi/mcp_servers/voice_tools_mcp_server.py and
   pi/orchestration.py.

### 4. VERIFICATION COMMANDS

Run from WSL: git status --short; git rev-parse HEAD.
Run on the Pi:
    curl -fsS http://127.0.0.1:8000/health
    python3 -m sqlite3 "$HOME/voice-agent-tools/memory.db" "SELECT name FROM sqlite_schema WHERE name IN ('facts','turns');"
    systemctl --user is-active me3-local-audio.service
