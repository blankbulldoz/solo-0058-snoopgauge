"""``python3 -m ordering_lab`` 入口。

退出码：0 全部核对通过；1 存在顺序/报文/表项差异或断言失败；2 运行环境异常。
"""

import argparse

from .verify import run


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='python3 -m ordering_lab',
        description='同刻换序回归核对：全序枚举 boundary 派生碰撞族并经 HTTP 服务核对')
    parser.add_argument('--quiet', action='store_true', help='只输出最终结论与失败明细')
    args = parser.parse_args(argv)
    return run(verbose=not args.quiet)


if __name__ == '__main__':
    raise SystemExit(main())
