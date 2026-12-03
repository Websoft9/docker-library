# 应用包规范设计方案（`variables.json` / `docker-compose.yml` / `.env`）

> 状态：已定稿（基线冻结）
> 适用范围：`apps/*` 应用模板包、`metadata/*.json` 公共字典、消费端安装与生命周期管理协议

---

## 1. 设计目标与基本原则

1. **以真实 Compose 服务为中心完整描述应用**：原顶层散落的 `access`、`database`、`externalDB`、`env`、`credentials`、`help` **全部取消**，统一拆解收敛至 `services.<service>`（及端口下的 `endpoints`）中，完整覆盖 `docker-compose.yml` 中的所有服务。
2. **移除应用模板中的 `W9_*` 平台变量**：`apps/<app>/docker-compose.yml` 与 `.env` 使用原生固定镜像与上游原生环境变量，不再包含 `W9_*` 系列变量，也不引入其他平台自定义变量。应用目录可直接执行 `docker compose up` 运行。
3. **跨应用默认互通**：所有应用实例默认接入 `websoft9` 外部共享网络，各服务使用平台生成的唯一容器名互访与反代，不修改宿主机配置，无需人工配网。
4. **尽量保留原始 Compose 与环境配置**：新增应用以上游部署文件为起点，迁移现有应用以当前配置为起点。只做确保应用可运行、满足包契约或移除平台耦合所必需的改动；不顺手重排配置、改写变量结构，或给原有 `${VAR}` 增加 `${VAR:?...}` 等校验。上游已有的变量校验可原样保留。

### 字段准入与格式铁律
- **静态事实不重复声明**：固定镜像（如 `mysql:8.4`、`alpine:3.21`）、卷挂载、常规环境变量以 `docker-compose.yml` 和 `.env` 为准，不在 `variables.json` 中重复记录。
- **仅声明安装与管理规则**：`variables.json` 仅描述版本映射、服务开放状态（`scope`）、端口默认开关（`public`）与入口凭据、数据库提供方、环境变量绑定（`bindings`）、密钥生成及安装参数。
- **全文件统一语法**：`services` 下的所有列表型配置（`ports`、`endpoints`、`credentials`、`providers`、`bindings`、`secrets`、`parameters`）**统一采用显式键值的对象数组 `[ { ... } ]`**，变量名统一用 `name`，赋值/表达式统一用 `value`，不混用空数组占位、动态键字典或冒号拼接字符串。

---

## 2. 模板渲染与实例生成流程

仓库中的 `docker-compose.yml` 与 `.env` 为输入模板；消费端在安装或变更配置时，结合用户输入与 `variables.json` 生成实例专属的 `docker-compose.yml` 和 `.env`，推送至仓库并由 Portainer 部署。

```mermaid
flowchart LR
  subgraph Repo["仓库模板 apps/&lt;app&gt;/"]
    TCompose["docker-compose.yml<br/>原生镜像 / 短服务名"]
    TEnv[".env<br/>上游原生变量 + 默认值"]
    TVars["variables.json<br/>services 声明 + 改写规则"]
    TDict["metadata/<br/>database-types.json<br/>secret-rules.json"]
  end

  subgraph Input["安装与管理输入"]
    UChoice["实例 ID (如 wp-1uy84)<br/>选定版本 (edition)<br/>端口开关 / 域名 HTTPS<br/>内置或外接数据库<br/>安装参数 (parameters)"]
  end

  Repo --> Engine["消费端模板渲染器"]
  Input --> Engine

  subgraph Output["生成的实例配置"]
    ICompose["实例 docker-compose.yml<br/>写入 container_name / 共享网 /<br/>版本 Tag / 端口映射 / 裁剪外接库"]
    IEnv["实例 .env<br/>写入实例密钥 / 连接地址 /<br/>外部 URL / 业务参数"]
  end

  Engine --> Output --> Deploy["Gitea -> Portainer Stack<br/>+ NPM 域名反代"]
```

### 实例生成执行顺序
1. **分配实例 ID**：安装时生成全局唯一实例 ID，**格式强制采用 `<app>-<随机后缀>`（仅使用小写字母、数字与连字符 `-`，严禁包含下划线 `_`）**，例如 `wp-1uy84`。由此同时满足 RFC 1123 主机名规范，避免 TeamCity、Zammad、OpenSearch、Milvus 等应用因容器名或主机名含下划线导致解析报错。
2. **计算服务容器名**：按统一规则 `<实例ID>-<服务键>` 生成各服务容器名（如 `wp-1uy84-wordpress`、`wp-1uy84-mysql`）；`variables.json` 不单独声明容器名。
3. **生成并持久化实例密钥**：首次安装时按 `secrets` 与 `database-types.json` 规则生成随机密钥并持久化存储；实例重建或升级时直接复用已存储密钥，不自动轮换。
4. **渲染实例配置文件**：写入容器名、共享网络、目标镜像版本、端口映射、数据库连接变量、域名 URL 与用户输入参数，输出最终的 `docker-compose.yml` 与 `.env`。

**实例状态归消费端管理。** 应用包只声明模板和生成规则；升级时由消费端将原实例的密钥、域名和端口选择传入渲染，并沿用原 Compose project 与数据卷。实例状态不写回应用包，也不为此扩展 `variables.json`。包更新应尽量保持服务键、卷键和变量名稳定；确需做不兼容变更时，在应用文档说明迁移要求。

---

## 3. 网络、跨实例互通与域名转发规范

### 3.1 网络与寻址规则
- **默认共享网络**：应用模板省略 `W9_NETWORK`；消费端生成实例 `docker-compose.yml` 时统一注入外部网络：
  ```yaml
  networks:
    default:
      name: websoft9
      external: true
  ```
- **容器命名与跨实例互访**：每个服务写入 `container_name: <实例ID>-<服务键>`。同一宿主机上的任意应用（如 `phpMyAdmin` 连接数据库，或多套应用共用同一数据库实例）直接通过 `<实例ID>-<服务键>` 在 `websoft9` 网络内互通，无需开放宿主机端口。
- **域名与 HTTPS 反代**：Nginx Proxy Manager（NPM）位于 `websoft9` 网络内，绑定域名时直接转发至 `<实例ID>-<入口服务键>:<容器端口>`，并通过端口的 `bindings` 将外部访问地址回写至对应的原生环境变量。

### 3.2 特殊网络与内部地址处理规则
1. **保留自定义网络与特殊网络模式**：
   - 模板中显式声明的额外自定义网络（如 `internal: true` 隔离网）原样保留，仅将 `default` 网络指向 `websoft9`。
   - 使用 `network_mode: host` 或 `network_mode: "service:..."` 的服务保持原样，不注入 `networks` 字段。
2. **内部服务地址绑定**：
   - **数据库连接地址**：通过数据库服务的 `bindings`（`{host}`）写入 `<实例ID>-<数据库服务键>`。
   - **非数据库跨服务地址**：同样通过消费服务的 `bindings`（`{service.<目标服务键>}`）将目标变量渲染为 `<实例ID>-<目标服务键>`（如 `BACKEND=erp-7x3m-backend:8000`）。
   - **初始化脚本解耦**：`./src/` 脚本不硬编码服务主机名，统一读取环境变量（如 `wait-for-it "${DB_HOST}:${DB_PORT}"`），安装期不改写脚本文件。

---

## 4. 旧顶层字段与 `W9_*` 变量退出映射

