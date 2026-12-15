# Kibana

- The container can start without Elasticsearch connection settings, but Kibana is not ready until it connects to Elasticsearch.
- Environment variables map to configuration keys. For example, `SERVER_NAME` maps to `server.name`.
- The default configuration file is `/usr/share/kibana/config/kibana.yml`.