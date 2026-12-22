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
1. **取得并保存平台实例 ID**：由消费端分配稳定且唯一的平台实例 ID，原样用作容器命名前缀。包渲染不另加应用名或随机码，也不规定平台如何生成 ID。新装前校验实例 ID 和所有派生容器名是否满足命名要求，并在目标宿主机上检查冲突。重建、升级或绑定域名不改变实例 ID。
2. **按服务键计算容器名**：Compose 服务键与 `variables.json` 顶层 `name` 完全相同时，容器名直接使用 `<实例ID>`；其他服务使用 `<实例ID>-<服务键>`。没有同名服务，或同名服务未在当前拓扑中部署时，所有实际部署的服务都带后缀。不声明或推断主容器；命名只影响容器名，不改 Compose project、服务键、`hostname` 或反代入口选择。
3. **生成并持久化实例密钥**：首次安装时按 `secrets` 与 `database-types.json` 规则生成随机密钥并持久化存储；实例重建或升级时直接复用已存储密钥，不自动轮换。
4. **渲染实例配置文件**：写入容器名、共享网络、目标镜像版本、端口映射、数据库连接变量、域名 URL 与用户输入参数，输出最终的 `docker-compose.yml` 与 `.env`。

**实例状态归消费端管理。** 应用包只声明模板和生成规则；升级时由消费端将原实例的密钥、域名和端口选择传入渲染，并沿用原 Compose project 与数据卷。实例状态不写回应用包，也不为此扩展 `variables.json`。包更新应尽量保持服务键、卷键和变量名稳定；确需做不兼容变更时，在应用文档说明迁移要求。

**命名规则的落地边界**：同名服务省略后缀仅适用于新实例，消费端尚待实现；本仓参考渲染器仍为所有服务输出 `<实例ID>-<服务键>`。既有实例保留原容器名、Compose project 和卷，不能因升级静默更名。

例如，平台分配的实例 ID 若为 `wordpress-1uy84`，WordPress 的 `wordpress` 服务使用 `wordpress-1uy84`，`mysql` 服务使用 `wordpress-1uy84-mysql`。示例 ID 的外观不是应用包要求。WordPress Pro 没有与 `wordpresspro` 同名的服务，`varnish` 和 `wordpress` 都保留各自的服务后缀；反代按端口组指向 `varnish`，无需为它指定主容器。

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
- **容器命名与跨实例互访**：先按第 2 节生成 `服务键 -> 容器名` 映射，再写入 `container_name`。同一宿主机上的应用可通过目标服务的实际容器名在 `websoft9` 网络内互通，无需开放宿主机端口。
- **域名与 HTTPS 反代**：Nginx Proxy Manager（NPM）位于 `websoft9` 网络内，转发至绑定端口组所属服务的实际容器名及容器端口，并通过该端口组的 `bindings` 回写外部访问地址。

### 3.2 特殊网络与内部地址处理规则
1. **保留自定义网络与特殊网络模式**：
   - 模板中显式声明的额外自定义网络（如 `internal: true` 隔离网）原样保留，仅将 `default` 网络指向 `websoft9`。
   - 使用 `network_mode: host` 或 `network_mode: "service:..."` 的服务保持原样，不注入 `networks` 字段。
2. **内部服务地址绑定**：
  - **数据库连接地址**：通过数据库服务的 `bindings`（`{host}`）写入该服务键对应的容器名（如 `wordpress-1uy84-mysql`）。
  - **非数据库跨服务地址**：`{service.<目标服务键>}` 只查当前实例渲染后实际部署的 `服务键 -> 容器名` 映射，不查其他实例，也不直接写入裸服务键。目标不存在或在所选拓扑中不可用时，对需要该绑定的服务报错，不回退到同名服务。访问其他实例必须显式选择目标实例、服务及其网络地址。
  - **多实例避免串线**：实例 ID 不同也不能替代最终容器名冲突检查，因为某实例的无后缀名称可能与另一实例的带后缀名称相同。消费端应在目标 Docker 宿主机上原子预留最终容器名或串行执行检查与分配，再写入绑定和反代目标；若仍有冲突则停止部署，不覆盖已有容器、不静默更改已保存的实例 ID。共享网络上的 Compose 短别名（如 `mysql`、`redis`）仍可能重复，不能因为绑定改成唯一容器名就认为所有原生短名都安全。逐包检查原生环境变量、挂载配置和应用通告地址；依赖短别名的内部通信优先留在实例私网，或在上游支持时用原生变量注入唯一地址。不要未经验证把私网改成共享网络或批量改写短名。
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
| `W9_ID` | 删除；消费端按第 2 节用平台实例 ID 和服务键计算容器名，供 `container_name` 和地址绑定共用。 |
| `W9_NETWORK` | 删除；消费端生成实例 Compose 时注入外部网络 `websoft9`。 |
| `W9_POWER_PASSWORD` | 删除；内置数据库密码由 `metadata/database-types.json` 的 `users[*].password` 自动生成，应用密码在对应服务的 `secrets` 中声明 `"generator": "password"`。 |
| `W9_RCODE` | 删除；密码使用 `secrets` 的生成器，容器命名使用平台实例 ID，不另生成随机码。 |
| `W9_ENCRYPT_PASSWORD` / `W9_LOGIN_PASSWORD_HASH` | 删除；使用 `secrets` 的派生规则（如 `sha256`、`bcrypt_base64`）或容器初始化脚本对原生明文密码计算。 |
| `W9_LOGIN_USER` / `W9_LOGIN_PASSWORD` / `W9_LOGIN_API_KEY` / `W9_LOGIN_JWT_SECRET` | 删除；`.env` 直接使用应用原生变量（如 `TYPESENSE_API_KEY`、`JWT_SECRET`、`SETTING_ZULIP_ADMINISTRATOR`），并在对应 `endpoint` 的 `credentials` 声明读取来源。 |
| `W9_*_SET` / `W9_ZULIP_*` | 删除；`.env` 直接使用上游原生变量，需要安装期填写的项在对应服务的 `parameters` 声明（标签展示与多语言由消费端统一处理，本仓移除 `i18n/`）。 |

