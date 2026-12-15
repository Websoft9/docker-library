# docker-library 全仓优化方案

状态：三批已实施，本地验收通过，待合并评审。本文不另立规范。

## 目标与边界

让维护者能从任务找到入口，从入口找到规则和实现，并能判断旧模块该保留还是退役。覆盖根目录、应用包与归档、共享元数据、CLI、CI/CD、GitHub 工作流、Skills、文档和测试。此前的 [CLI 与 AI 工具链方案](ai-sdlc/cli-ai-toolchain-proposal.md)是局部改造记录，不代替本方案。

保持 [V3 包契约](app-package-redesign-spec.md)和 Appstore 交付格式不变。应用继续以目标版本的上游 Compose 为优先基线，保留独立运行能力。应用可以修正已证实的问题，但不因全仓整理而重写拓扑、原生变量或启动方式。不操作其他项目。

## 实施基线

草案以 `f8c9cb8b` 为差异归类参照。实施前重新记录实际 `HEAD`、暂存区及已有工作区变更，区分 V3 迁移、前期工具链和其他已有修改。代码和制品的改前对照以实施开始时实际使用的工作区版本为准，而不是直接用 `HEAD` 代替；记录涉及调用链的输入与结果，供改后复跑。

不要求清空工作区，也不擅自暂存或回退已有变更。遇到混合文件只改本轮负责的代码块，交付清单单列新增差异；如果无法区分归属或复现基线，先停止该项，不阻塞其他独立工作。

## 目标分工

沿用[仓库架构](architecture.md)的目录边界，默认原地优化。只有移动能消除双入口、明确归属或明显改善查找，并能验证调用方迁移时，才调整路径。

