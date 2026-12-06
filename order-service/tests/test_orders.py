"""API tests for the order service (unit level: other services are faked)."""


def place(client, items, user_id="u1", headers=None):
    return client.post("/orders", json={"user_id": user_id, "items": items}, headers=headers or {})


def test_health_and_ready(client):
    assert client.get("/health").json() == {"status": "ok", "service": "order-service"}
    assert client.get("/ready").json() == {"status": "ready"}


def test_place_order_uses_product_prices_and_lowers_stock(client, upstream):
    response = place(client, [{"product_id": "p1", "quantity": 2}, {"product_id": "p2", "quantity": 3}])
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user_id"] == "u1" and body["status"] == "PLACED"
    assert body["total"] == 27.0  # 2 x 10.50 + 3 x 2.00
    assert [(i["product_id"], i["name"], i["unit_price"], i["quantity"]) for i in body["items"]] == [
        ("p1", "Coffee mug", 10.5, 2),
        ("p2", "Notebook", 2.0, 3),
    ]
    assert upstream.products["p1"]["stock"] == 3
    assert upstream.products["p2"]["stock"] == 7


def test_same_product_twice_becomes_one_line(client, upstream):
    response = place(client, [{"product_id": "p1", "quantity": 1}, {"product_id": "p1", "quantity": 2}])
    assert response.status_code == 201
    assert [(i["product_id"], i["quantity"]) for i in response.json()["items"]] == [("p1", 3)]
    assert upstream.products["p1"]["stock"] == 2


def test_unknown_user_is_rejected(client, upstream):
    response = place(client, [{"product_id": "p1", "quantity": 1}], user_id="nobody")
    assert response.status_code == 404
    assert response.json()["detail"] == "User nobody not found"
    assert upstream.stock_updates == []


def test_unknown_product_is_rejected(client, upstream):
    response = place(client, [{"product_id": "p1", "quantity": 1}, {"product_id": "nope", "quantity": 1}])
    assert response.status_code == 404
    assert response.json()["detail"] == "Product nope not found"
    assert upstream.stock_updates == []


def test_not_enough_stock(client, upstream):
    response = place(client, [{"product_id": "p1", "quantity": 6}])
    assert response.status_code == 409
    assert response.json()["detail"] == "Not enough stock for Coffee mug: 5 left, 6 requested"
    assert client.get("/orders").json() == []


def test_user_service_down(client, upstream):
    upstream.down.add("user")
    response = place(client, [{"product_id": "p1", "quantity": 1}])
    assert response.status_code == 503
    assert "User service" in response.json()["detail"]


def test_product_service_down(client, upstream):
    upstream.down.add("product")
    response = place(client, [{"product_id": "p1", "quantity": 1}])
    assert response.status_code == 503
    assert "Product service" in response.json()["detail"]


def test_stock_is_put_back_when_a_later_update_fails(client, upstream):
    upstream.fail_stock_update_for.add("p2")
    response = place(client, [{"product_id": "p1", "quantity": 2}, {"product_id": "p2", "quantity": 1}])
    assert response.status_code == 503
    assert upstream.products["p1"]["stock"] == 5  # lowered to 3, then put back
    assert client.get("/orders").json() == []


def test_login_token_is_passed_to_the_user_service(client, upstream):
    place(client, [{"product_id": "p1", "quantity": 1}], headers={"Authorization": "Bearer abc"})
    assert upstream.seen_authorization == "Bearer abc"


def test_invalid_requests_are_rejected(client):
    assert place(client, []).status_code == 422
    assert place(client, [{"product_id": "p1", "quantity": 0}]).status_code == 422
    assert client.post("/orders", json={"items": [{"product_id": "p1", "quantity": 1}]}).status_code == 422


def test_get_and_list_orders(client):
    first = place(client, [{"product_id": "p1", "quantity": 1}]).json()
    place(client, [{"product_id": "p2", "quantity": 1}])
    assert client.get(f"/orders/{first['id']}").json()["items"][0]["product_id"] == "p1"
    assert len(client.get("/orders", params={"user_id": "u1"}).json()) == 2
    assert client.get("/orders", params={"user_id": "someone-else"}).json() == []
    assert client.get("/orders/9999").status_code == 404


def test_metrics_endpoint(client):
    place(client, [{"product_id": "p1", "quantity": 1}])
    assert "shoplite_orders_placed_total" in client.get("/metrics").text
