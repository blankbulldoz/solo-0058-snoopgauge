from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .codec import decode, encode
from .fields import InputError
from .handoff import analyze_document
from .receipt import seal, verify
from .samples import AVAILABLE, sample
from .workbench import load_workbench

WEB = Path(__file__).resolve().parent / 'web'
LIMIT = 2 * 1024 * 1024
ACTIONS = {
    '/api/normalize': lambda payload: load_workbench(payload).document(),
    '/api/study': lambda payload: load_workbench(payload).study(),
    '/api/receipt': lambda payload: seal(load_workbench(payload)),
    '/api/verify': verify,
    '/api/handoff': analyze_document,
}
MIMES = {'.js': 'text/javascript', '.css': 'text/css', '.html': 'text/html'}
ASSETS = {'/': WEB / 'index.html'} | {f'/assets/{p.name}': p for p in WEB.iterdir() if p.suffix in ('.js', '.css')}
PAGES = {'/handoff': WEB / 'handoff.html', '/handoff.html': WEB / 'handoff.html'}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body, mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type', f'{mime}; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, data):
        self.reply(status, encode(data))

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ASSETS:
            file = ASSETS[path]
            self.reply(200, file.read_bytes(), MIMES[file.suffix])
        elif path in PAGES:
            file = PAGES[path]
            self.reply(200, file.read_bytes(), MIMES['.html'])
        elif path.startswith('/api/sample/') and path.removeprefix('/api/sample/') in AVAILABLE:
            self.json(200, sample(path.removeprefix('/api/sample/')))
        else:
            self.json(404, {'error': '资源不存在'})

    def do_POST(self):
        operation = ACTIONS.get(urlsplit(self.path).path)
        if operation is None:
            self.json(404, {'error': '接口不存在'})
            return
        if self.headers.get_content_type() != 'application/json':
            self.json(415, {'error': '请提交 JSON 内容'})
            return
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError:
            self.json(411, {'error': '缺少有效内容长度'})
            return
        if not 0 <= length <= LIMIT:
            self.json(413, {'error': '输入最多为 2 MiB'})
            return
        try:
            result = operation(decode(self.rfile.read(length)))
        except InputError as error:
            self.json(422, {'error': str(error)})
            return
        self.json(200, result)

    def setup(self):
        self.request.settimeout(10)
        super().setup()


def create_server(port):
    return ThreadingHTTPServer(('127.0.0.1', port), Handler)
