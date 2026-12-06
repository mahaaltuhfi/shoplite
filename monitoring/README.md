# ShopLite monitoring and order smoke test

Run these commands from the repository root. Create `.env` from
`.env.example` on first setup and set the lab credentials.

```bash
docker compose -f docker-compose.yml -f compose.monitoring.yml up -d --build --wait
python3 scripts/smoke-orders.py
docker compose logs --tail=40 order-service
```

Use a disposable lab database. The smoke test creates a synthetic user, product,
and order. It checks the saved order, the stock change from 5 to 3, and a
rejected order that leaves both stock and the order list unchanged.

On the machine running Compose, open Prometheus at `http://localhost:9090/targets`
and Grafana at `http://localhost:3000/d/shoplite-orders`. Both ports are bound to
loopback. Grafana uses its initial local admin login on a fresh volume.
If you copied the provisioning directory with restrictive permissions on Linux,
run `chmod -R a+rX monitoring/grafana` and restart Grafana.

The dashboard shows scrape status and cumulative orders placed and rejected
since the Order Service last started. Allow one scrape interval after each test.
Use the Docker logs to show the matching HTTP 201 and 409 responses.
This setup uses container logs and does not include a centralized log collector.
