#!/bin/bash
# Double-click on the owner's Mac. The verified PS3 host key is already pinned.
set -euo pipefail
exec ssh -tt -o StrictHostKeyChecking=yes -o ClearAllForwardings=yes \
  -o ConnectTimeout=10 cell@cell-ai.local 'exec "$HOME/CELL_AI/bin/chat"'
