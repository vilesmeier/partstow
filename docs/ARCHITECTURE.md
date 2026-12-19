# PartStow — 系统架构设计

版本：V1.2（架构建议草案，含 v1.1.0/v1.2.0 增量）　日期：2026-12-19

关联：[产品需求文档](PRD.md) · [功能清单](FEATURES.md)

本方案以已确认产品约束和正式项目名称 PartStow 为基线，包括不实现采购单价、金额、币种和成本记录，暂不实现条形码、二维码及扫码标签。V0.1.0 已按本架构实现基础后端、前端、迁移与测试；V0.2.0 在开发树中增加项目、版本化 BOM、缺料、采购需求/订单/收货、项目领用、替代料、附件安全预览和业务导出；V1.0.0 开发树增加外部物料 Provider 适配层、人工确认与来源追溯、API Token/Scope、OpenAPI/Swagger 契约和运维验证脚本；V1.1.0 开发树增加可选 AI 适配与人工确认候选流程、本地 PDF 文本层解析、自然语言受控查询、确定性器件比较、只读 MCP Server 与事务型 Outbox Webhook；V1.2.0 开发树按 BOM-01～BOM-14 增加 BOM 工程档案/复制、明细与批量/位号/DNP、多级 BOM 固定子版本与树、递归展开与限制、版本生命周期/复制/归档、版本差异与影响、EDA 模板/增量导入、物料与子 BOM Where-used、多根备料分析、采购来源协同、多形态导出及 AI/MCP/Webhook 扩展。实现决策见 [ADR-0002](decisions/ADR-0002-v0.1.0-implementation.md)、[ADR-0003](decisions/ADR-0003-v0.2.0-workflow.md)、[ADR-0004](decisions/ADR-0004-external-material-providers.md)、[ADR-0005](decisions/ADR-0005-api-tokens-and-scopes.md)、[ADR-0006](decisions/ADR-0006-ai-intelligence.md)、[ADR-0007](decisions/ADR-0007-mcp-and-webhooks.md) 与 [ADR-0008](decisions/ADR-0008-bom-engineering.md)。真实 Authelia 4.39.28 已在 V0.1.0 历史阶段验证登录/退出/映射；Docker 镜像与反向代理组合尚未在该开发环境完成实机验证，真实 DigiKey 凭据与真实 AI Provider 凭据也尚未提供。

## 1. 架构决策

采用模块化单体，不为小团队引入独立微服务。各领域模块共享同一数据库，通过应用服务协同，关键库存/收货操作使用同一数据库事务。默认使用 SQLite、本地附件；可配置 PostgreSQL，不强制依赖 Redis、MinIO 或消息队列。

| 模块 | 建议 | 目的 |
|---|---|---|
| 架构 | Modular Monolith | 降低部署与跨服务事务复杂度 |
| 前后端 | 分离开发，同源交付 | 独立 REST API，生产环境单镜像 |
| Web 前端 | Vue 3、TypeScript、Vite、Vue Router、Pinia、Naive UI | 响应式界面与类型化开发 |
| API 后端 | Python、FastAPI、Pydantic | REST 数据验证和 OpenAPI |
| ORM 与迁移 | SQLAlchemy 2.x、Alembic | 支持两种目标数据库及可追踪迁移 |
| 数据库 | SQLite 默认，PostgreSQL 可选 | 轻量个人部署，保留并发扩展 |
| 认证 | 原生 OIDC + 本地管理员 | 对接 Authelia 并保留恢复途径 |
| 文件 | 本地目录 + 外部链接 | 易备份、不重复管理技术资料 |
| 后台任务 | 受控进程内任务，任务记录持久化 | 不为初版导入和集成引入 Redis |
| CI/CD | GitHub Actions / Gitea Actions + Docker | 适配 GitHub 和 Gitea 开发流程 |
| 文档 | Markdown / MkDocs Material | 版本化需求、开发及运维文档 |

具体组件版本应在技术选型和兼容性测试中锁定。SQLite 写竞争显著增加时，优先切换 PostgreSQL，而不是首先拆分微服务。切换配置不等同于迁移既有业务数据。

## 2. 系统上下文

```mermaid
flowchart TB
    U["用户（PC / 手机 / 平板）"] -->|HTTPS| R["OpenResty 反向代理"]
    R --> A["PartStow Docker 容器"]
    A -->|OIDC| O["Authelia"]
    A -->|授权查询| E["外部物料 API"]
    A -->|默认| S[("SQLite")]
    A -.->|可选| P[("PostgreSQL")]
    A --> F["本地附件 /data/attachments"]
    U -.->|访问外链| G["Gitea / Paperless-ngx / 厂商网站"]
    S --> B["一致性备份"]
    P --> B
    F --> B
    B --> C["Backrest / Restic → 腾讯云 COS"]
```

