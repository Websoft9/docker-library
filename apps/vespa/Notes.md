# Vespa

- Self-hosted Vespa has no Web UI or built-in username/password authentication.
- `8080`: Application HTTP API for queries and documents. It starts listening only after an application package is deployed through port `19071`.
- `19071`: Config server and deployment endpoint. It works on a fresh install and is unauthenticated. The Websoft9 instance does not publish this port by default.
- Deployment example from a trusted network that can reach the config server: `vespa deploy --target http://<host>:19071 ./app`.
- Query example from a client that can reach the query listener: `curl 'http://<host>:8080/search/?yql=select * from sources * where true'`.
- To enable authentication, configure mutual TLS or a custom filter chain in the application's `services.xml`. Use `VESPA_TLS_CONFIG_FILE` for mutual TLS on internal Vespa connections.
