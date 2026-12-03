# 应用包迁移验收记录

本记录区分静态门禁、运行可达、业务功能和重建验证。远端专项使用隔离 Compose 项目和临时凭据，测试后清理容器、卷和网络；不代表已通过 Websoft9 安装或正式发布验收。

## MongoDB

- MongoDB `9.0` 对照[官方镜像入口](https://github.com/docker-library/mongo/blob/master/9.0/docker-entrypoint.sh)核实原生首启凭据及数据路径，未核实官方 Compose 或 `.env`。保留现有配置、启动参数和卷。静态门禁、公网 TCP、认证探针和同卷重建通过；未验证应用数据写入。测试机未运行 `websoft9`，未同步应用商店。
- PostgreSQL 暂未改动：测试机空间低于连续预拉水位，`postgres:18` 未预拉；可选 `backup` profile 仍需核对和验证。

## pgvector、Typesense

- pgvector 对照[上游 Dockerfile](https://github.com/pgvector/pgvector/blob/master/Dockerfile)和 [PostgreSQL 镜像说明](https://github.com/docker-library/docs/blob/master/postgres/README.md)，保留 PostgreSQL 18 的卷及扩展初始化。静态门禁、认证向量查询和同卷重建通过。
- Typesense 对照[官方部署示例](https://typesense.org/docs/guide/install-typesense.html)，保留端口、数据卷和 scraper 的默认拓扑。静态验证确认 scraper 使用同一 API 密钥和实例地址；主服务认证和同卷重建通过。**待复验：**测试机磁盘余量不足，scraper 未拉取或启动，尚未验证实际索引抓取。

## RabbitMQ、CouchDB、MariaDB、Neo4j

四包通过静态门禁、原始和渲染后的 Compose 检查，并确认实例生成及复用镜像原生凭据。远端以实际渲染输出、独立项目和缓存镜像启动，临时容器、网络与卷均已清理。测试机没有运行 `websoft9`，未同步应用商店。

| 应用 | 上游对照与保留项 | 远端结果与限制 |
| --- | --- | --- |
| RabbitMQ `4.4-management` | [4.4 官方镜像入口](https://github.com/docker-library/rabbitmq/blob/master/4.4/ubuntu/docker-entrypoint.sh)确认原生首启用户和口令变量；未发现独立 Compose 或 `.env`。保留源配置、卷和直跑 Compose 的端口；平台渲染保持 EPMD 不发布。 | 公网管理页返回 `200`、AMQP TCP 可连；管理 API 和 broker 用户认证通过。重建后认证通过，但测试 vhost 返回 `404`。旧包同镜像同卷对照也复现，且容器主机名改变；未改节点名、未验收数据保留或真实 AMQP 收发。 |
| CouchDB `3.5` | [官方镜像部署源](https://github.com/apache/couchdb-docker/blob/main/README.md)确认原生账号和本地配置目录；找到的 Compose 材料为 Nouveau 相关，未核实此拓扑对应的 Compose 或 `.env`。保留现有配置和三个卷。 | 公网 Fauxton 可达；用生成的凭据访问 `/_session`，确认实际管理员身份，同卷重建后仍通过。未验证文档写入或跨版本迁移。 |
| MariaDB `12.3` | [官方 12.3 镜像入口](https://github.com/MariaDB/mariadb-docker/blob/master/12.3/docker-entrypoint.sh)与[镜像说明](https://github.com/docker-library/docs/blob/master/mariadb/README.md)确认首启凭据及数据路径。上游 Compose 和 `.env` 示例用于调试、迁移或复制，未核实同拓扑模板。保留字符集参数、配置挂载与原卷。 | 公网 `3306` 映射 TCP 可连；容器内通过 TCP 以生成口令执行 `SELECT 1`，同卷重建后仍通过。未验证跨版本数据迁移。 |
| Neo4j `2026.10` | [官方镜像入口](https://github.com/neo4j/docker-neo4j/blob/master/docker-image-src/5/coredb/docker-entrypoint.sh)显示 `NEO4J_AUTH` 的组合格式与首启命令；上游库中 Compose 主要用于集群或测试，未核实该标签对应的单实例 Compose 或 `.env`。保留许可证设置和版本矩阵。 | 公网 Browser 可达、Bolt TCP 可连；生成的组合凭据通过 Query API 与容器内 Bolt `RETURN 1`，同卷重建后 Query API 仍通过。未验证企业版或 5.26。 |

MySQL 暂未改动：直跑 `.env` 默认 `9.7`，版本列表首项为 `26.10`；需确认新版渲染默认值后再迁移。`mysql:9.7` 已缓存。

## n8n、Logstash

两包保留原镜像标签、主机端口和挂载，均通过静态门禁、原始及渲染后的 Compose 检查。远端使用缓存镜像和 `--pull never`；公网入口与回环专项分开测试，项目资源均已清理。测试机未运行 `websoft9`，未同步应用商店。

| 应用 | 上游对照与保留项 | 远端结果与限制 |
| --- | --- | --- |
| n8n `2.43.4` | [同版本官方 Compose](https://github.com/n8n-io/n8n/blob/n8n%402.43.4/docker/get-n8n-compose.yml)确认 `5678` 和 `/home/node/.n8n`，[URL 服务源码](https://github.com/n8n-io/n8n/blob/n8n%402.43.4/packages/%40n8n/backend-services/src/services/url.service.ts)优先读取 `N8N_WEBHOOK_URL`。未核实匹配本包拓扑的上游 `.env`；保留现有原生配置和两项 URL 回写。 | 公网首页返回 `200`，宿主机就绪检查通过。静态渲染确认两项 URL 与代理目标一致；回环实例创建一次性所有者后，完整设置返回分别指定的编辑器与 Webhook URL。未验证代理实际转发、Webhook 投递或重建。 |
| Logstash `9.5.5` | [官方容器配置](https://www.elastic.co/docs/reference/logstash/docker-config)确认 `9600` 和 `/usr/share/logstash/pipeline`，[同版本默认管道](https://github.com/elastic/logstash/blob/v9.5.5/docker/data/logstash/pipeline/default.conf)使用 `stdout` 输出。未核实匹配本包拓扑的官方 Compose 或 `.env`；保留现有 JVM 参数、管道挂载和 `.conf.example` 文件。 | 公网根 API 返回 `9.5.5`，节点 API 报告有 `main` 管道。未向实际管道投递事件，未验证 Elasticsearch 输出。 |

## Grav、HAProxy、InfluxDB

三个包保留原镜像标签、主机端口和配置挂载，均通过静态门禁及原始、渲染后的 Compose 检查。远端从缓存启动，公网探针使用临时 `0.0.0.0` 端口，额外的 Grav 对照只绑定回环。已核实测试资源清理；测试机没有运行 `websoft9`，未同步应用商店。

| 应用 | 上游对照与保留项 | 远端结果与限制 |
| --- | --- | --- |
| Grav `2.2.8` | [LinuxServer 镜像 Compose 示例](https://docs.linuxserver.io/images/docker-grav/#docker-compose-recommended-click-here-for-more-info)确认 `/config`、容器 `80`、`PUID` 和 `PGID`。未核实此标签的单独 Compose 或 `.env`；保留本包 Nginx 安全配置、数据卷和浏览器建账号流程。 | 公网 `/` 和 `/admin` 返回 `200`。旧包、迁移后包和临时使用镜像默认 Nginx 的对照均返回同样长度的前端入口；确认迁移后入口包含 Admin2 配置。未在浏览器执行脚本、建账号或验证登录。 |
| HAProxy `3.4` | [官方镜像部署说明](https://github.com/docker-library/docs/blob/master/haproxy/README.md)使用 `/usr/local/etc/haproxy/haproxy.cfg`；在 [3.4 镜像源目录](https://github.com/docker-library/haproxy/tree/master/3.4)未发现独立 Compose 或 `.env`。保留本包配置与版本矩阵。 | 容器内 `haproxy -c` 通过，公网首页返回原欢迎文案，`/stats` 返回 HAProxy 统计页。未配置后端或验证流量转发。 |
| InfluxDB `2.9` | [官方 2.x Compose 示例](https://docs.influxdata.com/influxdb/v2/install/use-docker-compose/)与 [2.9 镜像源目录](https://github.com/influxdata/influxdata-docker/tree/master/influxdb/2.9)核对配置、数据路径及初始化选项。保留本包配置文件、数据卷和默认不自动初始化的行为。 | 公网 `/`、`/health` 和 `/api/v2/setup` 返回 `200`；健康状态为 `pass`，新卷返回 `allowed: true`，仍等待首次设置。未创建账号或 bucket，也未验证写入和重建。 |

## RethinkDB、phpMyAdmin、Redpanda Console

三个包保留原镜像标签、主机端口和应用配置，静态门禁、原始 Compose 和渲染后的 Compose 检查均通过。远端使用缓存镜像和 `--pull never`，仅对外测试端口临时绑定 `0.0.0.0`；测试后核实容器、卷和网络均已清理。测试机未运行 `websoft9`，未同步应用商店。

| 应用 | 上游对照与保留项 | 远端结果与限制 |
| --- | --- | --- |
| RethinkDB `2.4` | [官方镜像说明](https://github.com/docker-library/docs/blob/master/rethinkdb/README.md)确认 `/data` 和 `8080`；未核实对应版本的官方 Compose 或 `.env`。保留 `create --initial-password`、仅首次建库生效的行为和原数据卷。 | 新卷生成数据库元数据，公网 Web 返回 `200`、驱动端口 TCP 可连，包内驱动端口用例通过；未验证驱动认证、数据读写或卷重建。 |
| phpMyAdmin `5.2` / MariaDB `10.3` | [官方镜像 Compose](https://github.com/phpmyadmin/docker/blob/master/docker-compose.yml)使用 `PMA_ARBITRARY=1` 和容器 `80`；未核实对应标签的同拓扑 Compose 或 `.env`。保留 `db` profile、`mysql` 别名和本包 PHP 配置。 | 公网 `/index.php` 返回 `200`；默认仅启动 Web。启用 profile 后，Web 容器以临时口令经 `mysql` 执行 `SELECT 1`，MariaDB 未发布宿主机端口；未验证浏览器表单登录。 |
| Redpanda Console `v3.12.0` | [同版本源码中的 Compose](https://github.com/redpanda-data/console/blob/v3.12.0/docs/local/docker-compose.yaml)是较旧镜像的配套示例，确认容器 `8080` 和 broker 配置方式，不能作为同版本部署模板。保留 `KAFKA_BROKERS=kafka:19092`，未找到匹配本包拓扑的 `.env`。 | 公网 `/health` 返回 `200`；Console API 列出另一个 Compose 项目创建的 Kafka 主题，Kafka 未发布宿主机端口。未验证带 TLS 或 SASL 的 broker。 |

## 七包并行批次

七包均通过静态门禁，保留原镜像标签、主机端口和卷声明。测试项目使用临时 `0.0.0.0` 端口，项目容器、卷和网络已核实清理。测试机未运行 `websoft9`，未同步应用商店。

| 应用 | 上游对照 | 远端结果 |
| --- | --- | --- |
| AnythingLLM | [v1.18.0 Compose](https://github.com/Mintplex-Labs/anything-llm/blob/v1.18.0/docker/docker-compose.yml)及同目录 `.env.example` 确认 `3001`、`SYS_ADMIN` 和原生存储变量。 | 原标签拉取成功，容器重启且 `/api/ping` 未通过；启动日志出现 Prisma 相关错误，需在有容量的环境中重新诊断。 |
| Chroma | [1.5.9 Compose](https://github.com/chroma-core/chroma/blob/1.5.9/docker-compose.yml)包含 `8000` 和 `/data`。 | 公网 `/api/v2/heartbeat` 返回 `200`。 |
| Couchbase | 对照[官方镜像部署说明](https://docs.couchbase.com/server/current/install/getting-started-docker.html)，未核实该标签对应的 Compose 和 `.env`。 | 原标签拉取成功；设置页未通过，日志提示 `nofile` 至少为 `200000`，未改包或宿主机限制。 |
| Gitea | 官方文档不可达，未核实该标签的 Compose 或 `.env`；保留原生 SSH 回写及现有端口。 | 公网 `/api/healthz` 返回 `200`，SSH 返回协议标识；未验证登录或 Git 推拉。 |
| Jenkins | [官方镜像说明](https://github.com/jenkinsci/docker)记录 `8080` 和 `/var/jenkins_home`。未核实该标签对应的 Compose 或 `.env`。 | 公网 `/login` 返回 `200`，确认初始口令文件非空；未读取口令或完成向导。 |
| Kafka | [4.4.0 官方单节点示例](https://github.com/apache/kafka/blob/4.4.0/docker/examples/docker-compose-files/single-node/plaintext/docker-compose.yml)使用 `9092`；包内保留独立内部和控制器监听。 | 内部 Kafka 协议探针通过，外部监听元数据回报宿主机映射端口，公网 TCP 可连；宿主机协议复测遇到磁盘空间不足，未完成。 |
| YouTrack | [官方部署说明](https://www.jetbrains.com/help/youtrack/server/youtrack-docker-installation.html)包含 `8080` 和配置卷；未核实本版本的 Compose 或 `.env`。 | 原标签拉取成功，卷已挂载，但 HTTP 与首次向导令牌文件未验收。 |

首轮测试期间远端 Docker 所在分区可用空间降为 `0`，Kafka 明确报 `No space left on device`；不能据此认定其它应用失败原因相同。未清理共享镜像、卷或修改测试主机配置。

### 2026-12-03 远端复验

清出磁盘空间后，用已有镜像和 `docker compose up --pull never` 分批复验。四个隔离项目的容器、卷和网络均已核实清理，测试结束时磁盘仍有约 `9.3 GB` 可用。不改应用配置或宿主机限制。

| 应用 | 本次通过 | 未覆盖 |
| --- | --- | --- |
| AnythingLLM | 新卷启动，宿主机及公网 `/api/ping` 返回 `200`。 | 未测试模型接入或重建；首轮 Prisma 报错原因未确认。 |
| Couchbase | 宿主机及公网设置页返回 `200`，包内脚本确认 `Couchbase Server` 设置页。 | 未创建集群或验证数据读写。 |
| YouTrack | 宿主机及公网首页返回 `200`，首次向导令牌文件非空，未读取内容。 | 未完成向导或验证登录。 |
| Kafka | 容器内 `kafka:19092` 和宿主机发布端口均通过 Kafka `ApiVersions` 探针；后者报告正确的 `localhost:9926`，公网 TCP 可连。 | 未从公网执行 Kafka 协议探针，未验证消息生产和消费。 |

## Caddy、Varnish、Tomcat

三个包保留镜像标签、主机端口和应用配置。远端对外测试端口临时绑定 `0.0.0.0`，三个公网首页均返回 `200`，随后核实测试容器、卷和网络均已清理。远端未运行 `websoft9`，未同步应用商店。

| 应用 | 上游对照与保留项 | 远端结果与限制 |
| --- | --- | --- |
| Caddy `2.11`（实测 `2.11.9`） | [对应官方镜像源](https://github.com/caddyserver/caddy-docker/tree/d322e6686bbce5622d98a04c84fadd43b5eb8c58/2.11/alpine)的镜像默认使用 `:80` 和 `/usr/share/caddy`，本包保留 `/srv`、首页初始化脚本、三个卷及 HTTP-only 发布。未核实对应拓扑的官方 Compose 或 `.env`。 | 首页返回 `Hello, Caddy!`；未验证 HTTPS 或反代。 |
| Varnish `9.0`（实测 `9.0.4`） | [对应官方镜像源](https://github.com/varnish/docker-varnish/tree/bbf9c9fc658b1c61da64e1bfe82a50b20d4e66b5/old/debian)未见对应 Compose 或 `.env`；本包挂载的 VCL 与上游 SHA-256 一致，保留 `VARNISH_SIZE=2G`，不同于镜像默认 `100M`。 | 原冒烟脚本验证首页、`Via` 与 `varnish-default-vcl` 响应头；未验证外部回源或缓存命中。 |
| Tomcat `11.0-jdk21-temurin`（实测 `11.0.29`） | [对应官方镜像源](https://github.com/docker-library/tomcat/tree/b4ffd1db59a7098e7af33eb1e591b688d95b7b7e/11.0/jdk21/temurin-resolute)的入口是 `catalina.sh run`，镜像将示例应用留在 `webapps.dist`；本包保留启动钩子、卷及版本矩阵。未找到对应的 Compose 或 `.env`。 | 欢迎页和实际 WAR 自动部署通过；用例按 Compose 服务标签及发布端口定位实例。未运行其他 JDK 版本。 |

## pgAdmin

- [REL-9_19 官方入口](https://github.com/pgadmin-org/pgadmin4/blob/REL-9_19/pkg/docker/entrypoint.sh)和[容器说明](https://www.pgadmin.org/docs/pgadmin4/9.19/container_deployment.html)确认初始账号变量、监听设置和配置卷路径。未找到该版本独立的官方 Compose 或 `.env`；保留 `dpage/pgadmin4:9.19`、`9090:80` 和 `pgadmin:/var/lib/pgadmin`。
- 渲染器复用已有的 `PGADMIN_DEFAULT_PASSWORD`。远端用渲染生成的独立口令成功首次登录；同卷换环境口令重建后，旧口令仍能进入受保护页面，新环境口令被拒绝。
- [包内健康用例](../apps/pgadmin/tests/cases.yml)覆盖 `/misc/ping`；隔离测试的公网登录页返回 `200`。临时公网端口、容器、卷和网络均已清理。远端未运行 `websoft9`，未同步应用商店；未验证外部数据库连接。

## Odoo

- 当前分支已包含 `main` 的 `ad68a32a`（#2328），保留 `20.0`、`19.0`、`latest`。三个标签均可解析，未换版本。
- [Odoo 20 官方镜像源](https://github.com/odoo/docker/tree/master/20.0)的入口脚本确认读取 `HOST`、`PORT`、`USER`、`PASSWORD`；未找到与本包拓扑对应的官方 Compose 或 `.env`。保留 PostgreSQL 16、四个卷、原数据库认证和由用户首次建库的行为。
- 静态门禁通过；默认 `20.0` 渲染验证 Odoo 与内置库口令一致，`19.0` 外置库渲染验证连接参数替换、内置容器和依赖裁剪。未部署真实外置库。
- 远端实际运行 `20.0-20261123`：初始没有业务数据库，数据库管理器完成首次建库，SQL 确认 `base` 已安装，公网登录页返回 `200`。没有独立提交管理员登录表单，也未验证已有实例迁移。
- 仅 Odoo HTTP 临时绑定 `0.0.0.0`，测试用数据库管理主密码未进入应用包；PostgreSQL 未发布主机端口。测试容器、卷和网络均已清理。远端没有运行中的 `websoft9`，未同步应用商店。

## Registry、Qdrant、Prometheus

三包通过静态门禁、原始 Compose 和渲染后的 Compose 检查。远端以隔离项目运行：
仅对外测试端口临时绑定 `0.0.0.0`，从工作区检查公网可达，随后核实本次容器、卷和网络均已清理。
远端没有运行中的 `websoft9`，未同步应用商店。

| 应用 | 上游对照与保留项 | 远端结果与限制 |
| --- | --- | --- |
| Registry `3.1`（实测 `3.1.2`） | [同版本配置示例](https://github.com/distribution/distribution/blob/v3.1.2/cmd/registry/config-example.yml)与本包的 `5000`、`/var/lib/registry` 一致；同版本 Compose 为测试用途，未找到对应本包的部署 Compose 或 `.env`。保留本包原有的 Docker Hub 拉取缓存配置。 | 公网 `/v2/` 和经缓存访问 `library/hello-world:latest` 的清单 HEAD 请求均返回 `200`；未验证镜像层拉取或离线缓存命中。 |
| Qdrant `v1.20`（实测 `v1.20.3`） | [同版本默认配置](https://github.com/qdrant/qdrant/blob/v1.20.3/config/config.yaml)与现有 HTTP/gRPC 端口相符；[同版本 Compose](https://github.com/qdrant/qdrant/blob/v1.20.3/tools/compose/docker-compose.yaml)是集群示例，未找到对应的单节点 Compose 或 `.env`。保留单节点、卷和原生变量，不更改默认认证。 | 公网 `/healthz`、`/dashboard` 返回 `200`，远端 `/collections` 返回集合列表。公网 gRPC 端口只验证了 TCP 连通，未调用 gRPC 方法。 |
| Prometheus `v3.16.0` / Pushgateway `v1.11.3` / Alertmanager `v0.34.0` | [同版本 Prometheus 示例配置](https://github.com/prometheus/prometheus/blob/v3.16.0/documentation/examples/prometheus.yml)同样自抓取 `localhost:9090`，未启用 Alertmanager 目标。没有找到同版本三服务部署 Compose 或 `.env`；保留本包原有拓扑和抓取配置。 | 公网 `/-/ready` 返回 `200`，实际自抓取目标为 `up`。两个配套服务未发布主机端口，Docker DNS 能解析服务名，容器 IP 上的 `/-/ready` 通过；BusyBox `wget` 按服务名访问仍失败，未确认原因，未验证实际推送或告警链路。 |

本批未验证已有实例的卷或容器名迁移，也不代表 Websoft9 平台安装或正式发布验收。

## 2026-12-03 批次收尾

| 应用 | 已验证 | 未覆盖或待处理 |
| --- | --- | --- |
| CloudBeaver `26.2.0` | 新工作区启动，首页和 `/status` 返回 `200`；容器内四个初始化环境变量与预期一致。人工从右上角齿轮菜单的 `Login` 使用初始管理员凭据登录成功。 | 包内自动用例不覆盖登录。此前直接提交 GraphQL 登录查询返回 `Invalid user credentials`，原因未确认；该结果不影响本次浏览器手测结论。 |
| ERPNext `16.62.0` / HRMS `16.4.4` | 首次建站后 `/login` 返回 `200`，站点列出两个应用；保留同一批卷强制重建后，站点配置指纹不变、登录页与应用列表仍正常。 | 未测试管理员交互登录、业务数据读写或版本间迁移。重建跳过建站；脚本仍调用 HRMS 安装命令，由 Frappe 识别已安装并跳过。 |
| Meilisearch `v1.16` | 隔离评估：生产模式无主密钥不能启动；设置独立主密钥后 `/health` 返回 `200`，匿名读取已有索引返回 `401`，带密钥返回 `200`；保留卷和密钥重建后仍可读索引。 | 包默认值仍为 `development`；没有迁移已有实例或客户端。 |
| Home Assistant | 按约定保持现有配置。 | 本轮未补运行验证。 |

相关用例：[CloudBeaver HTTP](../apps/cloudbeaver/tests/cases.yml)、[ERPNext 登录页](../apps/erpnext/tests/cases.yml)。上表的登录、重建和索引专项结果来自独立远端自动检查，不包含在这些 HTTP 用例中。

上游依据：[CloudBeaver 26.2 自动配置](https://dbeaver.com/docs/cloudbeaver/26.2/Server-configuration/#automatic-server-configuration)、[CloudBeaver 26.2.0 登录接口](https://github.com/dbeaver/cloudbeaver/blob/26.2.0/server/bundles/io.cloudbeaver.service.auth/schema/service.auth.graphqls)、[Frappe Docker](https://github.com/frappe/frappe_docker)、[Meilisearch 配置参考](https://www.meilisearch.com/docs/resources/self_hosting/configuration/reference)。