- 默认仅对可信反向代理开放应用上游；应用自己验证用户身份及权限。
- Gitea、Paperless-ngx 通过外链关联；核心系统运行不依赖这些外部服务。
- 外部 API 查询失败不阻断本地物料及库存功能。

## 3. 内部架构与模块职责

```mermaid
flowchart TB
    UI["Vue 响应式 Web UI"] --> API["FastAPI /api/v1"]
    API --> AUTH["认证 / RBAC / 审计 / 校验"]
    AUTH --> MAT["Material 主数据"]
    AUTH --> INV["Inventory 库位/批次/结存"]
    AUTH --> PRJ["Project 项目/BOM"]
    AUTH --> PUR["Purchase 采购/收货"]
    AUTH --> DAT["Data 搜索/导入导出"]
    AUTH --> ATT["Attachment 本地文件/外链"]
    AUTH --> EXT["Integration 外部适配器"]
    PRJ --> MAT
    PRJ -->|查询可用量| INV
    PUR -->|同事务调用| INV
    PUR --> MAT
    DAT --> MAT
    DAT --> INV
    EXT -->|候选确认| MAT
    MAT --> REP["Repository / Unit of Work"]
    INV --> REP
    PRJ --> REP
    PUR --> REP
    DAT --> REP
    ATT --> REP
    REP --> ORM["SQLAlchemy / Alembic"]
    ORM --> DB[("SQLite 或 PostgreSQL")]
    ATT --> FS["本地附件目录"]
```

| 层次 | 职责 |
|---|---|
| Presentation | Vue 页面、导航、表单、列表、权限感知 UI；客户端校验不能替代后端 |
| API | 请求 DTO、权限守卫、分页、输入验证、标准错误码及请求 ID |
| Application | 业务用例、事务边界、跨模块协同、导入任务、审计 |
| Domain | 库存规则、单位精度、状态机、缺料算法；不依赖 HTTP 与 UI |
| Infrastructure | ORM、Repository、数据库迁移、文件存储、OIDC 客户端、外部 Provider |
| Worker（按需） | 长导入或外部查询任务受控执行，记录任务状态；重启可识别未完成任务，不承诺自动续跑 |

库存写入只能通过 Inventory Service。采购收货不直接绕过库存服务写表。项目缺料分析仅查询库存，不自动预留或下单。

## 4. 数据模型

### 4.1 ER 图

```mermaid
erDiagram
    CATEGORY ||--o{ CATEGORY : parent
    CATEGORY ||--o{ PART : classifies
    CATEGORY ||--o{ PARAMETER_DEFINITION : defines
    PARAMETER_DEFINITION ||--o{ PARAMETER_VALUE : validates
    PART ||--o{ PARAMETER_VALUE : has
    MANUFACTURER o|--o{ PART : makes
    PART ||--o{ SUPPLIER_PART : sourced
    SUPPLIER ||--o{ SUPPLIER_PART : sells
    PART ||--o{ STOCK_LOT : has
    STOCK_LOT ||--o{ STOCK_ITEM : balances
    LOCATION ||--o{ LOCATION : parent
    LOCATION ||--o{ STOCK_ITEM : stores
    STOCK_ITEM ||--o{ STOCK_MOVEMENT : records
    PART ||--o{ PART_ATTACHMENT : links
    ATTACHMENT ||--o{ PART_ATTACHMENT : attached
    PROJECT ||--o{ BOM : owns
    BOM ||--o{ BOM_VERSION : versions
    BOM_VERSION ||--o{ BOM_ITEM : contains
    PART o|--o{ BOM_ITEM : matched
    PART ||--o{ PURCHASE_REQUEST : requires
    PROJECT ||--o{ PURCHASE_REQUEST : sources
    BOM_VERSION ||--o{ PURCHASE_REQUEST : sources
    SUPPLIER ||--o{ PURCHASE_ORDER : receives
    PURCHASE_ORDER ||--o{ PURCHASE_ITEM : includes
    PART ||--o{ PURCHASE_ITEM : purchases
    PURCHASE_ITEM ||--o{ PURCHASE_ALLOCATION : fulfills
    PURCHASE_REQUEST ||--o{ PURCHASE_ALLOCATION : allocated
    PURCHASE_ORDER ||--o{ RECEIPT : receives
    RECEIPT ||--o{ RECEIPT_ITEM : includes
    PURCHASE_ITEM ||--o{ RECEIPT_ITEM : against
    RECEIPT_ITEM ||--o{ STOCK_MOVEMENT : posts
    PROJECT o|--o{ STOCK_MOVEMENT : attributes
    BOM_VERSION o|--o{ STOCK_MOVEMENT : attributes
    USER ||--o{ USER_IDENTITY : identifies
    USER ||--o{ USER_ROLE : assigned
    ROLE ||--o{ USER_ROLE : grants
    USER o|--o{ AUDIT_LOG : generates
```

