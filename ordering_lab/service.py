"""通过正常 HTTP 服务入口核对：临时回环启动 snoopgauge.server，调用 /api/*。

与 snoopgauge/checks.py 的生产入口检查同一模式（create_server + 真实 HTTP），
不直接调用 Replay/Workbench，保证被核对的是服务边界之后的完整链路。
"""

from contextlib import contextmanager
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from snoopgauge.codec import decode, encode
from snoopgauge.server import Handler, create_server

# 测试进程内安静访问日志（服务本身的日志行为不变；失败明细由 verify 输出）。
Handler.log_message = lambda self, fmt, *args: None  # noqa: E731


class ServiceClient:
    def __init__(self, base_url):
        self.base_url = base_url

    def post(self, path, payload):
        request = Request(
            self.base_url + path,
            data=encode(payload),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urlopen(request, timeout=20) as response:
                return response.status, decode(response.read())
        except HTTPError as error:
            return error.code, decode(error.read())

    def get(self, path):
        with urlopen(self.base_url + path, timeout=20) as response:
            raw = response.read()
            content_type = response.headers.get_content_type()
            return response.status, decode(raw) if content_type == 'application/json' else raw


@contextmanager
def http_service():
    server = create_server(0)
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    thread.start()
    client = ServiceClient(f'http://127.0.0.1:{server.server_port}')
    try:
        yield client
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