### 4.1 旧 `variables.json` 顶层字段归宿

| 旧顶层字段 | 处理方式与新位置 |
|---|---|
| `runtime` | **删除**；不再保留特殊运行时字段。 |
| `access` | **取消**；拆入对应服务的 `scope` 与 `ports`（端口地址回写 `rootUrl`/`host`/`mappedPort` 统一归入 `ports[*].bindings`）。 |
| `database` | **取消**；拆入对应服务的 `providers`、`bindings`、可选覆盖项 `databases`/`users` 与 `note`。 |
| `externalDB` | **取消**；不同应用版本的数据库兼容要求直接写在对应服务的 `note` 中。 |
| `credentials` | **取消**；归入对应入口 `services.<svc>.ports[*].endpoints[*].credentials`。 |
| `help` | **取消**；入口初始化/登录说明归入对应 `endpoints[*].note` 或 `credentials[*].note`，服务与数据库说明归入 `services.<svc>.note`。 |
| `env.secrets` | **取消**；归入对应服务的 `services.<svc>.secrets`。 |
| `env.first_startup_only` | **删除**；不再维护手工列表。 |

### 4.2 `W9_*` 环境变量替代映射

| 原变量 | 替代方式 |
|---|---|
| `W9_REPO` / `W9_REPO_*` | 删除；在 `docker-compose.yml` 中直接声明各服务的完整镜像仓库名（含 `W9_REPO_API`、`W9_REPO_WEB` 等）。 |
| `W9_VERSION` | 删除；可选版本由顶层 `edition` 定义，跟随版本变更的服务声明 `"image": { "tagFrom": "edition" }` 或 `"versionEnv"`。 |
| `W9_DIST` | 删除；由顶层 `edition[*].dist` 定义。 |
| `W9_DB_VERSION` / `W9_ES_VERSION` / `W9_HRMS_BRANCH` | 删除；依赖服务与代码分支在 `docker-compose.yml` 或构建脚本中直接声明固定推荐版本。 |
| `W9_DB_EXPOSE` | 删除；由数据库服务的 `providers` 声明。 |
| `W9_ID` | 删除；消费端分配不含下划线的实例 ID（如 `wp-1uy84`），自动生成 `<实例ID>-<服务键>` 并填入 `container_name` 与 `bindings`。 |
| `W9_NETWORK` | 删除；消费端生成实例 Compose 时注入外部网络 `websoft9`。 |
| `W9_POWER_PASSWORD` | 删除；内置数据库密码由 `metadata/database-types.json` 的 `users[*].password` 自动生成，应用密码在对应服务的 `secrets` 中声明 `"generator": "password"`。 |
| `W9_RCODE` | 删除；密码场景使用 `secrets` 的 `password` / `secretKey` 生成器；无下划线主机名场景直接由符合 RFC 1123 的 `<实例ID>-<服务键>` 容器名替代。 |
| `W9_ENCRYPT_PASSWORD` / `W9_LOGIN_PASSWORD_HASH` | 删除；使用 `secrets` 的派生规则（如 `sha256`、`bcrypt_base64`）或容器初始化脚本对原生明文密码计算。 |
| `W9_LOGIN_USER` / `W9_LOGIN_PASSWORD` / `W9_LOGIN_API_KEY` / `W9_LOGIN_JWT_SECRET` | 删除；`.env` 直接使用应用原生变量（如 `TYPESENSE_API_KEY`、`JWT_SECRET`、`SETTING_ZULIP_ADMINISTRATOR`），并在对应 `endpoint` 的 `credentials` 声明读取来源。 |
| `W9_*_SET` / `W9_ZULIP_*` | 删除；`.env` 直接使用上游原生变量，需要安装期填写的项在对应服务的 `parameters` 声明（标签展示与多语言由消费端统一处理，本仓移除 `i18n/`）。 |

---

## 5. 公共字典规范与数据库绑定机制（`metadata/`）

### 5.1 `metadata/database-types.json` 与 `bindings` 的协同关系

`metadata/database-types.json` 定义**数据库服务端（Provider）的标准参数来源**，应用 `variables.json` 中的 `bindings` 定义**业务消费端（Consumer）接收连接值的目标变量**，两者统一使用 `{host}`、`{port}`、`{database}`、`{user}`、`{password}`、`{url}` 6 个占位符衔接（不再使用 `${users[*].user}`、`${host}` 这类旧 JSONPath 语法）：

数据库连接由应用安装向导接收时（如 Drupal），显式声明 `"bindings": []`。仍保留 `providers`，以便生成内置库凭据或在选择外部库时裁剪内置服务；不向应用注入连接变量。

```json
{
  "mysql": {
    "images": ["mysql"],
    "port": 3306,
    "url": "mysql://{user}:{password}@{host}:{port}/{database}",
    "databases": [
      { "source": "env", "value": "MYSQL_DATABASE" }
    ],
    "users": [
      {
        "user": { "source": "literal", "value": "root" },
        "password": { "source": "env", "value": "MYSQL_ROOT_PASSWORD" },
        "usage": ["administration"]
      },
      {
        "user": { "source": "env", "value": "MYSQL_USER" },
        "password": { "source": "env", "value": "MYSQL_PASSWORD" },
        "usage": ["application"]
      }
    ]
  }
}
```
> 字典中的 `databases` 与 `users` 取值方式与入口 `credentials` 完全同构（`"source": "env" | "literal"` + `"value"`），消除 `"${MYSQL_DATABASE}"` 这类字符串包裹语法。

#### 两步关联与取值流程（以 WordPress + MySQL 为例）
1. **第一步：构造 6 个标准连接属性**
   - **选择内置数据库（`type: "internal", driver: "mysql"`）时**，消费端读取 `database-types.json["mysql"]`（若应用服务自身显式声明了 `databases` 或 `users` 则整段覆盖字典默认值）与模板中的 `mysql` 服务配置：
     - `{host}`：生成 `<实例ID>-<数据库服务键>`（如 `wp-1uy84-mysql`）。
     - `{port}`：取字典默认端口 `3306`。
     - `{database}`：按有效 `databases` 列表读取 `mysql` 服务模板中的 `MYSQL_DATABASE` 原值（得到 `"wordpress"`，保留不改；`databases: []` 表示无固定库名）。
     - `{user}`：在有效 `users` 列表中选取 `usage` 含 `"application"` 的账号项（单账号引擎直接取唯一项；`users: []` 表示确认无认证），读取 `MYSQL_USER` 原值（得到 `"wordpress"`，保留不改）。
     - `{password}`：对有效 `users[*].password` 中 `source == "env"` 的所有密码变量（`MYSQL_ROOT_PASSWORD`、`MYSQL_PASSWORD`）分别调用 `password` 生成器生成 24 位随机密码写回实例 `mysql` 服务，并取 `application` 账号的新密码作为 `{password}`。
     - `{url}`：将上述 5 个值代入字典的 `url` 模板（用户名与密码自动执行百分号 URL 编码，IPv6 主机自动格式化为 `[{host}]:{port}`）。
   - **选择外接数据库（`type: "external"`）时**：
     - `{host}`、`{port}`、`{database}`、`{user}`、`{password}` 直接取自用户在安装 UI / API 输入的外接数据库表单。
     - `{url}` 按用户所选外接驱动（如 `mysql` 或 `mariadb`）在 `database-types.json` 中的 `url` 模板渲染生成。
