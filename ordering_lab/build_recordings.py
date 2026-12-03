"""（重新）生成 ordering_lab/recordings/ 下的三份派生录制。

    python3 -m ordering_lab.build_recordings

核对命令本身会校验已提交的录制与 family.py 的派生定义一致；
修改族定义后运行本模块刷新录制文件。
"""

from .family import write_recordings


def main():
    for path in write_recordings():
        print('written', path)


if __name__ == '__main__':
    main()
