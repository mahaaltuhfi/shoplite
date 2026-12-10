"""Read-only retail metrics for the ShopLite classroom dashboard."""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.request import urlopen

import psycopg
from prometheus_client import CollectorRegistry, Gauge, generate_latest


def snapshot():
    registry = CollectorRegistry()

    def gauge(name, help_text, labels=()):
        return Gauge("shoplite_retail_" + name, help_text, labels, registry=registry)

    with psycopg.connect(host="order-db", dbname="orders", user=os.environ["DB_USER"],
                         password=os.environ["DB_PASSWORD"], connect_timeout=3) as db:
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL TIME ZONE 'America/Toronto'")
        row = db.execute("""
            SELECT count(*), coalesce(sum(total),0), count(*) FILTER (WHERE created_at >= current_date),
                   count(*) FILTER (WHERE created_at >= date_trunc('month',now()))
            FROM orders WHERE status='PLACED'
        """).fetchone()
        for key, value in zip(("orders", "sales_value", "orders_today", "orders_month"), row):
            gauge(key, key.replace("_", " ")).set(value)
        daily = gauge("daily_orders", "Placed orders by Toronto date", ["day"])
        regional = gauge("region_orders", "All-time placed orders by supplied region", ["region"])
        revenue = gauge("region_sales", "All-time value of placed orders by region", ["region"])
        totals = {region: (count, value) for region, count, value in db.execute("""
            SELECT coalesce(region,'Unspecified'), count(*), sum(total) FROM orders
            WHERE status='PLACED' GROUP BY region
        """)}
        for region in ("AMER", "EMEA", "APAC", "Unspecified"):
            count, value = totals.get(region, (0, 0))
            regional.labels(region).set(count)
            revenue.labels(region).set(value)
        recent = gauge("recent_order_value", "Five latest placed orders in the demo",
                       ["order_id", "region", "placed_at"])
        for order_id, region, placed_at, value in db.execute("""
            SELECT id, coalesce(region,'Unspecified'), created_at, total FROM orders
            WHERE status='PLACED' ORDER BY created_at DESC, id DESC LIMIT 5
        """):
            recent.labels(str(order_id), region, placed_at.isoformat(timespec="seconds")).set(value)
        for day, count in db.execute("""
            SELECT d::date, count(o.id) FROM generate_series(current_date-6,current_date,'1 day') d
            LEFT JOIN orders o ON o.created_at >= d AND o.created_at < d + interval '1 day'
              AND o.status='PLACED' GROUP BY d ORDER BY d
        """):
            daily.labels(str(day)).set(count)

    with urlopen("http://product-service:5002/products", timeout=4) as response:
        products = json.load(response)
    categories = {}
    empty = 0
    for product in products:
        category = product.get("category") or "Uncategorized"
        categories[category] = categories.get(category, 0) + 1
        empty += product["stock"] == 0
    gauge("out_of_stock", "Products with zero units available").set(empty)
    gauge("units_available", "Available units across the catalog").set(sum(p["stock"] for p in products))
    buckets = gauge("category_products", "Catalog products per category", ["category"])
    for category, count in categories.items():
        buckets.labels(category).set(count)
    return generate_latest(registry)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/metrics":
            return self.send_error(404)
        try:
            data = snapshot()
        except Exception:
            return self.send_error(503, "Retail data unavailable")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        self.wfile.write(data)


HTTPServer(("0.0.0.0", 9108), Handler).serve_forever()
