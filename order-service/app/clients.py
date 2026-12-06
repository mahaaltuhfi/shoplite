"""HTTP calls from the order service to the User and Product services.

Contract agreed with the team (see README.md):
  GET {USER_SERVICE_URL}/users/{id}        -> 200 user JSON, 404 if there is no such user
  GET {PRODUCT_SERVICE_URL}/products/{id}  -> 200 {"name", "price", "stock", ...}, 404 if none
  PUT {PRODUCT_SERVICE_URL}/products/{id}  -> update the product (used to lower its stock)
"""
import logging
from urllib.parse import quote

import httpx

log = logging.getLogger("order-service.clients")

# Never sent back when updating a product: ids and timestamps belong to the Product service.
_READ_ONLY_FIELDS = {"_id", "id", "__v", "createdAt", "updatedAt", "created_at", "updated_at"}


class UpstreamUnavailable(Exception):
    """The other service did not answer, timed out, failed (5xx) or sent something unusable."""

    def __init__(self, service: str, reason: str):
        super().__init__(f"{service} is unavailable ({reason})")
        self.service = service


class UpstreamAuthError(Exception):
    """The other service refused the request (401/403), e.g. a missing or expired login token."""

    def __init__(self, service: str, status: int):
        super().__init__(f"{service} refused the request ({status})")
        self.service = service
        self.status = status


class Upstream:
    def __init__(self, user_url: str, product_url: str, timeout: float, transport: httpx.BaseTransport | None = None):
        self.user_url = user_url.rstrip("/")
        self.product_url = product_url.rstrip("/")
        self._http = httpx.Client(timeout=timeout, transport=transport)

    def close(self) -> None:
        self._http.close()

    def get_user(self, user_id: str, authorization: str | None = None) -> dict | None:
        """The user, or None if the User service says 404. The login token, if any, is passed on."""
        return self._get_object("User service", f"{self.user_url}/users/{quote(user_id, safe='')}", authorization)

    def get_product(self, product_id: str) -> dict | None:
        """The product, or None if the Product service says 404."""
        return self._get_object("Product service", f"{self.product_url}/products/{quote(product_id, safe='')}")

    def set_stock(self, product_id: str, product: dict, new_stock: int) -> None:
        """Send the product back with a new stock value (works for full and partial PUT handlers)."""
        body = {key: value for key, value in product.items() if key not in _READ_ONLY_FIELDS}
        body["stock"] = new_stock
        url = f"{self.product_url}/products/{quote(product_id, safe='')}"
        response = self._send("Product service", "PUT", url, json=body)
        if response.status_code >= 400:
            raise UpstreamUnavailable("Product service", f"stock update returned {response.status_code}")

    def _get_object(self, service: str, url: str, authorization: str | None = None) -> dict | None:
        response = self._send(service, "GET", url, authorization)
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise UpstreamUnavailable(service, f"returned {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise UpstreamUnavailable(service, "returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise UpstreamUnavailable(service, "returned an unexpected response")
        # Accept a wrapped object too, e.g. {"user": {...}} or {"data": {...}}.
        for key in ("data", "user", "product"):
            if isinstance(data.get(key), dict):
                return data[key]
        return data

    def _send(self, service: str, method: str, url: str, authorization: str | None = None, **kwargs) -> httpx.Response:
        headers = {"Authorization": authorization} if authorization else {}
        try:
            response = self._http.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            log.warning("%s %s failed: %s", method, url, exc)
            raise UpstreamUnavailable(service, type(exc).__name__) from exc
        if response.status_code in (401, 403):
            raise UpstreamAuthError(service, response.status_code)
        if response.status_code >= 500:
            raise UpstreamUnavailable(service, f"returned {response.status_code}")
        return response
