#!/usr/bin/env bash
set -euo pipefail
umask 077

workspace="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo="${ME4_REPO:-$HOME/.hermes/projects/me3}"
data="${ME4_BENCHMARK_DATA:-$HOME/.local/share/me4-lightrag}"
adapter="${ME4_BENCHMARK_ADAPTER:-http://127.0.0.1:18012}"
output="$workspace/lightrag-benchmark-v2-rankings.jsonl"
tunnel=""
run_dir=""

cleanup() {
    if [[ -n "$tunnel" ]]; then kill "$tunnel" 2>/dev/null || true; fi
    if [[ -n "$run_dir" ]]; then rm -rf -- "$run_dir"; fi
}
trap cleanup EXIT

if [[ "${1:-}" == "--pi-tunnel" ]]; then
    adapter="http://127.0.0.1:18042"
    ssh -o BatchMode=yes -o ExitOnForwardFailure=yes -o ConnectTimeout=5 \
        -N -L 18042:127.0.0.1:8012 aldwinrpi4@192.168.5.12 &
    tunnel=$!
    for attempt in {1..12}; do
        if curl --fail --silent "$adapter/health" >/dev/null; then break; fi
        sleep 0.25
    done
    shift
fi

ME4_SHADOW_TEXT_MODEL="${1:-${ME4_SHADOW_TEXT_MODEL:-}}"
: "${ME4_SHADOW_TEXT_MODEL:?Set this to the chat model from the original comparison}"
export ME4_SHADOW_TEXT_MODEL
export ME4_SHADOW_PROXY="${ME4_SHADOW_PROXY:-https://openrouter.ai/api/v1}"
export ME4_REPO="$repo"

if [[ "${2:-}" == "--graph-modes" ]]; then
    output="$workspace/lightrag-benchmark-v2-graph-modes.jsonl"
    adapter=""
fi

if [[ -e "$output" ]]; then
    printf 'Results already exist at %s\n' "$output" >&2
    exit 1
fi
if [[ -n "$adapter" ]]; then
    curl --fail --silent --show-error --max-time 8 "$adapter/health" >/dev/null
fi

if [[ -z "${OPENROUTER_API_KEY:-}" ]]; then
    IFS= read -r -s -p 'OpenRouter API key: ' OPENROUTER_API_KEY
    printf '\n' >&2
fi
: "${OPENROUTER_API_KEY:?OpenRouter credential is required}"
export OPENROUTER_API_KEY

run_dir="$(mktemp -d)"
cp -a -- "${ME4_BENCHMARK_INDEX:-$data/ai221-full.LregAD/index}" "$run_dir/index"

if [[ "${2:-}" == "--graph-modes" ]]; then
    "$data/bin/python" "$workspace/lightrag_graph_modes.py" \
        --pages "$data/ai221-pages/pages" --index "$run_dir/index" \
        --cases "$workspace/lightrag-benchmark-v2-cases.json" | tee "$output"
    exit
fi

"$data/bin/python" "$repo/pi/me4_compare_retrieval.py" \
    --adapter "$adapter" --collection ai221-enriched \
    --pages "$data/ai221-pages/pages" --index "$run_dir/index" \
    --cases "$workspace/lightrag-benchmark-v2-cases.json" --jobs 1 |
    tee "$output"