---

### 4.3 消费端兼容与接管规则

包格式和已安装实例的格式是两个独立状态。包读取时，根级 `services` 存在则进入 V3 校验；类型不符、服务引用无效或版本覆盖不兼容时直接报出对应错误，不回退旧解析器。没有 `services` 的包仅在消费端明确支持并通过旧格式校验时进入旧分支；不要用应用名、镜像版本或 `.env` 中是否出现 `W9_*` 推断格式。先确定所选版本的有效 Compose，再按有效服务、端口和启用的 profile 渲染；若当前消费端不支持所需版本覆盖或拓扑，安装前报错。

| 场景 | 消费端处理 |
|---|---|
| 从 V3 包新装 | 以 `services` 和公共字典为输入，按声明写入原生环境变量及 Compose 配置。不要补造旧 `W9_*` 变量，也不要把旧版与新版字段合并后渲染。 |
| 操作已安装的旧实例 | 启停、重建与改域名按该实例已部署的配置和对应的旧契约执行；仓库出现同名 V3 包不触发接管。不支持旧实例操作时，明确提示，不套用 V3 模板。 |
| 将旧实例迁到 V3 | 作为显式操作。备份已部署的配置与数据，逐包核对原生变量的去向、网络、入口、实际数据库及凭据、容器名、节点身份和卷映射。只有能够按原身份、原数据和原凭据重建，或者有已批准的迁移步骤时，才能切换；缺少必要状态时停止。 |
| 既有 V3 实例升级 | 选择目标包版本后，以原实例保存的密钥、数据库选择、参数、入口和端口渲染。对删除或改义的服务键、环境变量、卷或绑定，先核对迁移说明；不以新模板的默认值覆盖已有业务状态。 |

旧 WordPress 通过 `W9_ID`、`W9_NETWORK` 和 `W9_POWER_PASSWORD` 等变量配置运行；V3 分别由实例命名与网络渲染、数据库凭据及原生绑定处理。映射的是用途，不是给旧键做全局字符串替换：已有 MySQL 业务密码和 root 密码须各自继承，应用连接须使用实际业务账号，不能因为旧模板用过一项通用密码就将两者合并。

消费端应保存实例使用的包格式与版本、实际部署配置、Compose project、服务与容器映射、卷映射、启用的 profile、数据库选择、参数、端口和域名，以及可恢复的密钥引用。升级前预检这些值和目标包是否兼容，并保留可回退的配置；数据库结构已升级时，回退配置不等同于回退数据，按应用的备份恢复方案处理。不能用当下仓库模板反推旧实例的实际状态。

## 5. 公共字典规范与数据库绑定机制（`metadata/`）

### 5.1 `metadata/database-types.json` 与 `bindings` 的协同关系

`metadata/database-types.json` 定义**数据库服务端（Provider）的标准参数来源**，应用 `variables.json` 中的 `bindings` 定义**业务消费端（Consumer）接收连接值的目标变量**，两者统一使用 `{host}`、`{port}`、`{database}`、`{user}`、`{password}`、`{url}` 6 个占位符衔接（不再使用 `${users[*].user}`、`${host}` 这类旧 JSONPath 语法）：

数据库连接由应用安装向导接收时（如 Drupal），显式声明 `"bindings": []`。仍保留 `providers`，以便生成内置库凭据或在选择外部库时裁剪内置服务；不向应用注入连接变量。

