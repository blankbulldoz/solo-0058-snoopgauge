#!/usr/bin/env bash
# 同刻换序回归族核对的仓库入口。
# 完整说明见 ordering_lab/ORDERING_ANALYSIS.md；等价命令：python3 -m ordering_lab
set -euo pipefail
cd "$(dirname "$0")"
exec python3 -m ordering_lab "$@"
