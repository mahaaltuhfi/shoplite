"""Exercise the running Compose stack with a new test user and product."""
import argparse
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4


def request(port, path, expected=200, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    req = Request(f"http://127.0.0.1:{port}{path}", body,
                  headers={"Content-Type": "application/json"})
    try:
        response = urlopen(req, timeout=10)
    except HTTPError as exc:
        response = exc
    with response:
        data = json.load(response)
        if response.status != expected:
            raise RuntimeError(f"{req.method} {path}: expected {expected}, got {response.status}: {data}")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", choices=["AMER", "EMEA", "APAC"])
    args = parser.parse_args()
    suffix = uuid4().hex[:10]
    request(5003, "/ready")
    user = request(5001, "/users", 201, {
        "name": "Smoke Test", "email": f"smoke-{suffix}@example.test", "password": uuid4().hex,
    })
    product = request(5002, "/products", 201, {"name": f"Smoke {suffix}", "price": 12.5, "stock": 5})
    product_id = product["id"]
    payload = {"user_id": str(user["id"]), "items": [{"product_id": product_id, "quantity": 2}]}
    if args.region:
        payload["region"] = args.region
    order = request(5003, "/orders", 201, payload)
    saved = request(5003, f"/orders/{order['id']}")
    assert saved.get("region") == args.region
    assert saved["status"] == "PLACED" and float(saved["total"]) == 25
    assert request(5002, f"/products/{product_id}")["stock"] == 3
    payload["items"][0]["quantity"] = 4
    rejection = request(5003, "/orders", 409, payload)
    assert "Not enough stock" in rejection["detail"]
    assert request(5002, f"/products/{product_id}")["stock"] == 3
    orders = request(5003, f"/orders?user_id={user['id']}")
    assert [item["id"] for item in orders] == [order["id"]]
    print(f"Order {order['id']}: HTTP 201, total 25.00, saved, stock 5 -> 3")
    print("Insufficient stock: HTTP 409, stock remained 3, no extra order saved")
