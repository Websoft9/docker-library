# CHANGELOG

## 2026-12-21

- Generated the initial Airbyte administrator password through V3 service secrets and declared the matching endpoint credential.

## 2026-12-09

- Pull the chart's bundled MinIO version from Airbyte's image repository.

## 2026-12-04

- Migrated to the V3 service schema without changing the default deployment.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-09-02

- Replace the incorrect WordPress-based airbyte package with a real Airbyte package.
- Simplify deployment to a two-container model: privileged k3s runtime plus a one-shot Helm installer.
- Install Airbyte by Helm chart V2 inside the inner k3s cluster.
- Keep authentication enabled and predefine the initial password from environment values before Helm install.
- Make validation wait for the real Airbyte `/api/v1/health` endpoint instead of an outer placeholder page.
- Make `W9_VERSION` the direct Helm chart version input and add a runtime memory cap on the outer k3s container.