2. **第二步：按 `bindings` 写入环境变量（`.env` 与 `docker-compose.yml` 双位置同步）**
   - 消费端将上述 6 个标准占位符代入 `bindings` 数组的每一项 `value`：
     - 若目标变量 `name` 定义在 `.env` 中，更新实例 `.env`；
     - 若目标变量 `name` 直接写在 `docker-compose.yml` 某服务的 `environment` 中（如 `erpnext` 的 `configurator` 服务内联 `DB_HOST`、`REDIS_CACHE`，或 `dify` 的 `x-shared-env` 默认值回退表达式），同步写入对应服务的 `environment` 或 `.env` 注入项，确保无需为迎合工具强行拆改官方 Compose 的变量存放位置。
   - 若特殊应用需绑定管理员账号而非默认 `application` 账号，在对应绑定项附加 `"usage": "administration"`。

### 5.2 `metadata/secret-rules.json`
密钥生成字典统一定义随机值与派生值生成器（底层统一使用密码学安全随机数 `secrets`；常规应用省略长度直接使用字典默认长度，仅算法有严格字节/字符数要求时在服务 `secrets` 项上显式覆盖 `length` 或 `bytes`）：

```json
{
  "password": {
    "type": "random",
    "charset": "alphanumeric",
    "length": 16,
    "description": "16 位纯字母数字随机密码（可通过 length 按需覆盖），无 URI/Shell 特殊字符转义风险。"
  },
  "secretKey": {
    "type": "random",
    "charset": "alphanumeric",
    "length": 32,
    "description": "32 位纯字母数字随机密钥（可通过 length 按需覆盖），适用于应用签名种子与内部 Token。"
  },
  "hex": {
    "type": "random_bytes",
    "encoding": "hex",
    "bytes": 16,
    "description": "16 字节随机值并编码为 32 位十六进制字符串（可通过 bytes 按需覆盖字节长度）。"
  },
  "base64": {
    "type": "random_bytes",
    "encoding": "base64",
    "bytes": 32,
    "description": "32 字节随机值并编码为标准 Base64（可通过 bytes 按需覆盖字节长度）。"
  },
  "fernet": {
    "type": "random_bytes",
    "encoding": "base64url",
    "bytes": 32,
    "description": "32 字节随机值并编码为 URL-safe Base64。"
  },
  "jwt": {
    "type": "jwt",
    "algorithm": "HS256",
    "description": "使用 from 指定的签名密钥更新 iat/exp 并重新签发模板中的默认 JWT 载荷。"
  },
  "sha256": {
    "type": "hash",
    "algorithm": "sha256",
    "description": "对 from 指定的明文变量计算 SHA-256 十六进制摘要。"
  }
}
```

### 5.3 `metadata/access-types.json`
入口角色（`endpoints[*].roles`）与传输协议（`endpoints[*].scheme`）统一复用 `metadata/access-types.json` 公共字典：
- **`roles`（按 `ui` -> `api` -> `infra` 分类）**：`web`、`admin`、`dashboard`、`notebook`、`remote-desktop`（`ui` 类）；`api`、`metrics`、`gateway`（`api` 类）；`db`、`mq`、`ssh`（`infra` 类）。
- **`schemes`**：`http`、`https`、`ws`、`wss`（`url` 地址模型，允许 `path` 与 `query`）；`grpc`、`grpcs`、`ssh`、`mysql`、`postgresql`、`mongodb`、`rethinkdb`、`redis`、`mssql`、`oracle`、`bolt`、`amqp`、`kafka`、`stomp`、`openwire`（`hostport` 地址模型，不允许 `path` 与 `query`）。

---

## 6. `variables.json` 结构规范

顶层仅保留应用级基础元数据、`edition` 与 `services`（`services` 中服务声明顺序即为多服务应用的主入口优先级顺序）：

```jsonc
{
  // 1. 基础目录元数据（与 Contentful 同步；release 必填不省略，requirements 统一使用数字）
  "name": "wordpress",
  "trademark": "WordPress",
  "release": true,
  "upstream": { ... },
  "requirements": { "cpu": 1, "memory": 1, "disk": 1 },

  // 2. 应用可选版本列表（保持 edition 结构不变）
  "edition": [
    { "dist": "community", "version": ["7.1", "latest"] }
  ],

  // 3. Compose 服务全集（键名与 docker-compose.yml 的 services 1:1 一致；主界面服务排在首位）
  "services": {
    "<service_key>": {
      // 3.1 必填：服务整体开放状态（三选一）
      // - "public"   : 默认对外开放的服务（如 wordpress、graylog）
      // - "internal" : 默认不对外开放的内部服务（如 mysql、redis），允许在安装或管理界面按需开放其端口
      // - "none"     : 无监听端口的纯后台/工具/初始化服务（如 ffmpeg、datanode），禁止开放端口
      "scope": "public",

      // 3.2 可选：镜像版本映射（仅随 edition 变更的服务声明；固定镜像服务省略）
      "image": {
        "tagFrom": "edition",
        "template": "{version}" // 默认 "{version}" 可省略；特殊后缀如 "{version}-latest"
      },
      // 若底座镜像固定、选定版本写入环境变量（如框架脚手架）：使用 "versionEnv": "DJANGO_VERSION"

      // 3.3 可选：Compose profile（按 profile 激活的可选服务）
      // "profile": "nvidia",

      // 3.4 可选：监听端口与访问入口（有序数组，主浏览器界面端口排在首位；以 (服务名, port, protocol) 作为天然唯一键，无需写 id）
      // - port: 容器监听端口整数，或由原生变量驱动的单变量引用 "${JVB_PORT}"
      // - public: true 表示该具体端口默认推荐开启；false 表示默认关闭、按需开启
      // - 网关自定义反代片段统一按固定路径约定放置在包内 src/nginx-proxy.conf，无需在 variables.json 中额外声明
      // - 内置数据库服务的默认端口从 database-types.json 自动继承，无需重复声明 ports
      "ports": [
        {
          "port": 80,
          "protocol": "tcp",                    // 默认 "tcp"，UDP 显式写 "udp"
          "public": true,                       // 该端口默认推荐开启或关闭
          // "requireDomain": true,             // 可选：必须绑定域名（false 表示不支持域名绑定；常规可选省略）
          // "requireHttps": true,              // 可选：必须强制 HTTPS（常规省略）
          // 可选：端口外部访问信息回写至 .env 原生变量（支持 {url}、{host}、{port}；无需回写时省略）
          "bindings": [
            { "name": "WP_HOME", "value": "{url}" },
            { "name": "WP_SITEURL", "value": "{url}" }
          ],
          "endpoints": [
            { "roles": ["web"], "scheme": "http", "path": "/" }, // HTTP/WS 入口显式填写 path（如 "/"）
            {
              "roles": ["admin"],
              "scheme": "http",
              "path": "/wp-admin",
              // "query": { "autoconnect": "1" }, // 可选：静态查询参数（如 Selenium noVNC）
              // "note": "...",                   // 可选：无预设凭据但需引导说明时的入口提示（如向导建库说明）
              // 3.5 可选：入口凭据（挂在对应 endpoint 下；向导自建账号无预设凭据时省略）
              "credentials": [
                {
                  "type": "login",    // "initial" | "login" | "token" | "apiKey"
                  "username": { "source": "literal", "value": "admin" }, // source: "literal" | "env" | "log" | "file"
                  "password": { "source": "env", "value": "ADMIN_PASSWORD" },
                  "note": "..."       // 随该凭据展示的说明
                }
              ]
            }
          ]
        }
      ],

      // 3.6 可选：数据库提供方、可选字典覆盖与说明（直接挂在服务下）
      "providers": [
        { "type": "internal", "driver": "mysql" },
        { "type": "external", "drivers": ["mysql", "mariadb"] }
      ],
      // "databases": [{ "source": "env", "value": "CUSTOM_DB" }], // 可选：非标库名或无固定库名 [] 时覆盖字典；标准应用省略
      // "users": [ ... ],                                         // 可选：非标账号或无认证 [] 时覆盖字典；标准应用省略
      "note": "WordPress recommends MySQL 8.0+ or MariaDB 10.11+.",

      // 3.7 可选：服务级环境变量绑定（统一使用 name + value）
      // - 数据库服务：使用 {host}、{port}、{database}、{user}、{password}、{url}
      // - 跨服务内部地址引用：使用 {service.<目标服务键>} 与 {instanceId}
      "bindings": [
        { "name": "WORDPRESS_DB_HOST", "value": "{host}:{port}" },
        { "name": "WORDPRESS_DB_NAME", "value": "{database}" },
        { "name": "WORDPRESS_DB_USER", "value": "{user}" },
        { "name": "WORDPRESS_DB_PASSWORD", "value": "{password}" }
      ],

      // 3.8 可选：服务关联的非数据库随机密钥与派生值（可选 prefix 保留固定前缀如 "sk-"；内置数据库标准密码已由字典自动托管）
      "secrets": [
        { "name": "SECRET_KEY", "generator": "base64" },
        { "name": "MASTER_KEY", "generator": "hex", "prefix": "sk-" },
        { "name": "ROOT_PASSWORD_SHA2", "generator": "sha256", "from": "ROOT_PASSWORD" }
      ],

      // 3.9 可选：安装期需用户在界面填写的参数（替代原 W9_*_SET）
      "parameters": [
        { "name": "DEEPSEEK_API_KEY", "required": false }
      ]
    }
  }
}
```

