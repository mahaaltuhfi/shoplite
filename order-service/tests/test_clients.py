"""Tests for the HTTP client that talks to the User and Product services."""
import json

import httpx
import pytest

from app.clients import Upstream, UpstreamAuthError, UpstreamUnavailable


def make(handler):
    return Upstream("http://users", "http://products", 1.0, transport=httpx.MockTransport(handler))


def test_found_not_found_and_wrapped_objects():
    def handler(request):
        if request.url.path == "/users/u1":
            return httpx.Response(200, json={"user": {"_id": "u1", "name": "Ada"}})
        return httpx.Response(404, json={"message": "not found"})

    upstream = make(handler)
    assert upstream.get_user("u1")["name"] == "Ada"
    assert upstream.get_user("missing") is None


def test_errors_are_mapped():
    with pytest.raises(UpstreamUnavailable):
        make(lambda request: httpx.Response(500)).get_product("p1")
    with pytest.raises(UpstreamAuthError):
        make(lambda request: httpx.Response(401)).get_user("u1", "Bearer expired")

    def refused(request):
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(UpstreamUnavailable):
        make(refused).get_user("u1")


def test_ids_are_url_encoded_and_the_token_is_forwarded():
    seen = {}

    def handler(request):
        seen["path"] = request.url.raw_path.decode()
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"id": "x"})

    make(handler).get_user("a/b", "Bearer t")
    assert seen == {"path": "/users/a%2Fb", "auth": "Bearer t"}


def test_set_stock_sends_the_product_without_its_ids():
    sent = {}

    def handler(request):
        sent["method"] = request.method
        sent["body"] = json.loads(request.content)
        return httpx.Response(200, json={})

    make(handler).set_stock("p1", {"_id": "p1", "name": "Mug", "price": 10.5, "stock": 5, "__v": 0}, 3)
    assert sent == {"method": "PUT", "body": {"name": "Mug", "price": 10.5, "stock": 3}}