[仓库架构](architecture.md)说明目录归属；[DevOps 规范草案](devops-spec.md#26-layer-responsibilities)承接自动化分层与命令职责，待调用关系核清后按实际实现修订。[质量门禁](ai-sdlc/05-quality-gates.md)定义验收职责，[发布规范](appstore-release-spec.md)定义渠道与制品契约。本方案只记录要改什么、怎么验证，不并行维护另一套规则。

| 区域 | 应负责的事 | 不承担的事 |
| --- | --- | --- |
| 根目录与 `docs/` | 快速开始、维护导航、现行规范和历史索引 | 在多个入口重复定义同一条规则 |
| `apps/`、`archive/apps/` | 活跃应用的运行文件和应用测试；历史包保留在归档 | 将旧契约重新引入活跃包 |
| `metadata/` | Schema、共享字典、模板、目录及维护数据 | 把执行顺序或运行状态写成包契约 |
| `cli/` | 包检查、渲染、实例操作与证据输出等可重复操作 | 复制 CI 的触发、审批和发布渠道策略 |
| [Make](../Makefile)、[PowerShell](../make.ps1) 与 [Git hooks](../.githooks/README.md) | 本地入口、平台适配与触发本地检查 | 重写 CLI 或 CI 已经维护的同一条规则 |
| `ci/scripts/`、`.github/workflows/` | 发布工具、环境与凭据边界、触发、编排和制品交付 | 在工作流内重写已有的包校验和解析逻辑 |
| `skills/` 与各聊天、Issue 入口 | 维护判断、工作步骤与交接；适配器只负责参数和路由 | 分别维护同一套流程说明 |
| `cli/tests/`、`tests/` 与应用测试 | 分别验证工具、自动化契约和应用行为 | 用静态或离线结果冒充运行验收 |

## 问题清单

| 优先级 | 现有证据与影响 | 拟处理方式与验收 |
| --- | --- | --- |
| P1：共享代码重复（已处理） | [实例部署](../cli/libs/app_deploy.py)和[隔离检查](../cli/libs/package_checks.py)原先各自探测同名 Compose 项目的容器、卷和网络。两边已有保护，这是降低维护成本，不是紧急修复。 | 两处复用同一个探测规则；保留本地和远端执行方式及各自报错。 |
| P1：入口和发布职责 | [PR 检查](../.github/workflows/pr-checks.yml#L220)已复用 CLI 做包门禁；同一工作流还负责测试商店同步。[正式发布工作流](../.github/workflows/appstore-publish.yml#L216)生成并上传 Appstore 制品，[镜像工作流](../.github/workflows/docker.yml#L388)另管镜像晋升。名称相近但目标不同。 | 抽查何处重复解析包、校验候选或选择版本，只合并已证实重复的部分。保留三条交付路径、既有凭据边界和制品格式；运行证据不新增为发布门槛。 |
| P2：历史路径与旧代码 | V2 顶层 `access[]` 与 `W9_*` 环境变量规范已退役并删除；旧兼容代码是否仍服务归档、恢复或外部调用，不能只凭文件名判断。 | 为退役候选记录实际调用者、替代能力及保留理由。有调用者先迁移；外部依赖未知则标为未确认。保留归档只读和恢复预览的回归覆盖。 |
| P2：活跃应用与共享契约 | 包契约已有工具型、数据库和多服务等示例，但全仓静态通过并不代表默认运行、部署行为或文档一致。 | 从代表性形态抽样核对 README、默认 Compose、元数据和测试的职责；相同问题才批量修复。仅在运行行为改变时部署验证对应应用。 |
| P3：文档、Skills 和目录导航 | [根 README](../README.md)与[架构总览](architecture.md)已经纠正部分旧说明；Issue 与聊天适配器已复用 canonical Skills。尚未证明需要搬目录。 | 为新增、更新、检查、发布和恢复提供各自可追踪的入口。删掉重复的现行规则，保留历史链接和兼容说明；使用生成器校验适配器，不手改生成文件。 |

## 实施与验收

1. **首批收口共享逻辑**：交付一处共用的 Compose 项目资源探测规则、两个调用点及回归测试；同时交付包检查、镜像晋升、正式制品发布、测试商店同步四条调用链的简表，列出入口、输入、规则所有者、产出和测试。发布相关代码只有在证明相同规则重复且能做改前改后对照时才改；否则保留现状并记录理由。
2. **处理旧模块与应用问题**：对已确认的候选统一做保留、迁移或退役；核对应用包与归档边界。合并前明确每项的替代入口、可独立回退范围及覆盖测试。活跃包不做无依据的批量改写。
3. **统一入口并做最终验收**：把实际改动回写到架构、根入口、相关规范和 Skills，核对生成资产与文档链接。运行 `make test`；涉及共享包契约或校验路径时跑全库包门禁，涉及单包时按变更范围跑对应门禁和运行检查。未执行的部署、发布或外部会话逐项注明。

**发布对照**：涉及发布链改动时，用固定的包输入、候选记录、渠道和前一版 manifest，离线比较改前改后的 manifest、包文件清单和增量发布范围。时间戳等非确定值固定后再比较；渠道选择、触发条件、凭据隔离和失败拦截应保持一致。验证不上传制品、不写测试商店、不读取或记录凭据值。

**完成标准**：关键命令有明确入口且行为不回归；合并的规则只有一处实现；退役项无已知未迁移调用者；应用仍可独立运行，Appstore 制品和发布边界不变。不能证明收益的目录调整不做。

**确认点**：只需先确认整体范围、保留边界和实施顺序。确认后，同一调用链内的常规修改合并推进；只有要改变包或制品契约、删除仍有人使用的入口、改变发布策略或扩大到其他项目时，才另行确认。

## 首批实施记录

以 `f8c9cb8b` 为差异归类参照，实施时暂存区为空，工作区已有 736 个变更项。其中部署、包检查和测试文件已有前期修改，本批只新增[共享探测](../cli/libs/docker_project.py)、两个调用点及[部署回归](../cli/tests/test_app_deploy.py)，未移动或回退已有内容。改前与改后的同一组 8 项定向测试均通过；扩展测试覆盖已有容器、卷、网络和探测失败时拒绝启动，隔离用例也验证不误触发清理。

| 调用链 | 入口与输入 | 规则所有者与产出 | 回归覆盖 |
| --- | --- | --- | --- |
| 包检查 | [PR 检查](../.github/workflows/pr-checks.yml)按变更范围传入应用；非应用专属变更走全库检查 | CLI 的 `app-check --batch` 和 `app-tests --check-cases`，输出包门禁与用例定义结果 | [工作流分流](../tests/build/test_copilot_workflow.py)、[包契约](../cli/tests/test_services_contract.py) |
| 镜像晋升 | [镜像工作流](../.github/workflows/docker.yml)传入构建计划和运行记录，或显式来源 | [镜像晋升脚本](../ci/scripts/image_publish.py)解析来源、选择摘要和执行晋升，输出晋升记录；不组装 Appstore 制品 | [镜像晋升测试](../tests/build/test_image_publish.py) |
| 正式制品发布 | [Appstore 工作流](../.github/workflows/appstore-publish.yml)传入渠道、包源和历史索引 | [制品构建](../ci/scripts/library_publish.py)生成包、校验和、manifest 与增量索引；[上传脚本](../ci/scripts/appstore_upload.py)负责交付 | [制品测试](../tests/build/test_library_publish.py)、[发布工作流测试](../tests/build/test_appstore_workflow.py) |
| 测试商店同步 | [PR 检查](../.github/workflows/pr-checks.yml)按应用传入经验证的候选或当前默认版本 | [候选校验](../ci/scripts/image_candidate.py)复用 [CLI 暂存与同步](../cli/libs/appstore_sync.py)的包准备路径；产出测试商店的应用目录，不发布正式制品 | [候选校验](../tests/build/test_image_candidate.py)、[同步测试](../cli/tests/test_appstore_sync.py) |

本批未证实需要合并的发布规则：候选校验已共享暂存路径，正式制品和测试商店的产出不同。因此不修改发布逻辑，也不执行上传或同步。下一阶段核对旧模块调用者与活跃应用的实际问题，再按已证实的范围处理。

## 第二批实施记录

| 核查项 | 证据与决定 |
| --- | --- |
| 旧 `app-verify` | 当前仓库未查到活跃命令或调用方。沿用 `app-check --batch`、`app-tests --isolated` 和 `app-acceptance` 的分工，不恢复旧入口。 |
| 旧 CLI 选项 | [扫描命令](../cli/libs/versions.py)保留已弃用的 `max_pages` 参数；[Contentful 命令](../cli/libs/main.py)的 `--update-machine` 仍传给[实现](../cli/libs/contentful.py)，用于拒绝与覆盖选项并用。未找到仓库内调用不代表外部调用不存在，本批不移除。结果中的 `update-machine` 是动作值，不是旧选项的调用证据。 |
| 归档和恢复 | [CLI](../cli/README.md)仍记录旧包读取能力，[恢复 Skill](../skills/restore-app/SKILL.md)区分旧包预览与 V3 恢复。保留历史文档、兼容读取和无副作用预览。 |
| 活跃应用 | 对照 WordPress、FFmpeg、PostgreSQL、Graylog、Kong 的默认镜像、端口声明和 README。确认 [FFmpeg](../apps/ffmpeg/README.md)是唯一生成空端口表的活跃包，修正[共享模板](../metadata/templates/readme.jinja2)和该 README，并用[生成回归](../cli/tests/test_readme.py)保护有端口和无端口两种输出。未改包拓扑或发布行为。 |

## 第三批与最终验收

- [根 README 的维护导航](../README.md#maintainer-entry-points)集中链接新增、更新、检查、正式发布、归档及恢复入口。[架构](architecture.md)、[CLI](../cli/README.md)和 [Skills](../skills/README.md)链接回该导航，分别维护目录职责、命令契约和操作流程。没有移动目录或更改生成适配器。
- `make test` 共 1,108 项通过；`libs app-check --batch --json` 的 146 个活跃包通过静态门禁；`make build-ai-commands ARGS=--check` 校验 33 个适配器与 11 条命令定义一致。根导航 11 处任务链接和 3 处回链通过校验。
- 验收针对当前工作区，不代表已合并。未执行真实实例部署、制品上传、测试商店同步或外部会话端到端。未改变 V3 包契约、应用运行拓扑及发布策略；发布实现未改，因此未做改前改后的制品对照。后续结构调整或旧入口退役需另有调用证据，不作为本轮遗留实施项。

## 合并评审交接

当前分支同时承载 V3 迁移和后续优化，不能把整个工作区差异归给本方案。按以下范围审阅；这些是评审分组，不要求按目录机械拆分提交。

| 评审分组 | 合并前看什么 | 回退边界 |
| --- | --- | --- |
| V3 应用迁移与共享契约 | 结合 [V3 规范](app-package-redesign-spec.md)和[迁移验收](app-package-migration-acceptance.md)，配对检查应用声明、Schema、CLI 与制品读取路径。静态门禁和运行证据分别判断。 | 相互依赖的应用声明与共享契约一起处理，不单独回退 Schema 或批量回退应用目录。 |
| 本轮仓库优化 | 按上文三批审查 Compose 项目隔离、无端口 README、维护入口和旧 CLI 兼容决策。涉及同一文件的既有迁移内容按差异块区分。 | 共享探测与两个调用点一起回退；README 输出与维护导航可分别回退。 |
| 密钥规则说明 | [规则字典](../metadata/secret-rules.json)与规范示例只同步英文说明；全量声明核对覆盖 146 个包、135 项生成器引用。 | 字典说明与规范示例一起回退；不涉及应用声明或生成逻辑。 |

评审通过后，以实际拟合并提交及其 PR 检查结果为准。当前记录只证明本地验收，不替代运行验收或发布结果。

### 提交候选清单

归类基线：`origin/main` 为 `ad68a32a`，当前提交 `f8c9cb8b` 已包含一批 V3 迁移；以下清单针对 `HEAD` 之外的工作区差异。清单不等于暂存内容。

| 范围 | 处理方式 | 候选文件或差异 |
| --- | --- | --- |
| V3 迁移 | 按应用包及跨包依赖审，不整目录暂存 | 146 个 `variables.json` 的 V3 声明差异及其对应的 Compose、环境、脚本和测试；[共享 Schema](../metadata/variables.schema.json)、[声明校验与生成](../cli/libs/services.py)、[应用信息](../cli/libs/app.py)和对应测试。文档只纳入配套契约差异。 |
| Compose 项目隔离 | 新模块整份；其余文件只取相关差异，并验证依赖顺序 | 整份纳入[共享探测](../cli/libs/docker_project.py)；从[部署](../cli/libs/app_deploy.py)、[包检查](../cli/libs/package_checks.py)、[部署测试](../cli/tests/test_app_deploy.py)、[服务契约测试](../cli/tests/test_services_contract.py)取隔离入口、探测、失败处理和回归。若调用点依赖同块的 V3 改动，先提交依赖，再提取隔离改动。 |
| 无端口 README | 三份整文件差异一起纳入 | [生成模板](../metadata/templates/readme.jinja2)、[FFmpeg README](../apps/ffmpeg/README.md)、[生成测试](../cli/tests/test_readme.py)。 |
| 架构与维护入口 | 架构、Skills 入口与本方案整份；根 README、CLI 说明只取本轮相关差异 | [架构](architecture.md)、[Skills 入口](../skills/README.md)、[根 README](../README.md)的维护导航与快速开始修正、[CLI 说明](../cli/README.md)的职责说明和导航回链。 |
| 密钥英文说明 | 字典整份；规范只取七条说明 | [规则字典](../metadata/secret-rules.json)和 [V3 规范 §5.2](app-package-redesign-spec.md#52-metadatasecret-rulesjson)的七条 `description` 一起提交。同段其他规范变化留在 V3 组。 |
| CLI 验收工具链 | 独立审阅，暂不并入以上优化提交 | [验收汇总](../cli/libs/app_acceptance.py)、[测试](../cli/tests/test_app_acceptance.py)和[工具链记录](ai-sdlc/cli-ai-toolchain-proposal.md)，连同 CLI 注册、`app-verify` 退役与对应文档一起审。 [运行证据台账](../metadata/app-runtime-evidence.json)保留在工作区，待核对记录来源与纳入范围。 |
| CI/CD 和制品 | 暂不纳入仓库优化提交 | [PR 工作流](../.github/workflows/pr-checks.yml)、[镜像候选校验](../ci/scripts/image_candidate.py)和[制品构建](../ci/scripts/library_publish.py)有独立行为变更，连同对应测试另审；涉及制品行为的变更按上文做固定输入对照。 |
| 未确认归属的差异 | 暂不纳入，不删除 | 其余文档、Skills、应用新增文件及脚本删除，先确认所在包、Compose 引用或工作流依赖。不能仅凭路径或修改时间认定属于本轮。 |

提交时先排好 V3 依赖，再逐组核对 `git diff --cached`；同一差异块有两种目的时，按依赖顺序提交。对拟合并的最终范围重新运行门禁。

### 整体 PR 就绪检查

2026-12-10：用临时 Git 索引将完整工作区候选与 `origin/main` 的 `067c53ed` 合成验证快照，未改变真实暂存区。主线的仅目录发布与候选中的 Appstore 变更可无冲突合并。

| 检查 | 结果 |
| --- | --- |
| CLI、构建、Skills | 快照中 `make test` 共 1,112 项通过；33 个命令适配器与 11 条定义一致。 |
| 应用包和测试定义 | 146 个活动包通过静态门禁，146 个应用的测试定义检查通过。 |
| Appstore 制品 | 用相同应用、目录、渠道、时间及历史输入比较合并前后，全量与无应用变化时的增量 manifest、归档条目和分包范围一致。全量生成 146 个分包，增量未重建分包。未上传或同步。 |
| 自定义镜像 | PR 构建输入检测识别 PocketBase 和 Strapi；实际候选镜像构建和相应部署验证由 PR 流程执行，未在本地快照运行。 |
| 运行验收 | 当前 146 个包均无匹配修订的运行证据，其中 28 个有历史记录、118 个无记录。静态门禁不代表默认配置启动、入口可用或迁移行为验收。 |

**提 PR 与合并分开**：完整候选快照已满足本地提 PR 检查。正式 PR 必须包含与其共享契约相互依赖的应用、CLI、工作流、制品和验收输入；上表的评审分组不是把独立变更从完整 PR 隐去。提交内容若与验证快照不同，按最终范围重跑相关门禁。合并前还需 PR 检查和适用的部署验证通过；不将缺失运行证据写成通过。