### 统一 `bindings` 占位符速查表

| 声明位置 | 可用占位符 | 展开值说明 |
|---|---|---|
| **端口级 `ports[*].bindings`** | `{url}` | 该端口生效的外部完整主地址（不含尾斜杠，如 `https://blog.example.com` 或 `http://1.2.3.4:9001`；需尾斜杠写 `"{url}/"`） |
| | `{host}` | 外部访问主机（HTTP 端口为域名或 `IP:端口`，如 `DSH_TRUSTED_HOSTS`；SSH 等非 HTTP 端口为纯主机名/IP） |
| | `{port}` | 宿主机实际映射的外部端口号（如 Gitea SSH `"9022"` 写入 `SSH_PORT`） |
| **服务级 `services.<svc>.bindings`** | `{host}` / `{port}` / `{database}` / `{user}` / `{password}` / `{url}` | 由 `providers` + `metadata/database-types.json`（或外接表单）计算出的标准数据库连接属性 |

绑定中的 Compose 原生变量引用 `${VAR}` 不作为上述占位符解析。渲染后的配置保留该引用，由 Compose 展开。
| | `{service.<key>}` | 同实例内目标服务 `<key>` 的唯一容器名 `<实例ID>-<key>`（如 `"{service.backend}:8000"`） |
| | `{instanceId}` | 当前应用实例 ID（如 `wp-1uy84`） |

### 外接数据库拓扑裁剪规则
当同时声明 `internal` 与 `external` provider 的数据库服务在安装时被选为 `external`：
1. 从实例 `docker-compose.yml` 中移除该数据库服务。
2. 移除其他服务 `depends_on` 中指向该数据库服务的依赖项（若移除后为空则删除 `depends_on`）。
3. 移除仅被该数据库服务独占挂载的命名卷，保留其他服务使用的卷。
4. 移除仅被该数据库服务独占连接的自定义网络。
5. 按外接输入填充 `bindings` 目标变量。

---

## 7. 不同复杂度应用示例

以下示例省略不变的 `upstream` 与 `requirements` 字段，展示模板改造与 `variables.json` 的完整配合。

---

### 示例 L1：无端口工具容器（`ffmpeg`）
单服务、无监听端口（`scope: "none"`）、无数据库、无密钥，仅支持安装时选择镜像版本。

#### 模板 `apps/ffmpeg/docker-compose.yml`
```yaml
services:
  ffmpeg:
    image: linuxserver/ffmpeg:8.0-cli-ls84
    restart: unless-stopped
    command: tail -f /dev/null
    volumes:
      - media:/media

volumes:
  media:
```

#### 描述 `apps/ffmpeg/variables.json`
```json
{
  "name": "ffmpeg",
  "trademark": "FFmpeg",
  "release": true,
  "edition": [
    {
      "dist": "community",
      "version": ["8.0-cli-ls84", "latest"]
    }
  ],
  "services": {
    "ffmpeg": {
      "scope": "none",
      "image": { "tagFrom": "edition" }
    }
  }
}
```
- **实例生成效果**：`ffmpeg` 为 `scope: "none"`，管理端展示运行状态与终端，禁止开放端口；选 `latest` 且实例 ID 为 `ffmpeg-9k2p` 时，实例 Compose 写入 `image: linuxserver/ffmpeg:latest`、`container_name: ffmpeg-9k2p-ffmpeg` 及 `websoft9` 网络。

---

### 示例 L2：单服务 Web + 服务内安装参数 + 日志提取 Token（`dsh` / `vaultwarden`）
单 Web 服务，`parameters` 与入口级 `credentials`（含 `note`）均归属在 `dsh` 服务内部。

#### 模板 `apps/dsh/docker-compose.yml` 与 `apps/dsh/.env`
```yaml
services:
  dsh:
    image: websoft9dev/dsh:0.1.7-rc.2
    restart: unless-stopped
    env_file:
      - .env
    ports:
      - "9001:3080" # Web Console
    volumes:
      - dsh_home:${DSH_HOME}
      - dsh_workspace:${DSH_WORKSPACE}

volumes:
  dsh_home:
  dsh_workspace:
```
```dotenv
DSH_HOME=/var/lib/dsh
DSH_INTERNAL_PORT=3081
DSH_WORKSPACE=/workspace
DSH_TRUSTED_HOSTS=localhost:9001
DEEPSEEK_API_KEY=
DSH_FORCE_LOOPBACK_UI=true
```

#### 描述 `apps/dsh/variables.json`
```json
{
  "name": "dsh",
  "trademark": "DeepSeek Harness",
  "release": true,
  "edition": [
    { "dist": "community", "version": ["0.1.7-rc.2", "latest"] }
  ],
  "services": {
    "dsh": {
      "scope": "public",
      "image": { "tagFrom": "edition" },
      "ports": [
        {
          "port": 3080,
          "public": true,
          "bindings": [
            { "name": "DSH_TRUSTED_HOSTS", "value": "{host}" }
          ],
          "endpoints": [
            {
              "roles": ["web"],
              "scheme": "http",
              "path": "/",
              "credentials": [
                {
                  "type": "token",
                  "token": {
                    "source": "log",
                    "value": "dsh web: http://127\\.0\\.0\\.1:3081/\\?token=([^\\s]+)"
                  },
                  "note": "Open the site and enter the one-time token read from container logs."
                }
              ]
            }
          ]
        }
      ],
      "parameters": [
        { "name": "DEEPSEEK_API_KEY", "required": false }
      ]
    }
  }
}
```
- **强制 HTTPS 域名场景（`vaultwarden`）**：模板保留 `ports: ["9001:80"]` 供本地独立运行；`services.vaultwarden` 为 `"scope": "public"`，其 `ports[0]` 声明 `"public": false, "requireDomain": true, "requireHttps": true` 及 `"bindings": [{ "name": "DOMAIN", "value": "{url}" }]`——表示服务本身对外开放，但不直接映射宿主机明文端口，强制绑定 HTTPS 域名并将外部 HTTPS 地址写入 `DOMAIN`。

