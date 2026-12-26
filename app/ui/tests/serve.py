"""Read-only fixture server: no application, settings, jobs or compiler needed."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


class Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        if path.split('?', 1)[0] == '/':
            return str(ROOT / 'app/ui/tests/fixtures/run-review.html')
        if path.startswith('/static/'):
            path = '/app/ui' + path
        return super().translate_path(path)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)


ThreadingHTTPServer(('127.0.0.1', 8779), Handler).serve_forever()