图中为主要业务关系，未穷尽标签、替代件、冲销等辅助关系。一个未匹配 BOM 行可以无物料引用。采购分配关联表支持跨来源需求合并；采购需求通过 `source_ref` JSON 保存贡献的 BOM 行快照。

### 4.2 数据表设计

建议主键使用稳定 UUID（公共 API 字符串）；独立维护可读的内部物料、项目、库位编号。统一 UTC 时间、界面按设置时区显示。历史业务引用对象优先归档而非硬删除。

> V1.2.0 实际落地的 schema 以 Alembic head `9e4c2a7b1f63` 为准（V1.2.0 从 V1.1.0 head `d5f8a2c9e1b7` 升级；V1.1.0 从 V1.0.0 head `b1e4f7a9c2d3` 升级；V0.2.0 head `f93d81d608cb`，V0.1.0 head 为 `372e7769954c`）。V0.1.0 已将 `parts.quantity_scale`、`mpn_normalized`、参数模板的 `scale/min_value/max_value` 等字段加入，并创建 `user_sessions`、`oidc_states`、`app_settings`、`code_sequences` 等基础设施表；V0.2.0 新增 `projects`、`boms`、`bom_versions`、`bom_items`、`purchase_requests`、`purchase_orders`、`purchase_items`、`purchase_allocations`、`receipts`、`receipt_items`，扩展 `alternative_parts` 与 `stock_movements`（`project_id`、`bom_version_id`、`receipt_item_id`），并允许 `import_jobs.type='bom'`。V1.0.0 新增 `api_tokens`、`external_data_records` 及 `parts.status`、`stock_movements.occurred_at` 索引；V1.1.0 新增 `ai_jobs`、`ai_extraction_candidates`、`webhook_subscriptions`、`webhook_events`、`webhook_deliveries`；V1.2.0 为 `bom_versions` 增加 `note`，为 `bom_items` 增加 `dnp`、`child_bom_version_id`（自引用外键/索引/检查约束）与 `child_snapshot_json`。供应商/AI 凭据只从环境变量/受保护文件读取，**没有** `api_credentials` 明文凭据表；Provider/AI 非敏感配置、MCP 开关和最近状态保存在 `app_settings`（Webhook 签名密钥加密保存）。最终字段以迁移和模型代码为准。