---

### 示例 L3：Web + 内置/外接双模数据库 + 多实例共用库（`wordpress`）
主服务 `scope: "public"`，数据库服务 `scope: "internal"`（默认端口 `3306` 从 `database-types.json` 自动继承，密码由字典自动生成）。

#### 模板 `apps/wordpress/docker-compose.yml`
```yaml
services:
  wordpress:
    image: wordpress:7.1
    restart: unless-stopped
    ports:
      - "9001:80" # Web Console
    env_file: .env
    depends_on:
      - mysql
    volumes:
      - wordpress:/var/www/html
      - ./src/php_exra.ini:/usr/local/etc/php/conf.d/php_exra.ini
      - ./src/websoft9-url.php:/usr/local/share/websoft9-url.php:ro

  mysql:
    image: mysql:8.4
    restart: unless-stopped
    command: --character-set-server=utf8mb4 --collation-server=utf8mb4_unicode_ci --innodb_log_buffer_size=30M
    volumes:
      - mysql_data:/var/lib/mysql
    environment:
      MYSQL_DATABASE: wordpress
      MYSQL_USER: wordpress
      MYSQL_PASSWORD: wp_default_password
      MYSQL_ROOT_PASSWORD: wp_default_root_password

volumes:
  wordpress:
  mysql_data:
```

#### 模板 `apps/wordpress/.env`
```dotenv
WP_HOME=http://localhost:9001
WP_SITEURL=http://localhost:9001
WORDPRESS_CONFIG_EXTRA=" define('WP_ALLOW_MULTISITE', true ); \n"
WORDPRESS_DB_HOST=mysql:3306
WORDPRESS_DB_USER=wordpress
WORDPRESS_DB_PASSWORD=wp_default_password
WORDPRESS_DB_NAME=wordpress
```

#### 描述 `apps/wordpress/variables.json`
```json
{
  "name": "wordpress",
  "trademark": "WordPress",
  "release": true,
  "edition": [
    {
      "dist": "community",
      "version": ["7.1", "latest"]
    }
  ],
  "services": {
    "wordpress": {
      "scope": "public",
      "image": { "tagFrom": "edition" },
      "ports": [
        {
          "port": 80,
          "public": true,
          "bindings": [
            { "name": "WP_HOME", "value": "{url}" },
            { "name": "WP_SITEURL", "value": "{url}" }
          ],
          "endpoints": [
            { "roles": ["web"], "scheme": "http", "path": "/" },
            { "roles": ["admin"], "scheme": "http", "path": "/wp-admin" }
          ]
        }
      ]
    },
    "mysql": {
      "scope": "internal",
      "providers": [
        { "type": "internal", "driver": "mysql" },
        { "type": "external", "drivers": ["mysql", "mariadb"] }
      ],
      "bindings": [
        { "name": "WORDPRESS_DB_HOST", "value": "{host}:{port}" },
        { "name": "WORDPRESS_DB_NAME", "value": "{database}" },
        { "name": "WORDPRESS_DB_USER", "value": "{user}" },
        { "name": "WORDPRESS_DB_PASSWORD", "value": "{password}" }
      ],
      "note": "WordPress recommends MySQL 8.0+ or MariaDB 10.11+. This package bundles MySQL 8.4 for a single-node deployment."
    }
  }
}
```

#### 实例生成效果

**场景 A：安装实例 `wp-1uy84`（版本 `7.1`、内置数据库、绑定域名 `blog.example.com` 并关闭宿主机端口）**
- 实例 `docker-compose.yml`：
  - `wordpress`：写入 `container_name: wp-1uy84-wordpress`，移除宿主机 `ports`，保留 `depends_on: [mysql]`。
  - `mysql`：写入 `container_name: wp-1uy84-mysql`，`MYSQL_PASSWORD` 与 `MYSQL_ROOT_PASSWORD` 写入由字典驱动自动生成的 24 位随机密码（如 `Xk9mP2vL8qR4nT6wY1zB3cF5`）。
  - 注入外部网络 `websoft9`；NPM 配置 `blog.example.com -> wp-1uy84-wordpress:80`。
- 实例 `.env`：
  ```dotenv
  WP_HOME="https://blog.example.com"
  WP_SITEURL="https://blog.example.com"
  WORDPRESS_CONFIG_EXTRA=" define('WP_ALLOW_MULTISITE', true ); \n"
  WORDPRESS_DB_HOST=wp-1uy84-mysql:3306
  WORDPRESS_DB_USER=wordpress
  WORDPRESS_DB_PASSWORD=Xk9mP2vL8qR4nT6wY1zB3cF5
  WORDPRESS_DB_NAME=wordpress
  ```
- 内部端口按需开放：`mysql` 为 `"scope": "internal"`，管理端通过 `database-types.json` 识别默认端口 `3306/tcp`，支持在应用管理中按需开放宿主机端口（如 `"9005:3306"`）。

**场景 B：安装实例 `wp-2ab91`（版本 `latest`，共用实例 `wp-1uy84-mysql` 数据库）**
- 选择外接数据库，地址 `wp-1uy84-mysql`、端口 `3306`、库名 `wordpress_2`（共用同一数据库实例时使用独立库名与账号）。
- 实例 `docker-compose.yml`（自动裁剪 `mysql`、`depends_on` 与 `mysql_data`）：
  ```yaml
  services:
    wordpress:
      image: wordpress:latest
      container_name: wp-2ab91-wordpress
      restart: unless-stopped
      ports:
        - "9002:80"
      env_file: .env
      volumes:
        - wordpress:/var/www/html
        - ./src/php_exra.ini:/usr/local/etc/php/conf.d/php_exra.ini
        - ./src/websoft9-url.php:/usr/local/share/websoft9-url.php:ro

  volumes:
    wordpress:

  networks:
    default:
      name: websoft9
      external: true
  ```
- 实例 `.env` 写入 `WORDPRESS_DB_HOST=wp-1uy84-mysql:3306`、`WORDPRESS_DB_NAME=wordpress_2`，在 `websoft9` 网络内直连。

---

### 示例 L4：同端口多入口差异化凭据 + Profile 多形态服务（`litellm` / `ollama`）
- `litellm`：同一个 `4000` 端口下，`/ui/` 管理入口挂 `login` 账密凭据，`/` 接口入口挂 `apiKey` 凭据，直观体现 `credentials` 跟随 `endpoint` 的必要性。
- `ollama`：CPU 与 NVIDIA GPU 变体通过 Compose `COMPOSE_PROFILES` 按需激活。

