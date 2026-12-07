import http.server
import os
import pathlib
import sys
import time
import urllib.request
import urllib.error

work = pathlib.Path(__file__).parent
class Proxy(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass
    def do_GET(self):
        self.forward()
    def do_POST(self):
        self.forward()
    def forward(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0))) or None
        if 'evaluate' in self.path and (work / 'delay-evaluate').exists():
            (work / 'delay-started').write_text('bounded 6 second fault injection')
            time.sleep(6)
        headers = {k:v for k,v in self.headers.items() if k.lower() not in ('host','connection','content-length')}
        req = urllib.request.Request(os.environ['API_ORIGIN'] + self.path, data=body, headers=headers, method=self.command)
        try:
            resp = urllib.request.urlopen(req, timeout=60)
        except urllib.error.HTTPError as err:
            resp = err
        with resp:
            payload = resp.read()
            self.send_response(resp.status)
            self.send_header('Content-Type', resp.headers.get('Content-Type','application/json'))
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass
http.server.ThreadingHTTPServer(('127.0.0.1',int(sys.argv[1])),Proxy).serve_forever()
