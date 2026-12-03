"""ordering_lab · 同刻换序回归核对台（Snoopgauge 派生验证）。

运行命令（在仓库根目录）：

    python3 -m ordering_lab

它从 examples/boundary.json 派生碰撞换序录制族，枚举声明的全部合法同刻顺序，
经 snoopgauge 的 HTTP 服务入口核对两个 VLAN 的逐包出口与清退原因。
"""

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

__all__ = ['family', 'oracle', 'service', 'verify']