#### 描述 `apps/litellm/variables.json`
```json
{
  "name": "litellm",
  "trademark": "LiteLLM",
  "release": true,
  "edition": [
    { "dist": "community", "version": ["v1.105.0"] }
  ],
  "services": {
    "litellm": {
      "scope": "public",
      "image": { "tagFrom": "edition" },
      "ports": [
        {
          "port": 4000,
          "public": true,
          "endpoints": [
            {
              "roles": ["admin"],
              "scheme": "http",
              "path": "/ui/",
              "credentials": [
                {
                  "type": "login",
                  "username": { "source": "env", "value": "UI_USERNAME" },
                  "password": { "source": "env", "value": "UI_PASSWORD" }
                }
              ]
            },
            {
              "roles": ["api"],
              "scheme": "http",
              "path": "/",
              "credentials": [
                {
                  "type": "apiKey",
                  "token": { "source": "env", "value": "LITELLM_MASTER_KEY" }
                }
              ]
            }
          ]
        }
      ],
      "secrets": [
        { "name": "LITELLM_MASTER_KEY", "generator": "secretKey" },
        { "name": "LITELLM_SALT_KEY", "generator": "base64" },
        { "name": "UI_PASSWORD", "generator": "password" }
      ]
    },
    "postgresql": {
      "scope": "internal",
      "providers": [
        { "type": "internal", "driver": "postgresql" },
        { "type": "external", "drivers": ["postgresql"] }
      ],
      "bindings": [
        { "name": "DATABASE_URL", "value": "{url}" }
      ]
    }
  }
}
```

#### 描述 `apps/ollama/variables.json`
```json
{
  "name": "ollama",
  "trademark": "Ollama",
  "release": true,
  "edition": [
    { "dist": "community", "version": ["0.18.0", "latest"] }
  ],
  "services": {
    "app-nogpu": {
      "scope": "public",
      "profile": "cpu",
      "image": { "tagFrom": "edition" },
      "ports": [
        {
          "port": 11434,
          "public": true,
          "endpoints": [{ "roles": ["api"], "scheme": "http", "path": "/" }]
        }
      ]
    },
    "app-nvidia": {
      "scope": "public",
      "profile": "nvidia",
      "image": { "tagFrom": "edition" },
      "ports": [
        {
          "port": 11434,
          "public": true,
          "endpoints": [{ "roles": ["api"], "scheme": "http", "path": "/" }]
        }
      ]
    }
  }
}
```
- 消费端通过在实例 `.env` 写入 `COMPOSE_PROFILES=cpu` 或 `COMPOSE_PROFILES=nvidia` 驱动 Portainer 原生激活对应服务。

---

### 示例 L5：运行时框架与镜像 Tag 模板（`django` / `sqlserver`）
- `django`：以 `python:3.13-slim` 为底座构建带 MySQL/MariaDB 驱动的运行镜像，选定版本通过 `versionEnv` 写入 `DJANGO_VERSION`；包含一次性初始化服务 `permissions`（`scope: "none"`）；无内置数据库容器，仅声明 `external` 数据库提供方。
- `sqlserver`：选定版本 `"2025"` 通过 `image.template: "{version}-latest"` 渲染为 `2025-latest`。

#### 描述 `apps/django/variables.json`
```json
{
  "name": "django",
  "trademark": "Django",
  "release": true,
  "edition": [
    { "dist": "community", "version": ["6.1.1", "5.2.17", "latest"] }
  ],
  "services": {
    "django": {
      "scope": "public",
      "versionEnv": "DJANGO_VERSION",
      "ports": [
        {
          "port": 8000,
          "public": true,
          "bindings": [
            { "name": "CSRF_TRUSTED_ORIGINS", "value": "{url}" }
          ],
          "endpoints": [
            {
              "roles": ["admin"],
              "scheme": "http",
              "path": "/admin/",
              "credentials": [
                {
                  "type": "login",
                  "username": { "source": "env", "value": "DJANGO_SUPERUSER_USERNAME" },
                  "password": { "source": "env", "value": "DJANGO_SUPERUSER_PASSWORD" }
                }
              ]
            }
          ]
        }
      ],
      "secrets": [
        { "name": "SECRET_KEY", "generator": "secretKey" },
        { "name": "DJANGO_SUPERUSER_PASSWORD", "generator": "password" }
      ],
      "providers": [
        {
          "type": "external",
          "drivers": ["postgresql", "mysql", "mariadb"]
        }
      ],
      "bindings": [
        { "name": "DATABASE_URL", "value": "{url}" }
      ],
      "note": "No database container by default (uses SQLite). Select an external PostgreSQL/MySQL/MariaDB database to inject DATABASE_URL."
    },
    "permissions": {
      "scope": "none"
    }
  }
}
```
- `sqlserver` 服务版本声明示例：`"sqlserver": { "scope": "public", "image": { "tagFrom": "edition", "template": "{version}-latest" }, ... }`。

---

### 示例 L6：多服务复杂拓扑（`graylog` / `erpnext`）
覆盖多服务同步更新镜像版本、同一 `"public"` 服务下推荐开启端口（`public: true`）与默认关闭端口（`public: false`）共存、入口级双阶段凭据（含各自 `note`）、SHA-256 派生密钥、跨服务地址绑定及初始化脚本解耦。

#### 6.1 `apps/graylog/.env` 与 `apps/graylog/variables.json`
```dotenv
GRAYLOG_PASSWORD_SECRET=9mP2xQ7vN5rT4bL8sD1fH6jK3wY5zE9uM2nB4vC7xZ0qLa1B2c3D4e5F6g7H8j9K
GRAYLOG_ROOT_PASSWORD=adminPassword123
GRAYLOG_ROOT_PASSWORD_SHA2=240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9
GRAYLOG_MONGODB_URI=mongodb://mongodb:27017/graylog
GRAYLOG_HTTP_EXTERNAL_URI=http://localhost:9001/
```

```json
{
  "name": "graylog",
  "trademark": "Graylog",
  "release": true,
  "edition": [
    { "dist": "community", "version": ["7.2"] }
  ],
  "services": {
    "graylog": {
      "scope": "public",
      "image": { "tagFrom": "edition" },
      "ports": [
        {
          "port": 9000,
          "public": true,
          "bindings": [
            { "name": "GRAYLOG_HTTP_EXTERNAL_URI", "value": "{url}/" }
          ],
          "endpoints": [
            {
              "roles": ["dashboard"],
              "scheme": "http",
              "path": "/",
              "credentials": [
                {
                  "type": "initial",
                  "username": { "source": "literal", "value": "admin" },
                  "password": { "source": "log", "value": "username 'admin' and password '([^']+)'" },
                  "note": "Read the temporary admin password from graylog container logs to finish initialization."
                },
                {
                  "type": "login",
                  "username": { "source": "literal", "value": "admin" },
                  "password": { "source": "env", "value": "GRAYLOG_ROOT_PASSWORD" },
                  "note": "Sign in with this account once initialization is complete."
                }
              ]
            },
            { "roles": ["api"], "scheme": "http", "path": "/api/" }
          ]
        },
        { "port": 5044, "public": false },
        { "port": 5140, "protocol": "tcp", "public": false },
        { "port": 5140, "protocol": "udp", "public": false },
        { "port": 5555, "protocol": "tcp", "public": false },
        { "port": 5555, "protocol": "udp", "public": false },
        { "port": 12201, "protocol": "tcp", "public": false },
        { "port": 12201, "protocol": "udp", "public": false },
        { "port": 13301, "public": false },
        { "port": 13302, "public": false }
      ],
      "secrets": [
        { "name": "GRAYLOG_PASSWORD_SECRET", "generator": "secretKey" },
        { "name": "GRAYLOG_ROOT_PASSWORD", "generator": "password" },
        { "name": "GRAYLOG_ROOT_PASSWORD_SHA2", "generator": "sha256", "from": "GRAYLOG_ROOT_PASSWORD" }
      ]
    },
    "datanode": {
      "scope": "none",
      "image": { "tagFrom": "edition" }
    },
    "mongodb": {
      "scope": "internal",
      "providers": [
        { "type": "internal", "driver": "mongodb" }
      ],
      "databases": [
        { "source": "literal", "value": "graylog" }
      ],
      "users": [],
      "bindings": [
        { "name": "GRAYLOG_MONGODB_URI", "value": "mongodb://{host}:{port}/{database}" }
      ],
      "note": "Uses bundled MongoDB 7.0 and managed Data Node; external database is not offered."
    }
  }
}
```
> `.env` 只需维护一行 `GRAYLOG_MONGODB_URI`，`graylog` 与 `datanode` 在 `docker-compose.yml` 中共同引用该变量；`mongodb` 通过 `"databases"` 与 `"users": []` 显式覆盖字典默认的认证模板，避免误生成无用的 MongoDB 密码；`GRAYLOG_HTTP_EXTERNAL_URI` 直接通过 `"{url}/"` 回写。