| 表 | 主要字段（略去通用 created_at / updated_at） | 约束 |
|---|---|---|
| categories | id,parent_id,name,code,status | 禁循环；同层命名规则 |
| manufacturers | id,name,website,status | 规范化名称查重 |
| suppliers | id,name,website,status | 独立于制造商 |
| parts | id,internal_code,name,category_id,manufacturer_id,mpn,package,description,base_unit,min_stock,status,revision | internal_code 唯一；revision 乐观锁；厂商+MPN 候选索引 |
| parameter_definitions | id,category_id,key,label,data_type,unit_family,base_unit,required,options_json | category+key 唯一，允许继承 |
| parameter_values | id,part_id,definition_id,value_text,value_number,value_bool,value_option | part+definition 唯一；类型一致、标准单位 |
| tags / part_tags | id,name / part_id,tag_id | 关联唯一 |
| alternative_parts | id,part_id,alternative_part_id,note | 禁止自关联；同一对唯一；不默认替换 |
| supplier_parts | id,part_id,supplier_id,sku,url,observed_at | 供应商范围内 SKU 查重；无价格字段 |
| locations | id,parent_id,code,name,status,availability | code 唯一；禁止循环；区分隔离 |
| stock_lots | id,part_id,lot_code,external_lot,source,received_at,mfg_date,expiry_date,note | part_id+lot_code 唯一 |
| stock_items | id,lot_id,location_id,quantity,revision | lot_id+location_id 唯一；quantity >= 0 |
| stock_movements | id,stock_item_id,type,delta_qty,before_qty,after_qty,group_id,project_id,bom_version_id,receipt_item_id,reversal_of_id,actor_id,reason,occurred_at,import_job_id,import_row_number | before+delta=after；不可原地修改；来源关联仅随业务事务写入 |
| idempotency_keys | scope,key,request_hash,result_ref | scope+key 唯一；与事务同时提交 |
| projects | id,code,name,status,description,owner_id,external_url,code_url,eda_url | code 唯一；归档代替删除 |
| boms | id,project_id,code,name | 同项目 code 唯一 |
| bom_versions | id,bom_id,version,state,created_by,released_by,released_at,archived_at,note | bom+version 唯一；发布后锁定；note 仅草稿可改 |
| bom_items | id,bom_version_id,part_id,designators,quantity,quantity_scale,unit,raw_internal_code,raw_manufacturer,raw_mpn,raw_package,raw_name,sort_order,dnp,child_bom_version_id,child_snapshot_json,snapshot_json | quantity>0；part_id 可以为空；part_id 与 child_bom_version_id 互斥；位号展开后在版本内唯一；子版本外键与检查约束 |
| purchase_requests | id,part_id,project_id,bom_version_id,source_type,source_demand_qty,requested_qty,planned_quantity,basis,state,dedupe_key,source_ref,notes,confirmed_at,cancelled_at | 正数数量；来源字段与 BOM 版本关联；去重键唯一 |
| purchase_orders | id,supplier_id,order_no,state,ordered_at,closed_at,cancelled_at,notes | 状态合法；同供应商订单号唯一；无金额、币种 |
| purchase_items | id,purchase_order_id,part_id,supplier_part_id,url,qty_ordered,qty_cancelled,qty_received,sort_order | qty_ordered>0；取消+有效收货不超订单 |
| purchase_allocations | id,purchase_item_id,purchase_request_id,allocated_qty | 同一订单项+需求唯一；多采购来源的数量分配 |
| receipts | id,purchase_order_id,state,confirmed_by,confirmed_at,notes | 幂等键保护收货确认 |
| receipt_items | id,receipt_id,purchase_item_id,disposition,quantity,reason,lot_id,location_id | disposition 为合格/隔离/拒收；拒收不产生库存 |
| attachments | id,kind,storage_key,url,filename,mime,size_bytes,sha256,state,created_by | file/link 互斥，随机存储路径 |
| part_attachments | part_id,attachment_id,doc_type | 不重复引用 |
| users | id,username,display_name,status,local_password_hash | OIDC 用户可无本地密码 |
| user_identities | id,user_id,issuer,subject | issuer+subject 唯一 |
| roles / user_roles | id,name / user_id,role_id | 角色关联唯一 |
| audit_logs | id,actor_id,action,target_type,target_id,summary,request_id,occurred_at,result | 不记录秘密值 |
| import_jobs | id,type,status,source_hash,policy_json,result_json,actor_id | type 支持 parts/opening_stock/bom；预览、确认、错误与重试记录 |
| api_tokens | id,user_id,name,token_hash,token_prefix,scopes_json,expires_at,last_used_at,revoked_at,created_by | 仅保存 SHA-256 摘要和元数据；撤销/过期/用户禁用即失效 |
| external_data_records | id,part_id,provider,external_id,source_url,queried_at,applied_at,applied_by,action,applied_fields_json | 仅记录应用来源元数据与字段名，不保存供应商原始载荷/价格 |

后续经确认才能增加 stock_reservations、notification_events。当前模型不含价格、币种、成本、扫码标签等表或字段。

### 4.3 精度、单位及索引

- 数量固定精度；建议 BIGINT 原子计量单位（例如 pcs 的 scale 为 1，耗材按约定精度）。定义溢出、舍入及换算规则，不使用二进制浮点作为库存记账值。
- 数值参数使用标准单位及可控标度整数；如果选用 NUMERIC/Decimal，必须验证两数据库行为一致。API 以字符串 Decimal 与明确单位表达高精度值。
- 不可在有历史库存的物料上任意切换基础单位；必须经明确迁移规则。
- 索引：parts/internal_code、规范化 MPN、category_id、manufacturer_id、status；stock_items/lot_id+location_id；stock_lots/part_id；movements/stock_item_id+occurred_at、occurred_at、project_id、receipt_item_id、actor_id；parameter_values/definition_id+规范值；purchase_items/part_id；bom_items/part_id、child_bom_version_id；api_tokens/user_id；external_data_records/part_id、provider+external_id。V1.0.0 性能测试后对物料搜索的标签条件与计数查询做了避免不必要关联的优化，结果见验收报告。
- 首版采用可移植的索引检索、组合筛选和分页；暂不依赖 SQLite/PG 专有全文检索实现。

## 5. 事务与业务计算

### 5.1 库存记账

结存表是当前快照，流水表保存历史。出入库、移库、盘点、采购收货在同一事务内修改结存、写流水及关联业务记录。禁止先查询库存后直接无条件扣减。基于原子条件 UPDATE（quantity 足够、revision 相符）、数据库约束及事务；并发冲突时有限重试或返回冲突。SQLite 控制写事务长度；PG 可使用行级锁或条件更新，按固定顺序访问多库存行降低死锁风险。两种数据库都必须测试真实并发。

```mermaid
sequenceDiagram
    actor U as 用户
    participant S as Inventory Service
    participant D as DB
    U->>S: 出库：批次、库位、数量、幂等键
    S->>D: 开启事务、校验并声明幂等键
    S->>D: 条件扣减库存
    alt 库存不足或版本冲突
        D-->>S: 更新失败
        S->>D: 回滚
        S-->>U: 提示不足或刷新重试
    else 条件满足
        S->>D: 插入流水、审计及业务来源
        S->>D: 提交事务
        S-->>U: 流水 ID 与结存
    end
```

