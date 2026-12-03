#!/usr/bin/env bash
# 听栅 incident 交班诊断一键复放：重新生成对照输入、对照报告与凭据，并跑内置自检。
# 用法：bash diagnosis/replay.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT}"

python3 -m compileall -q snoopgauge
python3 -I diagnosis/replay_diagnosis.py

cat <<'TIP'

下一步（可选）用 HTTP 工作台逐项核对：
  python3 -m snoopgauge --port 8846
  # 浏览器打开 http://127.0.0.1:8846 → 编辑/导入 → 选择 diagnosis/inputs/ 下任一 JSON
  # 命令行：
  curl -s -X POST http://127.0.0.1:8846/api/study \
    --data-binary @diagnosis/inputs/incident.cf-a-router-renew-early.json | python3 -m json.tool | less
  curl -s -X POST http://127.0.0.1:8846/api/verify \
    --data-binary @diagnosis/out/receipts/incident.base.receipt.json | python3 -m json.tool
TIP
