#!/bin/bash
# Run in the dedicated project directory on the Linux builder.
set -euo pipefail
cd "$(dirname "$0")/.."
source configs/versions.env
name=${CELL_BUILDER:-cell-ai-stage01}
volume="${name}-work"
image=${CELL_TOOLCHAIN_IMAGE:-$BASE}
docker run -d --name "$name" --label project=cell-ai-stage01 \
  --cpus=1.5 --cpu-shares=256 --memory=1536m --memory-swap=1792m --pids-limit=384 \
  --security-opt=no-new-privileges --mount "type=bind,src=$PWD,dst=/project,readonly" \
  --mount "type=volume,src=$volume,dst=/work" \
  --workdir /project "$image" sleep infinity
if [[ -z ${CELL_TOOLCHAIN_IMAGE:-} ]]; then docker exec "$name" bash /project/scripts/tools.sh; fi