#### 6.2 `erpnext` 跨服务引用与脚本配置
1. **初始化脚本读取环境变量**：`apps/erpnext/src/create-site.sh` 使用环境变量等待依赖服务，不硬编码容器名：
   ```bash
   wait-for-it -t 120 "${DB_HOST}:${DB_PORT}"
   wait-for-it -t 120 "${REDIS_CACHE}"
   wait-for-it -t 120 "${REDIS_QUEUE}"
   ```
2. **非数据库跨服务地址绑定**：`frontend` 服务使用统一的 `bindings` 绑定 `backend` 与 `websocket` 容器地址：
   ```json
   "frontend": {
     "scope": "public",
     "image": { "tagFrom": "edition" },
     "ports": [
       {
         "port": 8080,
         "public": true,
         "endpoints": [{ "roles": ["web"], "scheme": "http", "path": "/" }]
       }
     ],
     "bindings": [
       { "name": "BACKEND", "value": "{service.backend}:8000" },
       { "name": "SOCKETIO", "value": "{service.websocket}:9000" }
     ]
   }
   ```
   实例 `erp-7x3m` 渲染结果为 `BACKEND=erp-7x3m-backend:8000`、`SOCKETIO=erp-7x3m-websocket:9000`（`dify` 中的 `CODE_EXECUTION_ENDPOINT`、`SSRF_PROXY_HTTP_URL` 等遵循同一规则）。

---

## 8. 边界与运行态约束规则

1. **多服务应用的主域名默认绑定顺序**
   - 当同一个应用包含多个带 HTTP(S) 端口的服务（如 `librechat` 的 `api` 与 `admin-panel`、`opensearch` 的 `opensearch-dashboards` 与 `opensearch`）时，按照 `services` 的声明顺序及服务内 `ports` 的数组顺序，默认将主域名绑定到首个含 `ui` 类角色（若无 `ui` 则取首个 HTTP/WS）且 `public: true`（或 `requireDomain: true`）的端口组。主界面服务应排在 `services` 首位。
2. **镜像预热与部署一致性**
   - 镜像预热（Prewarm）与实例安装复用同一套模板渲染逻辑（先应用 `edition` 版本映射、激活的 `COMPOSE_PROFILES` 与外接数据库裁剪，再提取最终 `services.*.image` 集合），确保预拉取镜像与实际启动镜像完全一致。
   - 若特殊镜像采用构建期后缀（如 `php` 的 `${DEPLOY_TIME}`），在模板改造时固定为基础镜像版本，不再依赖非标平台后缀变量。
3. **界面多语言职责归属（下线仓库 `i18n/`）**
   - 入口角色（`roles`）与凭据槽位（`username`/`password`/`token`/`apiKey`）均为固定枚举，由消费端前端统一提供多语言词条；极少数安装参数（`parameters[*].name`）直接使用上游标准原生环境变量名，不再在 `docker-library` 维护 `i18n/translation.json`。
4. **运行态容器定位与凭据读取**
   - 运行态操作（日志读取、文件读取、状态检查）优先通过 Docker Compose 标准标签 `com.docker.compose.project=<实例ID>` 与 `com.docker.compose.service=<服务键>` 定位容器；`<实例ID>-<服务键>` 作为容器未创建时的静态回退名。
   - `credentials` 取值来源统一为四种：`literal`（固定字面量）、`env`（读取实例持久化 `.env` / 容器环境变量）、`file`（读取容器内文件）、`log`（正则提取容器日志第 1 捕获组）。无预设凭据但需引导提示的入口（如 Odoo 首次打开建库向导）直接在 `endpoint` 上声明 `note`。
5. **多实例共用同一数据库的库名隔离**
   - 消费端提供“复用已有应用数据库”快捷方式时，自动使用 `<原默认库名>_<新实例后缀>` 作为新库名，并通过目标数据库的 `administration` 账号创建独立数据库与业务账号，防止覆盖已有实例数据。
6. **RFC 1123 实例命名与 `hostname` 处理**
   - 实例 ID 统一采用 `<app>-<随机后缀>`（不含下划线 `_`），因此 `<实例ID>-<服务键>` 天然是合法的 RFC 1123 主机名。
   - 原先为规避下划线而设置 `hostname: ${W9_RCODE}` 的服务（如 `teamcity`、`opensearch`、`zammad`、`milvus`）直接删去 `hostname` 并通过 `{service.<key>}` 绑定容器名；对单节点自引用监听地址的应用（如 `kafka` 的 `KAFKA_ADVERTISED_LISTENERS` 与 `KAFKA_CONTROLLER_QUORUM_VOTERS`），直接通过服务自身的 `bindings` 引用 `{service.kafka}`。
7. **动态端口以 Compose 映射为准**
  - 容器目标端口可以引用原生变量，不代表内外端口必须相同。对于 Airbyte 的 `9001:${AIRBYTE_NODE_PORT}`，修改宿主机端口只替换左侧，反代仍使用容器目标端口。
  - 只有 Compose 映射的两侧引用同一变量（如 Jitsi 的 `${JVB_PORT}:${JVB_PORT}/udp`）时，修改宿主机端口才通过更新该变量同时改变容器端口。应用监听和通告配置继续引用该原生变量，无需重复声明同名绑定；若上游使用另一个通告变量，可以通过 `{port}` 绑定传递。
8. **跨大版本异构 Compose 兜底（`versions/<版本>/`）**
   - 根目录存放默认推荐版本的基准 `docker-compose.yml`；当跨代版本导致依赖组件版本（如旧版应用绑定 `postgres:14`）或 Compose 结构不兼容时，按需在 `apps/<app>/versions/<版本>/` 下放置 `compose.override.yml`（局部差异合并）或独立 `docker-compose.yml`（全量替换），不在 `variables.json` 中引入条件分支。
9. **包内 `src/` 僵尸文件清理与 `.env` 统一保留规则**
   - `src/` 目录仅存放被 `docker-compose.yml`（`volumes` / `build`）实际引用的文件或固定约定网关配置 `src/nginx-proxy.conf`；清理无引用的历史残留（`get_version.sh`、`filelist`、`after_up.sh`、`encrypt.sh`、空占位 `src/README.md` / `READEME.md`）并移除空 `src/` 目录。
   - `.env` 在所有应用包目录中**统一保留**（即使移除 `W9_*` 后无必填生效变量，也保留文件与上游参考注释项，维持全库应用包目录结构一致）。

