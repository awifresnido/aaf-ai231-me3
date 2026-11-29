#!/usr/bin/env bash
# Run on the Raspberry Pi. The CRB credential is loaded by its configured env file.
set -euo pipefail
umask 077

benchmark="${ME4_CRB_REPO:-$HOME/me4-rag-bench}"
pilot="${ME4_PILOT_DIR:-$HOME/me4-ai221-pilot.qn5sot}"
student="${1:-me4-official-bm25-baseline}"
adapter_port="${ME4_BASELINE_ADAPTER_PORT:-18013}"
adapter_url="http://127.0.0.1:$adapter_port"
export CRB_PROXY_PORT="${CRB_PROXY_PORT:-18790}"

cd "$benchmark"
test -f "${CRB_DATA:-$HOME/crb-data}/samples/class-v1.json"
if curl -fsS --max-time 2 "$adapter_url/health" >/dev/null 2>&1; then
    printf 'Adapter port %s already serves a process\n' "$adapter_port" >&2
    exit 1
fi
if [[ -z "${OPENROUTER_API_KEY:-}" ]]; then
    set -a
    source "$HOME/.config/crb/env"
    set +a
fi
: "${OPENROUTER_API_KEY:?The answer adapter requires its OpenRouter credential}"

work="$(mktemp -d)"
adapter_pid=""
cleanup() {
    if [[ -n "$adapter_pid" ]]; then
        kill "$adapter_pid" 2>/dev/null || true
        wait "$adapter_pid" 2>/dev/null || true
    fi
}
trap cleanup EXIT
cp -- "$pilot/document_rag.py" "$pilot/document_intake.py" "$work/"
sed "s|http://127.0.0.1:8790/v1/|http://127.0.0.1:$CRB_PROXY_PORT/v1/|g" \
    "$pilot/me4_adapter.py" > "$work/me4_adapter.py"
export ME4_DOCUMENT_DB="$work/benchmark.db"
unset ME4_BM25_RERANK ME4_FIGURE_RECALL ME4_VISION_MODEL
python3 "$work/me4_adapter.py" --port "$adapter_port" >"$work/adapter.log" 2>&1 &
adapter_pid=$!
printf 'Adapter log: %s\n' "$work/adapter.log"
for attempt in {1..15}; do
    if curl -fsS --max-time 2 "$adapter_url/health" >/dev/null 2>&1; then break; fi
    sleep 0.25
done
.venv/bin/crb check --official --adapter "$adapter_url"
.venv/bin/crb run --official --student "$student" --adapter "$adapter_url"
