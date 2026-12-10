"""Serve the recording portal and a fixed, read-only retail snapshot."""
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

PUBLIC = Path(__file__).with_name("public")


class Portal(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def do_GET(self):
        if urlsplit(self.path).path != "/api/overview":
            return super().do_GET()
        retail = '{__name__=~"shoplite_retail_.+",job="retail-metrics"} and on(job,instance) (up == 1)'
        rejected = ('(sum(shoplite_orders_rejected_total{job="order-service",reason="not_enough_stock"}) '
                    'or vector(0)) and on() (max(up{job="order-service"}) == 1)')
        query = f'({retail}) or label_replace(({rejected}), "__name__", "shoplite_low_stock_rejections", "", "")'
        try:
            with urlopen("http://prometheus:9090/api/v1/query?" + urlencode({"query": query}), timeout=5) as res:
                rows = json.load(res)["data"]["result"]
            if not any(r["metric"]["__name__"] == "shoplite_retail_orders" for r in rows):
                raise ValueError("Retail snapshot unavailable")
            payload = json.dumps(rows).encode()
        except (OSError, ValueError, KeyError):
            return self.send_error(503, "Retail snapshot unavailable")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


ThreadingHTTPServer(("0.0.0.0", 8088), Portal).serve_forever()