---

## 9. 配套改造影响范围与分阶段实施路径

**上游核对与变更前审批：** 迁移前核对目标版本的官方 Compose、环境变量及相关源文件。找不到对应部署文件时，可使用官方运行文档或镜像配置作为证据，并记录证据缺口。现有包是兼容性基线，不等同于上游原始配置。发现差异先记录；拟改变镜像版本、网络、认证、持久化卷或初始化行为时，先说明上游依据和对新老实例的影响，获得批准后再修改。只读核对和隔离环境的自动验收无需逐应用人工确认。

**迁移批次自动验收：** `libs app-check --batch --json` 自动发现所有新版应用包，执行应用门禁、原始 Compose 解析和实例渲染后的 Compose 解析。只验证当前批次时重复传入 `--app`。在专用测试主机上执行 `libs app-tests --isolated --app <app> --json`，逐个启动指定的临时项目，等待健康检查并探测 HTTP 或 TCP，完成后删除临时项目及其卷；端口冲突作为失败报告，不调整已有服务。临时运行不经过 Websoft9，不要求逐应用人工验收。通用探针不代表业务功能、UDP 媒体、持久化迁移或消费端安装已验证；需要这些覆盖时，另加针对该行为的自动用例。`libs app-tests --app <app>` 保留对已有部署执行应用用例的行为，`libs app-deploy` 仍负责实际部署。

本批运行证据与未覆盖项见[应用包迁移验收记录](app-package-migration-acceptance.md)。

本次重构属于跨仓库契约升级，除 146 个活跃应用包外，以下配套体系需同步更新（已按代码扫描盘点）：

| 模块类别 | 涉及范围（扫描计数） | 核心改造内容 |
|---|---|---|
| **公共字典与模板** | `metadata/variables.schema.json`、`database-types.json`、`secret-rules.json`、`metadata/templates/new-app/*`、`readme.jinja2` | 重写 JSON Schema；升级数据库字典 `databases`/`users` 结构与密钥规则字典；移除新建应用模板与 README 模板中的 `W9_*` 与 `first_startup_only`。 |
| **CLI 核心库（`cli/libs/`）** | 15 个模块（`validate.py`、`access.py`、`app.py`、`secret_audit.py`、`app_deploy.py`、`app_tests.py`、`app_build.py`、`docker_inputs.py`、`drift.py`、`newapp.py`、`readme.py`、`appstore_sync.py`、`contentful.py` 等） | 切换为解析 `services` 结构；实现 `libs` 本地部署/测试时的实例渲染与无 `W9_*` 校验；对齐 `app-info` 输出与 Contentful 同步字段。 |
| **CI 脚本与工作流** | 5 个文件（`ci/scripts/library_publish.py`、`maintenance_scan_review.py`、`.github/workflows/docker.yml`、`pr-checks.yml`、`contentful-sync.yml`） | 调整镜像构建输入解析（不再读取 `W9_REPO`/`W9_VERSION`）、商店发布包结构校验与维护扫描逻辑。 |
| **自动化测试套件** | 25 个测试文件（`cli/tests/*` 14 个、`tests/build/*` 8 个、`tests/skills/*` 2 个及 `conftest.py` 夹具） | 更新测试夹具与契约断言，覆盖 `services` 1:1 校验、`bindings` 渲染、字典继承覆盖与无 `W9_*` 门禁。 |
| **AI Skills 与提示词** | 15 个文件（`skills/new-app/*`、`skills/app-update/*`、`skills/update-assessment/*`、`skills/restore-app/*`、`skills/deploy-validation/*`） | 重写新建应用、升级评估、应用更新与归档恢复流程中的 `W9_*` 规则和 `variables.json` 编写规范；如涉及命令映射变更需执行 `make build-ai-commands`。 |
| **项目规范文档** | `AGENTS.md` 及 `docs/` 下约 23 份相关文档 | 合并或归档 `docs/w9-env-spec.md`、`app-access-spec.md`、`app-database-connection-spec.md`、`app-secret-spec.md`、`appstore-release-spec.md` 等旧契约描述。 |
| **下游消费端（`websoft9`）** | `apphub` 安装器、访问管理、数据库管理、密钥生成与镜像预热模块 | 对接新版 `services` 协议：实现无下划线实例 ID 生成、模板渲染器、外接数据库拓扑裁剪、`COMPOSE_PROFILES` 注入及四类凭据读取。 |

### 分阶段落地顺序（避免全仓大爆炸改动）

1. **阶段一：Schema、字典与 CLI 双轨支持**
   - 在 `cli/libs` 与 Schema 中先实现新版 `services` 结构的解析、渲染与门禁校验（保留旧格式兼容开关，确保改造期间现有 CI `make test` 不中断）。
2. **阶段二：8 个代表性样板应用端到端打通**
   - 选取 `ffmpeg`、`dsh`、`wordpress`、`litellm`、`ollama`、`django`、`graylog`、`erpnext` 完成改造，并与 `websoft9` 消费端联调跑通安装、绑域名、外接库、共用库与重建升级。
3. **阶段三：批量迁移全库 146 个应用**
   - 编写一次性 AST/YAML 自动转换脚本，将剩余应用的 `access` / `database` / `credentials` / `env.secrets` / `help` 及 `.env`、`docker-compose.yml` 批量转换为新结构，逐批跑通静态门禁与差异部署回归。
4. **阶段四：清理旧兼容层并收口 Skills、测试与文档**
   - 移除 CLI 旧格式兼容分支，全面更新 `metadata/templates/`、`skills/`、测试夹具、`AGENTS.md` 与 `docs/` 规范文档，正式下线 `docs/w9-env-spec.md`。

### 批次镜像预热与验收

1. **提前排下一批**：当前批次验收前，先确定下一批应用、待测版本、profile、依赖和每包核心探针。优先把独立轻量包合批；初始化、认证、持久化或共享依赖复杂的应用拆成小批。
2. **镜像提前预热**：下一批清单一旦确定，只要远端有足够空间，就可以在当前批次验证或上游核对期间独立拉取；不启动服务，不让下载阻塞验收。默认用 `docker compose config --images` 取清单，可选 profile 或跨包依赖只在相应场景纳入。限制并发，并为当前和下一批的镜像解包、数据卷与初始化写入留空间；空间不足时推迟预热，不继续排队下载。
3. **按影响范围验收**：只改应用包时，本地运行 `libs app-check --batch --app <app> --json`（重复 `--app` 覆盖本批），补跑直接相关的用例；有运行行为变更时做远端隔离验收。启动前从最终 Compose 或渲染实例重新提取镜像，核实已缓存，再用 `docker compose up --pull never`。修改共享 CLI、Schema、字典、模板、构建或发布逻辑时运行 `make test` 及相应门禁；交付时复用覆盖同一提交的 PR CI，无等效 CI 时补跑全量。现有 PR CI 门禁不变。
4. **验收后定向回收**：移除本次隔离项目的容器、网络与测试卷。仅按已验收镜像清单回收无运行或停止容器引用、且不再被待复验或待测试批次使用的标签。保留手测实例、共享依赖和已有数据，不强制删除、不全局 `prune`；回收后核实磁盘余量。