同键同请求返回原已提交的业务结果；同键不同内容冲突。幂等记录和业务数据必须原子提交。定期检查结存与流水累计一致性。

### 5.2 BOM 计算

1. 选择具体 BOM 版本、计划制作数量，逐行验证数量及单位；原始 BOM 位号保留。
2. 同一物料按 part_id 聚合单台数量，再乘制作数量。
3. 实时缺料 = max(0, 需求量 - 正常库存可用量)。
4. 预计缺料 = max(0, 需求量 - 正常库存可用量 - 对应在途量)。
5. 未匹配、不可换算的物料单独显示待处理，不能宣称齐套。
6. 结果标记计算时间；不锁定库存。多项目采购合并需对总需求只抵扣一次共同库存，去重相同来源/版本/计划。

实现中 BOM 行保留原始位号、MPN、名称、封装与原始内部编号；发布版本写入物料身份和有效参数快照，已发布或归档版本只读。缺料行数量按 BOM 单位记录，只有现有单位族内的换算才进入需求聚合，精度不足、未匹配、不可换算及固定精度溢出的行都进入待处理列表。缺料转采购需求保存 `source_demand_qty`、贡献 BOM 行快照和计算时点；合并预览重新汇总源需求并一次性扣除共享的可用库存与已确认在途，订单数量不得超过所选采购需求的剩余可分配数量。

### 5.3 采购收货

```mermaid
sequenceDiagram
    actor U as 收货人员
    participant P as Purchase Service
    participant I as Inventory Service
    participant D as Database
    U->>P: 确认分批收货
    P->>D: 开启事务，校验状态/未收数量/幂等键
    P->>D: 建立收货及收货行
    P->>I: 同一 Unit of Work 入库合格品/隔离品
    I->>D: 建批次、增结存、写入库流水
    P->>D: 更新采购状态、写审计
    alt 任一步失败
        P->>D: 整体回滚
        P-->>U: 报错、未入库
    else 全部成功
        P->>D: 提交
        P-->>U: 返回实收、待收与入库结果
    end
```

同一订单项可以分多次收货，合格和隔离品为实物收货并进入相应库位；拒收不进入库存、不视为有效收货。采购数量以订单行关联供应商和物料为主，不涉及价格计算。超量、关闭及并发收货必须原子校验。

实现中收货确认、收货行、库存/批次/流水、订单有效收货数量和审计同事务提交；订单行保存 `qty_ordered/qty_cancelled/qty_received`，关闭剩余数量只增加取消数量并保留已收历史。收货接口按订单行/订单加锁并在并发测试中验证不超收；`Idempotency-Key` 可重放原结果。通用库存冲销拒绝带 `receipt_item_id` 的采购收货流水，避免绕过采购数量状态。

## 6. 接口、认证及安全

统一采用 REST API（`/api/v1`）、原生 OIDC 及本地管理员、RBAC。V0.2.0 在 `material.edit`、`inventory.write`、`system.admin` 之外增加 `bom.write` 与 `purchase.write`；Admin/Editor 可维护 BOM 与采购，Operator/Viewer 对 BOM/采购只读，Operator 仍保留库存写入以执行项目领用。V1.0.0 增加 Bearer API Token：Scope 与角色权限取交集，按请求路径族和权限双层检查，不能访问系统管理/用户/审计/令牌管理/Provider 配置；Token 管理仅 Cookie 会话可用。详细契约见 [api.md](api.md)，安全要求及角色映射见 [security.md](security.md)。附件安全预览只根据实际字节识别光栅图片与 PDF，其他文件和外部链接不会内联渲染。

## 7. 部署与运维

默认单应用容器，同源服务前端及 API，SQLite + 本地附件，外部 PostgreSQL 可选。详见 [deployment.md](deployment.md)、[configuration.md](configuration.md)、[backup.md](backup.md)。

## 8. 仓库结构建议

