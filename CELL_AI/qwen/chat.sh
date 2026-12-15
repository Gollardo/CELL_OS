#!/bin/bash
# Keep one model copy for a sequence of independent, short prompts.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${CELL_PS3_HOST:?Set CELL_PS3_HOST first}"
python=build/qwen-coder/tokenizer-env/bin/python
test -x "$python"
test -f build/qwen-coder/tokenizer.json
mode=${QWEN_BACKEND:-expanded}
case "$mode" in
    expanded) file=build/qwen-expand/expanded ;;
    scalar|optimized|spu) file=build/qwen-coder/$mode ;;
    *) echo "Unsupported QWEN_BACKEND" >&2; exit 2 ;;
esac
test -f "$file"
if [[ -z ${CELL_QWEN_DIR:-} ]]; then
    echo "Передаю проверенные веса Qwen на PS3 (988 МБ)." >&2
    CELL_QWEN_DIR=$(bash qwen/stage.sh upload)
    export CELL_QWEN_DIR
    cleanup() {
        bash qwen/stage.sh cleanup "$CELL_QWEN_DIR" ||
            echo "Проверьте временный каталог. Команда очистки    bash qwen/stage.sh cleanup $CELL_QWEN_DIR" >&2
    }
    trap cleanup EXIT
fi
answer() {
    "$python" -B qwen/ask.py --backend "$mode" --limit "${QWEN_LIMIT:-8}" -- "$1"
}
if (($#)); then
    answer "$*"
else
    echo "Qwen Coder · вопросы независимы · пустая строка завершает сеанс"
    while IFS= read -r -p '> ' task && [[ -n $task ]]; do
        answer "$task"
    done
fi