```json
{
  "mysql": {
    "images": ["mysql"],
    "tools": ["phpmyadmin", "cloudbeaver"],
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
> `tools` 为推荐数据库管理工具列表（最多 2 个），优先列出 `apps/` 中已有的应用名，其次是常见外部工具或内置管理界面。

#### 两步关联与取值流程（以 WordPress + MySQL 为例）
1. **第一步：构造 6 个标准连接属性**
   - **选择内置数据库（`type: "internal", driver: "mysql"`）时**，消费端读取 `database-types.json["mysql"]`（若应用服务自身显式声明了 `databases` 或 `users` 则整段覆盖字典默认值）与模板中的 `mysql` 服务配置：
    - `{host}`：查数据库服务键对应的容器名，如 `wordpress-1uy84-mysql`。
     - `{port}`：取字典默认端口 `3306`。
     - `{database}`：按有效 `databases` 列表读取 `mysql` 服务模板中的 `MYSQL_DATABASE` 原值（得到 `"wordpress"`，保留不改；`databases: []` 表示无固定库名）。
     - `{user}`：在有效 `users` 列表中选取 `usage` 含 `"application"` 的账号项（单账号引擎直接取唯一项；`users: []` 表示确认无认证），读取 `MYSQL_USER` 原值（得到 `"wordpress"`，保留不改）。
    - `{password}`：首次安装对有效 `users[*].password` 中 `source == "env"` 的密码变量（`MYSQL_ROOT_PASSWORD`、`MYSQL_PASSWORD`）分别调用 `password` 生成器，按字典默认长度（当前 16 位）写回实例 `mysql` 服务，并取 `application` 账号的密码作为 `{password}`。重建或升级沿用原实例密码。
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
密钥生成字典统一定义随机值与派生值生成器（底层统一使用密码学安全随机数 `secrets`；常规应用省略长度直接使用字典默认长度，仅算法有严格字节/字符数要求时在服务 `secrets` 项上显式覆盖 `length` 或 `bytes`；Base64 规则默认保留 `=` 填充，`padding: false` 时输出无填充格式，例如 `base64url` 的 32 字节输出为 43 个字符）：

```json
{
  "password": {
    "type": "random",
    "charset": "alphanumeric",
    "length": 16,
    "description": "A random alphanumeric password, 16 characters by default. Override the count with length. Contains no URI or shell special characters."
  },
  "secretKey": {
    "type": "random",
    "charset": "alphanumeric",
    "length": 32,
    "description": "A random alphanumeric key for signing seeds and internal tokens, 32 characters by default. Override the count with length."
  },
  "hex": {
    "type": "random_bytes",
    "encoding": "hex",
    "bytes": 16,
    "description": "16 random bytes by default, encoded as 32 hexadecimal characters. Override the byte count with bytes."
  },
  "base64": {
    "type": "random_bytes",
    "encoding": "base64",
    "bytes": 32,
    "description": "32 random bytes by default, encoded as standard Base64. Override the byte count with bytes."
  },
  "fernet": {
    "type": "random_bytes",
    "encoding": "base64url",
    "bytes": 32,
    "description": "32 random bytes encoded as URL-safe Base64."
  },
  "base64url": {
    "type": "random_bytes",
    "encoding": "base64url",
    "bytes": 32,
    "padding": false,
    "description": "32 random bytes encoded as unpadded URL-safe Base64, 43 characters by default."
  },
  "jwt": {
    "type": "jwt",
    "algorithm": "HS256",
    "description": "Updates iat and exp in the template JWT payload and re-signs it with the key specified by from."
  },
  "sha256": {
    "type": "hash",
    "algorithm": "sha256",
    "description": "Computes the hexadecimal SHA-256 digest of the plaintext value specified by from."
  }
}
```

### 5.3 `metadata/access-types.json`
入口角色（`endpoints[*].roles`）与应用层协议（`endpoints[*].scheme`）统一复用 `metadata/access-types.json` 公共字典。传输层协议由端口组的 `protocol`（`tcp` / `udp`）单独声明。字典只定义允许的角色与协议组合及地址格式；端口发布、实际可达性和域名反代按本规范的访问规则另行判断。
- **`roles`（按 `ui` -> `api` -> `infra` 分类）**：`web`、`admin`、`dashboard`、`notebook`、`remote-desktop`（`ui` 类）；`api`、`metrics`、`gateway`（`api` 类）；`db`、`mq`、`ssh`（`infra` 类）。
- **`schemes`**：`http`、`https`、`ws`、`wss`（`url` 地址模型，允许 `path` 与 `query`）；`grpc`、`grpcs`、`ssh`、`mysql`、`postgresql`、`mongodb`、`rethinkdb`、`redis`、`mssql`、`oracle`、`bolt`、`amqp`、`kafka`、`stomp`、`openwire`（`hostport` 地址模型，不允许 `path` 与 `query`）。

---

### 5.4 数据库与密钥：消费端决策

- **先确认数据库选项，再处理连接。** `database-types.json` 提供驱动的默认端口、连接串模板及账号/库字段来源，不为每个包自动开通所有驱动。只展示该服务 `providers` 声明的选项；有内置项时，无外接选择就用包的默认内置拓扑。仅声明 `external` 的服务未选择外接时，不生成空连接串、不覆盖原生默认值；只有包本身允许无外接库启动时才能继续（例如默认用 SQLite 的运行时框架）。切换数据库是单独操作，不等于迁移数据，不自动删除原数据库卷。
- **区分建库账号与业务账号。** 「连接已有数据库」只使用用户提供的业务连接参数，不隐式创建库或账户。「创建独立库和业务账号」仅在消费端明确支持且用户选择时使用 `administration` 凭据执行；`initialization` 按包声明用于初始化，不等同于业务账号。应用、worker 和初始化容器按各自绑定取值，不把管理凭据当作缺失业务凭据的回退。参考渲染器的 `external_db` 每个服务只接收一组凭据；需要区分多个角色时，消费端须提供对应流程与绑定能力，否则不能宣称支持该拓扑。显示与写入规则见[数据库消费流程](app-database-connection-spec.md#5-websoft9-consumption-workflow)。
- **区分密钥的来源和生命周期。** 密钥规则字典定义生成方式，不存放实例密钥。首次安装只为启用服务中声明生成、且没有有效实例值的项生成密钥；内置数据库按声明处理，其业务密码只生成一次并同步给对应绑定。外接凭据使用用户选择的值或密钥引用，不生成替代值。派生密钥先解析源密钥，再按声明生成；同一个源及其派生值作为一组保留。升级、重建或改域名时复用原值，不因字典默认长度变化而轮换。既有实例缺失原有密钥时先恢复，不能补随机值尝试；新增密钥只有在应用升级约定允许时才初始化。
- **先保存，再部署；敏感值不进公开产物。** 首装重试应复用已分配的实例 ID 和已生成的密钥；若部署已部分成功，不重新生成密钥，以免与已初始化的数据卷不匹配。参考渲染器接收 `existing_secrets`，并不代替消费端持久化或恢复。备份和部署配置需受权限保护，日志、公开预览及诊断脱敏；模板示例值、数据库连接串和已生成密钥不能混为同一类可公开信息。密钥轮换须走应用支持的显式流程，并同步所有引用方。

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

  // 2. 应用可选版本列表：只写一条，version 数组即全部可选版本；第一个值就是默认版本
  "edition": [
    { "dist": "community", "version": ["7.1", "latest"] }
  ],

  // 2.1 可选：仅当某个非默认版本的服务拓扑或访问入口与默认版本不同才写。
  //     键必须是 edition 中已声明、且非默认的版本；值是完整的 services，整体替换根级声明。
  //     未声明的版本沿用根级 services。requirements 所有版本共用，不按版本覆盖。
  // "versionServices": { "8-core": { ... } }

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
          "usage": "web-access",              // 必填：整个端口的用途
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
| **端口级 `ports[*].bindings`** | `{url}` | **访问 URL**：必须包含实际对外的协议，如 `http://exam.com`、`https://exam.com` 或 `http://192.0.2.10:9001`；不能只写 `exam.com`。需尾斜杠时写 `"{url}/"` |
| | `{host}` | 外部访问主机，不含 `http://` 或 `https://`（如 `exam.com`）。HTTP 类入口需要时保留非默认端口，如 `192.0.2.10:9001`；SSH 等非 HTTP 端口为纯主机名或 IP |
| | `{port}` | 宿主机实际映射的外部端口号（如 Gitea SSH `"9022"` 写入 `SSH_PORT`） |
| **服务级 `services.<svc>.bindings`** | `{host}` / `{port}` / `{database}` / `{user}` / `{password}` | 内置或外接数据库的连接属性，由 `providers`、`metadata/database-types.json` 和所选数据库配置确定 |
| | `{url}` | **数据库连接串（敏感）**：按所选数据库驱动的 `url` 模板生成，可能含账号和密码，与应用访问 URL 无关 |
| | `{service.<key>}` | 查第 2 节定义的目标服务 `<key>` 的实际容器名（如 `"{service.backend}:8000"`） |
| | `{instanceId}` | 当前平台实例 ID，也是新实例的容器命名前缀；寻址具体服务仍用 `{service.<key>}`，不假定存在无后缀容器 |