```text
partstow/
├── backend/                   # 后端，V1.2.0 开发树
│   ├── app/
│   │   ├── core/
│   │   ├── api/v1/
│   │   ├── modules/
│   │   │   ├── material/
│   │   │   ├── inventory/
│   │   │   ├── project/
│   │   │   ├── purchase/
│   │   │   ├── attachment/
│   │   │   ├── import_export/
│   │   │   ├── auth/          # 会话、OIDC、RBAC、API Token
│   │   │   ├── external/      # Provider、DigiKey、候选/对比/应用/来源
│   │   │   ├── ai/            # AI Provider、任务、Datasheet、候选、搜索
│   │   │   ├── comparison/    # 确定性器件比较
│   │   │   ├── mcp/           # 只读 MCP Server 与管理状态
│   │   │   ├── webhook/       # 订阅、Outbox、投递 Worker
│   │   │   ├── system/        # 设置、状态、备份
│   │   │   └── report/        # 搜索与仪表盘
│   │   └── infrastructure/
│   ├── migrations/
│   ├── scripts/               # QA 性能基准与备份恢复演练脚本
│   └── tests/
├── frontend/                  # 前端，V1.2.0 开发树
│   ├── src/
│   │   ├── api/
│   │   ├── components/
│   │   ├── layouts/
│   │   ├── views/
│   │   ├── router/
│   │   ├── stores/
│   │   └── locales/
│   └── tests/
├── docs/
│   ├── index.md
│   ├── PRD.md
│   ├── FEATURES.md
│   ├── ROADMAP.md
│   ├── ARCHITECTURE.md
│   ├── api.md
│   ├── security.md
│   ├── deployment.md
│   ├── configuration.md
│   ├── backup.md
│   ├── development.md
│   ├── user-guide.md
│   └── decisions/
│       └── ADR-0001.md
├── docker/
├── scripts/
├── .github/workflows/
├── .gitea/workflows/
├── Dockerfile                 # 已提供，待容器环境验证
├── compose.yaml                # 已提供，待容器环境验证
├── compose.postgres.yaml       # 已提供，待容器环境验证
├── .env.example
├── mkdocs.yml
├── AGENTS.md
├── README.md
├── CONTRIBUTING.md
└── CHANGELOG.md
```

## 9. CI/CD 与验收

测试矩阵、双数据库验证、流水线与发布规则见 [development.md](development.md)；验收用例见 [FEATURES.md](FEATURES.md)。

## 10. 风险与开发顺序

| 风险 | 控制措施 |
|---|---|
| 双数据库精度和事务差异 | 固定精度、条件更新、持续双库测试 |
| 并发使库存负数或重复收货 | 事务、唯一幂等键、并发测试 |
| 模板变化造成历史参数不兼容 | 预览、迁移、历史 BOM 快照 |
| 外部 API 授权、配额及接口变化 | Provider 隔离；经授权接入；可降级手动录入 |
| 项目合并重复抵扣物料 | 同物料聚合需求，只扣减一次可用库存 |
| 备份遗漏附件或密钥 | 一致性备份、对象清单、恢复演练 |
| OIDC 误配置 | 本地管理员恢复路径、权限映射测试 |
| 功能范围失控 | P0–P2 基线固定，P3 独立确认，不加入价格扫码模块 |

建议实现顺序：仓库和 CI → 数据模型/迁移 → 认证角色 → 物料及参数 → 库位/库存事务 → 导入与搜索 → BOM → 采购收货 → 外部 API → 发布验收。每个阶段形成真实可运行纵向切片。

## 11. V1.1.0 增量架构（Intelligence & Connectivity）

### 11.1 模块与调用边界

- `ai/`：AI Provider 适配层（OpenAI-compatible Chat Completions）、配置/连接测试、异步任务队列、Datasheet PDF 文本层提取、结构化候选、受控自然语言查询和可选比较摘要。AI 只返回经 Pydantic Schema 校验的候选或查询条件；物料写入继续调用 `PartService`，参数模板与分类只读。
- `comparison/`：确定性器件比较服务，复用 `PartService`、附件服务、单位转换与 AI 已确认候选的测试条件；不依赖 AI 也可使用。
- `mcp/`：基于官方 Python MCP SDK 的 Streamable HTTP Server，只注册只读 Tools、结构化 Resources 与科研工作流 Prompts。工具执行时通过应用服务读取真实业务数据；不在 MCP 层直接执行 SQL，也不注册任何写入工具。
- `webhook/`：订阅管理、事务型 Outbox 事件、投递 Worker 与 HMAC 签名。业务服务在**原业务事务内**调用 `publish_event`；HTTP 投递在事务提交后由后台线程执行，失败可重试，业务事务不等待外部接收端。
- 现有服务仅增加事件发射、AI 来源校验与少量内部钩子（例如 PartService 的来源记录、库存阈值状态转换）；v1.0.0 的库存、BOM、采购与权限规则保持单一实现。

### 11.2 数据模型（迁移 `d5f8a2c9e1b7`）

