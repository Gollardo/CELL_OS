#!/bin/bash
# Bounded session. Use --jsonl to keep one model across requests.
set -euo pipefail
cd "$(dirname "$0")/.."
exec build/qwen-coder/tokenizer-env/bin/python -B qwen/stream/agent.py "$@"