保留已有 `{url}` 语法，按 `bindings` 的声明位置确定含义，不按目标环境变量名推断，也不在两种作用域之间回退。消费端文档与界面分别使用「访问 URL」和「数据库连接串（敏感）」；数据库连接串不作为访问链接展示，日志和诊断输出应脱敏。绑定中的 Compose 原生变量引用 `${VAR}` 不作为上述占位符解析。渲染后的配置保留该引用，由 Compose 展开。

### V3 访问声明

- **服务职责**：`services.<服务键>.purpose` 可声明服务在应用中的主要职责，例如 `search`。即使服务没有端口也可声明；已有内置数据库 `provider` 能明确表达职责时，不必重复填写。它不改变服务执行行为或 `scope`。
- **端口用途**：每个 `ports[]` 条目都必须声明 `usage`，无论是否有 `endpoints`。它描述整个端口的用途，如 `beats`、`syslog`；`endpoints[].roles` 描述每个访问入口，不替代 `usage`。用途不影响端口标识、发布、域名、反代或探针，也不证明应用已启动对应监听。
- 两个字段均使用稳定的英文小写连字符标识，以字母开头，最多 64 个字符。命名和取证规则见[新建应用 Skill](../skills/new-app/SKILL.md#service-and-port-naming)；不设置独立词表。
  `libs app-import` 生成的是待核对的草稿；应根据上游资料核实预填的用途，并替换无法识别用途时生成的 `unclassified`。

- **声明来源**：入口写在 `services.<服务键>.ports[]`，由所属服务键、容器端口和传输协议标识端口组，不另填 V2 的顶层 `access[]`、端口组 `id` 或 `service`。原 `rootUrl`、`host`、`mappedPort` 目标改用同一端口组下的 `bindings`（分别绑定 `{url}`、`{host}`、`{port}`）。无入口的应用不声明端口组；不要补 `access: []`。仍运行 `libs app-check --app <app> --gate access` 校验。
- **Version routing:** Root `services` describe the root Compose. A selected `versionServices[version]` replaces the complete root declaration, regardless of edition order. Version assets resolve in this order: mapped `versionDirs` shared directory, then own `versions/<version>/`, then root Compose and `.env`. A `versionDirs` entry `{ "directory": "<version>", "versions": ["<version>"] }` maps the listed declared versions to `versions/<directory>/`; the directory version implicitly uses it, must be the highest numeric version in the group, and groups may not duplicate, self-reference, or chain versions. Resolve declarations and assets before ports, endpoints, and credentials. All versions in a distribution share `requirements`.
- **映射与访问分开**：`public` 控制宿主机端口默认发布，不等于运行态可达或支持反代。应以最小开放为默认：仅为安装后立即使用的界面或核心协议端口开启直连；维护、采集和需要额外配置的端口按需开放，纯内部端口不作为访问入口。反代按实例实际服务与容器端口定位，不依赖宿主机发布。HTTP(S) / WebSocket 端口组可作为域名候选，仍需核对网关与上游协议；不能用 `roles` 或 `kind` 判断反代能力。字典的 `address: url` 仅是展示格式，不代表已绑定域名，也不是数据库连接串。
- **内部服务端口边界**：`scope: internal` 服务仅在“非数据库、常驻监听、用户按需开放后可直接使用且暴露风险可控”时声明 `ports`。此类端口一律 `public: false`，不支持域名，不得声明 `requireDomain: true` 或 `requireHttps: true`。内部服务端口声明不要求改动上游 Compose 的 `ports` 或 `expose`，声明值应基于上游文档或运行态监听核实；`scope: public` 服务声明端口仍须在 Compose 的 `ports` 或 `expose` 中有对应监听证据。内置数据库端口继续由 `metadata/database-types.json` 继承，不重复声明；一次性初始化、迁移、权限引导及不监听端口的 worker/sidecar 不声明端口，完全不监听的服务使用 `scope: "none"`。需要外部客户端额外配置才能连通的协议（如 Kafka `advertised` 地址）、必须经前置网关鉴权才能访问的后端以及无鉴权的内部管理/调试端口不声明；确需支持时先改造应用包配置并验证，再按本规则声明。`libs app-check --gate access` 校验上述约束。
- **域名选择**：同一端口组的多个入口共享域名，各自的 `path` 只用于访问链接，不代表网关重写。不同端口组分别绑定。默认优先推荐含 `ui` 的域名候选组；没有 UI 候选时取首个可绑定域名的组。不能按容器名或 SSH 等非 HTTP/WebSocket 入口选主域名。
- **安装与更新**：`requireDomain` 为真时须在安装前提供有效域名，运行期不得删除最后一个有效域名。`requireHttps` 为真时须提供 HTTPS/WSS 入口，不得开放明文直连绕过 TLS。增删别名且生效主地址未变时，只更新网关；切换主域名或协议、删除主域名时，先决定新主域名或有效直连回退，再重算绑定。仅在绑定值实际变化且应用需要时更新运行配置或重建，按各应用的初始化限制执行。

#### 消费端如何解析端口级 `{url}`

1. **定位端口组**：以服务键、解析后的容器端口、协议定位绑定所在组。先确定该组的域名、对外协议和最终发布端口，不使用其他组的域名，也不根据容器名推断。
2. **域名优先**：域名输入可以是 `exam.com`，但回写 `{url}` 时用网关配置实际生效的对外协议构造完整地址，不能仅凭域名或容器监听协议推断 HTTPS。网关仅提供 HTTP 时写 `http://exam.com`；网关提供 HTTPS 且以 HTTPS 作为主访问协议时写 `https://exam.com`，即使它在内网以 HTTP 转发。宿主机端口映射可以关闭；内网反代仍指向实际服务容器名和容器端口。多个域名中只有该组当前选定的主域名参与回写。
3. **无域名时用直连**：只有该组发布了可供用户访问的端口，且直连满足 `requireDomain` / `requireHttps` 的限制，才使用平台提供的可达宿主机地址、入口协议和实际发布端口。使用标准 URL API 构造，仅省略协议默认端口，正确处理 IPv6。
  - **没有用户可达入口时不造地址**：容器名、容器 IP 或网关的上游地址不是用户访问 URL，不能用来填这个占位符。需要 `{url}` 的安装或配置操作应提示先提供有效入口；只有包支持无入口启动时，才可保留其原生默认值继续启动，并且不提供访问链接。访问面板仍可按[入口展示规则](app-lifecycle-ux-spec.md#1-entry-first)显示入口状态和已确认的容器间地址，不把该地址作为浏览器链接。不得把旧地址继续当作有效入口，也不要为了满足绑定自动开放公网。
4. **回写与刷新**：`{url}` 不含尾斜杠、入口 `path`、查询参数或片段；访问链接另行拼接 `endpoints[].path`。按绑定目标键更新实例 `.env` 或对应的原生 `environment`，不改包模板，不全局替换旧字符串。安装、切换主域名、改变对外协议、直连地址或端口后，用同一规则重算；运行配置按本节的域名生命周期规则更新。服务级数据库 `{url}` 仍是按驱动生成的连接串，不走此流程。
5. **主动关闭用户入口**：先检查关闭后是否还有满足应用要求的域名或已发布端口；有则用剩余入口重新计算绑定。若关闭会违反应用的入口要求，则拒绝变更并说明原因。允许关闭且没有剩余入口时，撤销对应路由或端口映射，并移除面板的旧链接；不要把 `{url}` 渲染成空值，也不要因此修改应用保存的站点地址。以 WordPress 为例，关闭 `https://blog.example.com` 的反代后，面板不再提供该链接，但不清空 `WP_HOME` 和 `WP_SITEURL`；日后绑定新域名，再用新 URL 回写。这只适用于用户主动关闭入口；探测失败只更新访问状态，不改变路由或配置。

WordPress 的 `WP_HOME` 和 `WP_SITEURL` 都在 `wordpress:80/tcp` 组绑定 `{url}`，因此得到相同的访问 URL。数据库连接不使用 `{url}`，而是将 `{host}:{port}` 写入 `WORDPRESS_DB_HOST`，例如 `wordpress-1uy84-mysql:3306`。

**WordPress 包的兼容处理并非消费端规则。** 该包通过 `auto_prepend_file` 加载 [PHP 引导脚本](../apps/wordpress/src/websoft9-url.php)，把环境变量转成 WordPress 常量。变量已有 `http://` 或 `https://` 时，脚本保留该协议；只在收到旧配置的裸主机时，才按 `X-Forwarded-Proto` 判断是否补 `https://`，否则补 `http://`。该头还用于让 WordPress 感知网关终止的 HTTPS 请求，不能替代配置中的访问 URL。网关需为上游设置正确的转发协议头；消费端仍应写入完整 URL，不能依赖脚本把已写入的 `http://` 升级为 `https://`。

WordPress 模板中的 `WP_HOME` 和 `WP_SITEURL` 默认留空，此时脚本不覆盖 WordPress 自身的站点地址。留空不必然导致应用不可访问：如果已有入口且 WordPress 保存的地址正好正确，仍可访问；如果保存的是旧域名、IP 或协议，则可能跳回旧地址或生成错误链接。因此为 WordPress 配置或切换了有效的用户入口时，两项都应回写。如果完全没有路由给用户，写入两个变量也不会让应用可达。

| 组配置 | `WP_HOME` 与 `WP_SITEURL` | 管理入口链接 |
|---|---|---|
| 主域名 `blog.example.com`，外部 HTTPS，关闭端口映射 | `https://blog.example.com` | `https://blog.example.com/wp-admin` |
| 无域名，宿主机 `192.0.2.10`，发布 `9001:80` | `http://192.0.2.10:9001` | `http://192.0.2.10:9001/wp-admin` |

下游验收至少覆盖两次新装命名互不冲突、重建保持命名、域名关闭直连、无域名直连、更改发布端口、切换主域名或对外协议，以及关闭和恢复最后一个用户入口。本仓参考渲染器可接受带协议的域名地址；输入裸域名时，它按端口元数据选择默认协议，不会探测网关 TLS。消费端已确定实际协议时应传入完整地址。参考渲染器也可能为未发布且无域名的组计算回退值，不得把该值当作用户可达地址。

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
- **实例生成效果**：`ffmpeg` 为 `scope: "none"`，管理端展示运行状态与终端，禁止开放端口；选 `latest` 且平台实例 ID 为 `ffmpeg-9k2p7` 时，实例 Compose 写入 `image: linuxserver/ffmpeg:latest`、`container_name: ffmpeg-9k2p7` 及 `websoft9` 网络。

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
          "usage": "web-access",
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
          "usage": "web-access",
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

**场景 A：应用名 `wordpress`、实例 ID `wordpress-1uy84`（版本 `7.1`、内置数据库、绑定 HTTPS 域名并关闭宿主机端口）**
- 实例 `docker-compose.yml`：
  - `wordpress`：服务键与包名同名，直接使用平台实例 ID，写入 `container_name: wordpress-1uy84`，移除宿主机 `ports`，保留 `depends_on: [mysql]`。
  - `mysql`：写入 `container_name: wordpress-1uy84-mysql`，为应用账号和 root 分别生成密码。
  - 注入外部网络 `websoft9`；NPM 配置 `blog.example.com -> wordpress-1uy84:80`。
- 实例 `.env`：
  ```dotenv
  WP_HOME="https://blog.example.com"
  WP_SITEURL="https://blog.example.com"
  WORDPRESS_CONFIG_EXTRA=" define('WP_ALLOW_MULTISITE', true ); \n"
  WORDPRESS_DB_HOST=wordpress-1uy84-mysql:3306
  WORDPRESS_DB_USER=wordpress
  WORDPRESS_DB_PASSWORD=<与_MYSQL_PASSWORD_相同的实例密码>
  WORDPRESS_DB_NAME=wordpress
  ```
- 内部端口按需开放：`mysql` 为 `"scope": "internal"`，管理端通过 `database-types.json` 识别默认端口 `3306/tcp`，支持在应用管理中按需开放宿主机端口（如 `"9005:3306"`）。

**场景 B：应用名 `wordpress`、实例 ID `wordpress-2ab91`（版本 `latest`，使用场景 A 的数据库）**
- 选择外接数据库，地址 `wordpress-1uy84-mysql`、端口 `3306`、库名 `wordpress_2`（共用同一数据库实例时使用独立库名与账号）。
- 实例 `docker-compose.yml`（自动裁剪 `mysql`、`depends_on` 与 `mysql_data`）：
  ```yaml
  services:
    wordpress:
      image: wordpress:latest
      container_name: wordpress-2ab91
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
- 实例 `.env` 写入 `WORDPRESS_DB_HOST=wordpress-1uy84-mysql:3306`、`WORDPRESS_DB_NAME=wordpress_2`，在 `websoft9` 网络内直连。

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
          "usage": "web-access",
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
          "usage": "api-access",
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
          "usage": "api-access",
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
          "usage": "web-access",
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

An image that requires registry credentials declares `"image": { "tagFrom": "edition", "pullAuth": true }` on its effective service. Omit `pullAuth` for images that do not need credentials. This marker does not store a registry address or credentials; see [Registry Authentication](appstore-release-spec.md#registry-authentication).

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
      "purpose": "log-management",
      "image": { "tagFrom": "edition" },
      "ports": [
        {
          "port": 9000,
          "public": true,
          "usage": "web-access",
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
        { "port": 5044, "public": false, "usage": "beats" },
        { "port": 5140, "protocol": "tcp", "public": false, "usage": "syslog" },
        { "port": 5140, "protocol": "udp", "public": false, "usage": "syslog" },
        { "port": 5555, "protocol": "tcp", "public": false, "usage": "raw-log" },
        { "port": 5555, "protocol": "udp", "public": false, "usage": "raw-log" },
        { "port": 12201, "protocol": "tcp", "public": false, "usage": "gelf" },
        { "port": 12201, "protocol": "udp", "public": false, "usage": "gelf" },
        { "port": 13301, "public": false, "usage": "graylog-forwarder-data" },
        { "port": 13302, "public": false, "usage": "graylog-forwarder-config" }
      ],
      "secrets": [
        { "name": "GRAYLOG_PASSWORD_SECRET", "generator": "secretKey" },
        { "name": "GRAYLOG_ROOT_PASSWORD", "generator": "password" },
        { "name": "GRAYLOG_ROOT_PASSWORD_SHA2", "generator": "sha256", "from": "GRAYLOG_ROOT_PASSWORD" }
      ]
    },
    "datanode": {
      "scope": "none",
      "purpose": "search",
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
         "usage": "web-access",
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
  - 运行态操作（日志读取、文件读取、状态检查）优先通过部署时保存的 Compose project 与服务键对应的 Docker 标签定位容器；静态回退使用实例保存的容器名映射。
   - `credentials` 取值来源统一为四种：`literal`（固定字面量）、`env`（读取实例持久化 `.env` / 容器环境变量）、`file`（读取容器内文件）、`log`（正则提取容器日志第 1 捕获组）。无预设凭据但需引导提示的入口（如 Odoo 首次打开建库向导）直接在 `endpoint` 上声明 `note`。
5. **多实例共用同一数据库的库名隔离**
   - 消费端提供“复用已有应用数据库”快捷方式时，自动使用 `<原默认库名>_<新实例后缀>` 作为新库名，并通过目标数据库的 `administration` 账号创建独立数据库与业务账号，防止覆盖已有实例数据。
6. **RFC 1123 实例命名与 `hostname` 处理**
  - 用作网络主机名的最终容器名应满足 RFC 1123；消费端在部署前校验实例 ID 和实际派生名。命名不合法时，报告具体目标；不得静默改写实例 ID 或 Compose 服务键。
  - `container_name` 是容器定位和网络寻址用的名称，`hostname` 可能是应用节点身份的一部分；消费端不得因写入前者而自动删除或替换后者。原先只为规避下划线设置的 `hostname`，也应先确认不参与持久化目录、集群发现、许可证或证书校验，再按应用单独变更。RabbitMQ 的 Mnesia 数据目录依赖节点名，Wazuh 的节点名与证书配置也需一起核对。
  - `{service.kafka}` 可以用于 Kafka 单节点配置中确实需要**内部可达地址**的监听器通告和控制器地址；不替换节点 ID、监听绑定地址或外部通告地址。涉及命名、宿主名或网络的改动，至少验证默认启动、同应用双实例并行时各自连到自己的依赖，以及保留同卷重建后原节点身份和数据；不能以模板渲染成功替代这些运行验证。
7. **动态端口以 Compose 映射为准**
  - 容器目标端口可以引用原生变量，不代表内外端口必须相同。对于 Airbyte 的 `9001:${AIRBYTE_NODE_PORT}`，修改宿主机端口只替换左侧，反代仍使用容器目标端口。
  - 只有 Compose 映射的两侧引用同一变量（如 Jitsi 的 `${JVB_PORT}:${JVB_PORT}/udp`）时，修改宿主机端口才通过更新该变量同时改变容器端口。应用监听和通告配置继续引用该原生变量，无需重复声明同名绑定；若上游使用另一个通告变量，可以通过 `{port}` 绑定传递。
8. **Incompatible version configurations (`versions/<version>/` and `versionDirs`)**
  - Root `services` describe the root Compose. Root image and environment bindings must match a version in `edition` using forward substitution; never derive application versions from image tags. New named instances require an explicit version where more than one exists. Saved instances keep their original selection.
  - Versions that share identical Compose and `.env` assets may use a `versionDirs` group instead of duplicating version directories. Each entry has `directory` (a declared version and the highest numeric version in the group) and a non-empty `versions` array of other declared versions; the directory version implicitly uses `versions/<directory>/` and must not be listed in `versions`. A version may appear in only one group, and a directory version may not be mapped by another group. Resolve the selected version's layout in this order: `versionDirs` directory, own `versions/<version>/`, then root Compose and `.env`. A mapped directory must contain `docker-compose.yml`; `.env` is required when any grouped version declares `versionServices`, otherwise the root `.env` is the fallback. Its `src/`, when present, replaces root `src/`.
  - A version with the same service declarations may merge `versions/<version>/compose.override.yml` or replace Compose with a full `docker-compose.yml`. A version-local `.env` replaces the root `.env` when present.
  - When the service topology or access contract differs, declare the complete map in `versionServices[<version>]` and ship `docker-compose.yml` and `.env` (plus `src/` when used) in the resolved version directory. The declaration and source assets replace the root equivalents without fallback or merging. Every `versionServices` key and every `versionDirs` directory/version must appear in `edition`, regardless of list order.

### Multiple distributions

Keep single-distribution apps flat. For a multi-distribution app, the root `variables.json` is an index with `edition` entries that exactly match the version lists in the child manifests. Do not put an installable Compose file at the index root. Each `apps/<app>/<dist>/` is a complete package with its own `variables.json`, Compose, `.env`, `tests/`, `Notes.md` and optional `versions/`. Each child declares the parent app name, a single matching edition, its own upstream and release status, and shared requirements for that child's versions.

Choose a distribution explicitly when more than one is present. The publisher filters unreleased distributions from the archive and rewrites the published `edition` index; an app with no released children is omitted. Before releasing an index package, verify the consumer supports the layout and the selected distribution's install contract.

An unpublished V3 package may use `requirements.cpu: "unverified"` when upstream has not specified a value. A released package must declare a positive numerical CPU requirement.
  - Only publish such a version after verifying that the consumer selects declarations by version before resolving access; a consumer that reads only the root `services` would describe the wrong ports. An unlisted version is not an install option and is excluded from the edition gate.
  - `app-check --batch` compares root Compose version bindings against the default rendering and validates each declared version and its profiles, using the declarations that apply to that version. Follow [app-update](../skills/app-update/SKILL.md) for per-version upstream checks and isolated runtime validation. Static checks do not prove startup, core behavior, or consumer support.
  - Suites without image-tag or environment-based version bindings declare a single release version. Pin the upstream release, Compose, and environment samples, and verify the actual services, images, configuration, and initialization assets. Keep superseded versions in history or earlier artifacts.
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
| **项目规范文档** | `AGENTS.md` 与相关规范 | V3 访问声明以本文为准；V2 顶层 `access[]` 规范已退役，不再保留文档或校验分支。其他公共契约按各自职责维护。 |
| **下游消费端（`websoft9`）** | `apphub` 安装器、访问管理、数据库管理、密钥生成与镜像预热模块 | 对接新版 `services` 协议：实现主服务选择及命名映射、端口主地址解析与回写、外接数据库拓扑裁剪、`COMPOSE_PROFILES` 注入及四类凭据读取。 |

### 分阶段落地顺序（避免全仓大爆炸改动）

1. **阶段一：Schema、字典与 CLI 双轨支持**
   - 在 `cli/libs` 与 Schema 中先实现新版 `services` 结构的解析、渲染与门禁校验（保留旧格式兼容开关，确保改造期间现有 CI `make test` 不中断）。
2. **阶段二：8 个代表性样板应用端到端打通**
   - 选取 `ffmpeg`、`dsh`、`wordpress`、`litellm`、`ollama`、`django`、`graylog`、`erpnext` 完成改造，并与 `websoft9` 消费端联调跑通安装、绑域名、外接库、共用库与重建升级。
3. **阶段三：批量迁移全库 146 个应用**
   - 编写一次性 AST/YAML 自动转换脚本，将剩余应用的 `access` / `database` / `credentials` / `env.secrets` / `help` 及 `.env`、`docker-compose.yml` 批量转换为新结构，逐批跑通静态门禁与差异部署回归。
4. **阶段四：清理旧兼容层并收口 Skills、测试与文档**
  - Remove obsolete authoring guidance and references from templates, skills, tests, and documentation. Keep legacy readers only where a supported archive or migration path still requires them; retire those readers separately after verifying their callers.

### 批次镜像预热与验收

1. **提前排下一批**：当前批次验收前，先确定下一批应用、待测版本、profile、依赖和每包核心探针。优先把独立轻量包合批；初始化、认证、持久化或共享依赖复杂的应用拆成小批。
2. **镜像提前预热**：下一批清单一旦确定，只要远端有足够空间，就可以在当前批次验证或上游核对期间独立拉取；不启动服务，不让下载阻塞验收。默认用 `docker compose config --images` 取清单，可选 profile 或跨包依赖只在相应场景纳入。限制并发，并为当前和下一批的镜像解包、数据卷与初始化写入留空间；空间不足时推迟预热，不继续排队下载。
3. **按影响范围验收**：只改应用包时，本地运行 `libs app-check --batch --app <app> --json`（重复 `--app` 覆盖本批），补跑直接相关的用例；有运行行为变更时做远端隔离验收。启动前从最终 Compose 或渲染实例重新提取镜像，核实已缓存，再用 `docker compose up --pull never`。修改共享 CLI、Schema、字典、模板、构建或发布逻辑时运行 `make test` 及相应门禁；交付时复用覆盖同一提交的 PR CI，无等效 CI 时补跑全量。现有 PR CI 门禁不变。
4. **验收后定向回收**：移除本次隔离项目的容器、网络与测试卷。仅按已验收镜像清单回收无运行或停止容器引用、且不再被待复验或待测试批次使用的标签。保留手测实例、共享依赖和已有数据，不强制删除、不全局 `prune`；回收后核实磁盘余量。