- `ai_jobs`：任务类型、状态、Provider/模型、操作者、输入/结果、错误、Token 用量与时间戳；输入/结果有大小限制，保留期可配置。
- `ai_extraction_candidates`：Datasheet 参数候选，保留定义映射、min/typ/max、原始/规范化值、条件、资格、变体冲突、页码、证据与审核/应用状态。候选不自动写入物料。
- `webhook_subscriptions`：URL、事件、过滤条件、加密后的签名密钥、超时、重试与启用状态。
- `webhook_events`：事件信封（`event_id`、`event_type`、`schema_version`、`occurred_at`、对象、数据、request id）。
- `webhook_deliveries`：订阅与事件的唯一投递记录、尝试次数、HTTP 状态、失败原因、下次重试时间与锁；唯一约束防止重复创建订阅读取，Worker 通过条件更新认领。

### 11.3 安全与外部集成边界

- AI 凭据只来自服务端环境/受保护文件；MCP 使用现有 API Token 的 `Authorization: Bearer`，不实现或宣称完整 OAuth discovery；Webhook 密钥用应用密钥派生密钥加密存储，仅创建/轮换响应返回一次。
- AI 输入（查询、Datasheet、供应商返回、用户描述）均作为不可信数据放入提示词；不执行其中的指令，不允许模型访问数据库/文件/命令。模型输出必须通过 Schema 校验，未知字段/字段类型错误直接拒绝。
- MCP 每次请求与每次 Tool/Resource 调用重新校验 Token、当前用户状态、角色权限与 Scope；默认关闭，支持请求体/分页/限流/并发限制，调用写审计 `mcp.tool_call` / `mcp.resource_read`。
- Webhook 默认只允许 http/https 公网地址和受控端口，解析后拒绝私有/回环/保留地址，不跟随重定向；内网目标必须显式配置 `PARTSTOW_WEBHOOK_ALLOWED_HOSTS`。投递使用至少一次语义，以 `event_id` 供接收端去重。
- 后台 Workers 是受控应用内线程，不引入 Redis 或消息队列；外部服务故障不阻塞本地核心业务。

### 11.4 部署与任务生命周期

- 仍为单应用容器（可选 PostgreSQL）。应用启动时，MCP Session Manager、Webhook Worker 与（配置了 AI 时）AI Worker 启动；应用关闭时停止 Worker 并释放数据库。应用重启后，Outbox 中待投递/过期锁定记录和 AI 未完成任务可被重新认领。
- 所有新配置可关闭：AI（默认关闭且依赖服务端凭据）、MCP（默认关闭，可由管理员在运行时启停）、Webhook（订阅默认启用但无订阅时不产生事件/投递）。关闭新增模块后，v1.0.0 的本地核心流程不依赖任何外部服务。

## 12. V1.2.0 增量架构（BOM Engineering）

### 12.1 模块与调用边界

- `project/` 继续承担项目、BOM、版本、行、树、差异、Where-used 与备料分析：新增 BOM 元数据/复制/归档、版本校验/前序/修订、稳定明细身份、固定子版本树、升级候选、子 BOM 与物料 Where-used、单根/多根计划合并；采购来源追溯在 `purchase/service.py` 复用缺料结果与 `source_ref`，不建立第二套计算逻辑；计划转化记录全部根计划并按计划签名去重。
- `import_export/` 扩展现有导入/导出：BOM 模板与自定义映射、工作表/编码、匹配增强、追加/更新/替换策略和增量差异；导出包括原始、层级、展开、聚合、差异、缺料、Where-used 与采购来源，继续复用公式注入保护和权限。
- `matching.py` 集中位号范围/显示、DNP/Fitted、固定精度数量、子 BOM 单位、BOM 匹配优先级与封装/歧义/供应商 SKU 规则；BOM、导入、差异、缺料、UI 共用。
- `ai/`、`mcp/`、`webhook/` 仅增加目标/工具/资源/事件与适配，不绕过业务服务：AI 摘要仅发送确定性计算结果且需确认，AI 仍只解析受控输入；MCP 保持只读；Webhook 仍在业务事务内写 Outbox。
- 新 API 写操作要求 `bom.write`/`purchase.write`；只读分析、差异、树、Where-used 与模板读取沿用登录/读取权限与 Token Scope；新增只读备料分析 POST 映射项目读取 Scope；未新增环境变量或外部依赖。

### 12.2 数据模型与引用规则（迁移 `9e4c2a7b1f63`）

- `boms`：工程类型、描述、设计/PCB 版本、Git/EDA/文档链接、维护人、创建人、active/archived 状态及检查/索引/外键。
- `bom_versions`：说明、前序版本、设计版本、文档链接、内容修订号；发布/归档后状态机锁定。
- `bom_items`：DNP、启用、备注、原始描述/供应商/供应商料号、来源/源行号、`origin_item_id` 稳定身份、`child_bom_version_id` 与 `child_snapshot_json`；与物料/子 BOM 的互斥由检查约束保证。
- `import_templates`：自定义 BOM 字段映射模板；内置模板由服务内定义；`(import_type, name)` 唯一。
- 子版本只能引用 `released`/`archived` 版本；版本引用图由不可变节点构成，仍做自引用/循环/深度（32）/节点/时间保护。子 BOM 行只接受计数单位。
- 迁移回填既有明细 `origin_item_id = id`，保留 v1.1.0 数据；非空升级/回退由 SQLite/PostgreSQL 测试覆盖。

