# Kubernetes Deployment (Saheedat Abbas)

ShopLite runs on a local Minikube cluster. All resources live in the `shoplite` namespace. The manifests are in the `k8s/` folder.

## Architecture

```mermaid
flowchart LR
    client([Client / Postman]) -->|NodePort 30001| us
    client -->|NodePort 30002| ps
    client -.->|NodePort 30003| os

    subgraph ns[Namespace: shoplite]
        subgraph user[User Service]
            us[user-service<br/>2 pods, port 5001] --> udb[(user-db<br/>PostgreSQL 16)]
        end
        subgraph product[Product Service]
            ps[product-service<br/>2 to 5 pods, port 5002<br/>HPA on CPU 50%] --> pdb[(product-db<br/>MongoDB 7<br/>1Gi volume)]
        end
        subgraph order[Order Service]
            os[order-service<br/>port 5003] --> odb[(order-db<br/>PostgreSQL 16)]
        end
        os -.->|GET /users/id| us
        os -.->|GET /products/id| ps
    end

    np{{NetworkPolicy:<br/>only product-service<br/>can reach product-db}} -.- pdb
```

Services find each other by name (`user-service`, `product-service`, `product-db`) through Kubernetes DNS. The Order Service is shown with dotted lines because it is still being built.

## Files

| File | What it creates |
|---|---|
| `k8s/namespace.yaml` | The `shoplite` namespace |
| `k8s/user-service.yaml` | User Service, PostgreSQL, Secret and Services (Maha) |
| `k8s/product-service.yaml` | Product Service, MongoDB, Secret, PersistentVolumeClaim and Services |
| `k8s/product-hpa.yaml` | Horizontal Pod Autoscaler for the Product Service |
| `k8s/rbac.yaml` | ServiceAccounts, a read only Role and a RoleBinding |
| `k8s/network-policies.yaml` | Network Policies for the Product Service and MongoDB |

## How to deploy

Calico is needed so that Network Policies are enforced, and metrics-server is needed for the HPA.

```
minikube start --driver=docker --cni=calico
minikube addons enable metrics-server

docker build -t product-service:1.1 ./product-service
docker build -t user-service:1.0 ./user-service
minikube image load product-service:1.1
minikube image load user-service:1.0

kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/rbac.yaml
kubectl apply -f k8s/
kubectl get pods,svc,hpa,pvc -n shoplite
```

To call the Product Service from the laptop:

```
kubectl port-forward -n shoplite service/product-service 5002:5002
curl http://localhost:5002/health
```

## Health checks

Every service has a readiness probe and a liveness probe on `/health`. The readiness probe stops traffic going to a pod until it is ready. The liveness probe restarts a pod that stops responding.

## Scaling (HPA)

The Product Service runs between 2 and 5 pods. The HPA adds pods when average CPU goes over 50% of the request (100m). Each pod requests 100m CPU and 128Mi memory, with limits of 500m CPU and 256Mi memory.

Load test result: with 3 load pods calling the API, CPU use rose from 1% to 256% and the HPA scaled the Product Service from 2 to 5 pods within about 20 seconds.

```
kubectl create deployment load -n shoplite --image=busybox --replicas=3 -- sh -c "while true; do wget -q -O- http://product-service:5002/products > /dev/null; done"
kubectl get hpa -n shoplite -w
kubectl delete deployment load -n shoplite
```

## Security

### Secrets

The MongoDB connection string is stored in the `product-secrets` Secret and passed to the pods as an environment variable. It is not written in the code or the image.

### RBAC

| Account | Access |
|---|---|
| `product-service-sa` | Used by the Product Service pods. No permissions, and no API token is mounted, because the app never calls the Kubernetes API. |
| `shoplite-viewer` | Read only: get, list and watch pods, logs, services, deployments, replica sets and HPAs. It cannot change anything or read secrets. |

Test results:

```
kubectl auth can-i list pods   -n shoplite --as=system:serviceaccount:shoplite:shoplite-viewer     # yes
kubectl auth can-i delete pods -n shoplite --as=system:serviceaccount:shoplite:shoplite-viewer     # no
kubectl auth can-i get secrets -n shoplite --as=system:serviceaccount:shoplite:shoplite-viewer     # no
kubectl auth can-i list pods   -n shoplite --as=system:serviceaccount:shoplite:product-service-sa  # no
```

### Network Policies

| Policy | Rule |
|---|---|
| `product-db-allow-product-service` | Only pods labelled `app: product-service` can reach MongoDB, and only on port 27017 |
| `product-service-allow-api` | The Product Service only accepts traffic on port 5002 |

Test: a pod that is not the Product Service tries to reach MongoDB and is blocked.

```
kubectl run intruder -n shoplite --image=busybox --rm -i --restart=Never -- sh -c "nc -w 3 product-db 27017 </dev/null && echo OPEN || echo BLOCKED"
# BLOCKED
```

## Rolling update and rollback

The Product Service uses `maxSurge: 1` and `maxUnavailable: 0`, so Kubernetes starts one new pod at a time and never drops below the current number of ready pods. There is no downtime during an update.

```
# update to a new version
kubectl set image deployment/product-service product-service=product-service:1.1 -n shoplite
kubectl rollout status deployment/product-service -n shoplite

# go back to the previous version
kubectl rollout undo deployment/product-service -n shoplite

# see all versions
kubectl rollout history deployment/product-service -n shoplite
```

Version 1.1 adds `"version": "1.1"` to the `/health` response, so the version that is running can be checked with `curl`.
