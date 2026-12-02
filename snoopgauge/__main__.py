import argparse

from .server import create_server


def main():
    parser = argparse.ArgumentParser(description='听栅 · 二层组播录制回放服务')
    parser.add_argument('--port', type=int, default=8846)
    parser.add_argument('--check', help='运行指定的生产工作流检查')
    args = parser.parse_args()
    if args.check:
        from .checks import check
        check(args.check)
        return
    with create_server(args.port) as server:
        print(f'听栅已启动。请打开 http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