### 12.3 关键算法

- **批量编辑**：单 Unit of Work 应用 updates/deletes/creates，对最终行集合做行级/跨行校验和位号唯一性后一次提交；携带 `expected_revision` 的请求在并发冲突时拒绝。
- **版本差异/影响**：匹配顺序为稳定 `origin_item_id` → 相同位号集合 → 位号交集 → 语义身份（物料/子 BOM/原始标识）；允许跨 BOM；输出字段级变化，并按计划数量复用缺料分析生成需求影响、父级引用与采购申请影响。
- **多级缺料/树**：递归固定子版本；每叶行按固定精度与单位规则换算后乘各级数量；DNP/停用进入 excluded，单位/精度/溢出/未匹配/子版本异常/节点或时间超限进入 pending；库存/在途按叶物料全局聚合一次；库存批次、根乘数和齐套标记随结果返回。树接口独立返回固定子版本、节点数、最大深度、问题清单和截断标志。
- **子 BOM 引用/升级**：父行固定 `child_bom_version_id`；父级 Where-used 从子版本向上遍历并标记旧版本/当前版本、直接/间接；升级候选仅列出较新的已发布版本并计算差异摘要，应用只修改草稿父行。
- **多根计划**：每个根计划独立展开后按物料合并需求，来源携带根路径/根乘数；库存与在途只计一次；相同根版本或祖孙根计划被检测为重叠，并要求显式确认后合并；单根/多根转化记录全部来源，多根计划按根签名哈希去重。
- **导入增强**：预览阶段确定模板/工作表/编码、业务键与供应商 SKU 匹配、封装冲突、位号/重复检查、追加/更新/替换动作和增量差异；存储目标版本修订号，提交时重新规划并校验修订，防止覆盖预览后发生的并发修改。
- **导出**：原始 BOM 包含工程/版本/明细/快照字段；层级导出逐层固定子版本；展开导出有效叶子及累计需求；聚合导出按物料汇总；差异导出包含行变化与需求影响；缺料/Where-used/采购来源保留来源路径；CSV/XLSX 同源并沿用公式注入前缀保护。

### 12.4 集成扩展

- AI 搜索继续支持 `parts|projects|shortage|purchase_orders|part_usage|bom_diff`；新增版本差异/缺料/导入错误摘要端点，发送确定性数据前需要用户确认，输出经 Schema 校验，仅作为辅助；BOM 未匹配行可带入原始数据进入既有智能建档候选流程。
- MCP 新增只读工具 `compare_bom_versions`、`get_bom_tree`、`explode_bom`、`get_bom_usage`、`analyze_bom_plan`（共 22 个工具），并新增 BOM 树/父级引用 Resource（共 8 个 Resource 模板）；既有 `get_bom`、`analyze_shortage`、`get_part_usage` 复用增强服务；每次调用仍校验 Token/角色/Scope 并审计。
- Webhook 的 `bom.version.created`、`bom.version.archived`、`bom.items.changed` 与既有 `bom.published` 继续通过事务型 Outbox；载荷仅含必要业务数据，异步投递/重试/签名沿用 v1.1.0。
- 模块仍可关闭；关闭 AI/MCP/Webhook 不影响本地 BOM/缺料/库存/采购。

### 12.5 部署与兼容

- 仍为单应用容器（可选 PostgreSQL），无新服务/强制队列/外部依赖。
- 数据库升级 `d5f8a2c9e1b7 → 9e4c2a7b1f63`；应用启动前由既有 entrypoint 执行迁移。
- 前端新增 BOM 列表、备料分析页与树/父级/校验/升级/复制/差异/导入模板/采购来源界面；类型检查、Vitest 和生产构建纳入 QA-05。
- 开发环境 Docker 守护进程不可访问：Compose 配置通过 `docker compose config -q`，镜像构建/容器启动/数据卷升级需在目标环境补验并记录。
- MCP 复用现有用户/RBAC/API Token/Scope/审计，但不能宣称为完整标准 OAuth；Webhook 签名密钥加密存储、只在创建/轮换响应显示一次；投递使用事务型 Outbox 且不得放在库存/收货事务中。
- 数据库变更（v1.2.0 head `9e4c2a7b1f63`；v1.1.0 head `d5f8a2c9e1b7`）必须附带 SQLite/PostgreSQL 升级测试；不得破坏 v1.1.0/v1.0.0 数据和附件/权限。当前 v1.2.0 已提交并推送 `main` 并创建/推送 tag `v1.2.0`；未发布镜像/Release。
