# OpenSearch

- Need [vm.max_map_count=262144](https://opensearch.org/docs/latest/opensearch/install/important-settings/) on you Linux system before docker compose up 
- Dashboards uses the OpenSearch service address in `OPENSEARCH_HOSTS`. Direct Compose deployments use `https://opensearch:9200`.