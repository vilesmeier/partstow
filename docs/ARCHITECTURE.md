# PartStow — 系统架构设计

版本：V1.0（架构建议草案）　日期：2026-12-18

关联：[产品需求文档](PRD.md) · [功能清单](FEATURES.md)

本方案以已确认产品约束和正式项目名称 PartStow 为基线，包括不实现采购单价、金额、币种和成本记录，暂不实现条形码、二维码及扫码标签。V0.1.0 已按本架构实现基础后端、前端、迁移与测试；具体实现决策见 [ADR-0002](decisions/ADR-0002-v0.1.0-implementation.md)。真实 Authelia 4.39.28 已验证登录/退出/映射；Docker 镜像与反向代理组合尚未在该开发环境完成实机验证。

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
    BOM_ITEM o|--o{ PURCHASE_REQUEST : source
    SUPPLIER ||--o{ PURCHASE_ORDER : receives
    PURCHASE_ORDER ||--o{ PURCHASE_ITEM : includes
    PART ||--o{ PURCHASE_ITEM : purchases
    PURCHASE_ITEM ||--o{ PURCHASE_ALLOCATION : fulfills
    PURCHASE_REQUEST ||--o{ PURCHASE_ALLOCATION : allocated
    PURCHASE_ORDER ||--o{ RECEIPT : receives
    RECEIPT ||--o{ RECEIPT_ITEM : includes
    PURCHASE_ITEM ||--o{ RECEIPT_ITEM : against
    RECEIPT_ITEM ||--o{ STOCK_MOVEMENT : posts
    USER ||--o{ USER_IDENTITY : identifies
    USER ||--o{ USER_ROLE : assigned
    ROLE ||--o{ USER_ROLE : grants
    USER o|--o{ AUDIT_LOG : generates
```

图中为主要业务关系，未穷尽标签、替代件、冲销等辅助关系。一个未匹配 BOM 行可以无物料引用。采购分配关联表支持跨来源需求合并。

### 4.2 数据表设计

建议主键使用稳定 UUID（公共 API 字符串）；独立维护可读的内部物料、项目、库位编号。统一 UTC 时间、界面按设置时区显示。历史业务引用对象优先归档而非硬删除。

> V0.1.0 实际落地的 schema 以 Alembic head `372e7769954c` 为准。与下表相比，当前实现已将 `parts.quantity_scale`、`mpn_normalized`、参数模板的 `scale/min_value/max_value` 等字段加入；新增 `user_sessions`、`oidc_states`、`app_settings`、`code_sequences` 等基础设施表；`stock_movements` 当前以 `import_job_id/import_row_number` 记录导入来源，尚未包含 `project_id/receipt_item_id`。项目/BOM/采购/分配/API 凭据等表仅是 V0.2+ 设计，未在 V0.1.0 创建；最终字段以迁移和模型代码为准。

| 表 | 主要字段（略去通用 created_at / updated_at） | 约束 |
|---|---|---|
| categories | id,parent_id,name,code,status | 禁循环；同层命名规则 |
| manufacturers | id,name,website,status | 规范化名称查重 |
| suppliers | id,name,website,status | 独立于制造商 |
| parts | id,internal_code,name,category_id,manufacturer_id,mpn,package,description,base_unit,min_stock,status,revision | internal_code 唯一；revision 乐观锁；厂商+MPN 候选索引 |
| parameter_definitions | id,category_id,key,label,data_type,unit_family,base_unit,required,options_json | category+key 唯一，允许继承 |
| parameter_values | id,part_id,definition_id,value_text,value_number,value_bool,value_option | part+definition 唯一；类型一致、标准单位 |
| tags / part_tags | id,name / part_id,tag_id | 关联唯一 |
| alternative_parts | part_id,alternative_part_id,note | 禁止自关联，不默认替换 |
| supplier_parts | id,part_id,supplier_id,sku,url,observed_at | 供应商范围内 SKU 查重；无价格字段 |
| locations | id,parent_id,code,name,status,availability | code 唯一；禁止循环；区分隔离 |
| stock_lots | id,part_id,lot_code,external_lot,source,received_at,mfg_date,expiry_date,note | part_id+lot_code 唯一 |
| stock_items | id,lot_id,location_id,quantity,revision | lot_id+location_id 唯一；quantity >= 0 |
| stock_movements | id,stock_item_id,type,delta_qty,before_qty,after_qty,group_id,project_id,receipt_item_id,reversal_of_id,actor_id,reason,occurred_at | before+delta=after；不可原地修改 |
| idempotency_keys | scope,key,request_hash,result_ref | scope+key 唯一；与事务同时提交 |
| projects | id,code,name,status,description,external_url,owner_id | code 唯一 |
| boms | id,project_id,code,name | 同项目 code 唯一 |
| bom_versions | id,bom_id,version,state,created_by,released_at | bom+version 唯一；发布后锁定 |
| bom_items | id,bom_version_id,part_id,designators,quantity,unit,raw_mpn,raw_package,raw_name,snapshot_json | quantity>0；part_id 可以为空 |
| purchase_requests | id,part_id,source_type,bom_item_id,source_ref,requested_qty,state,notes | 正数数量；保留来源 |
| purchase_orders | id,supplier_id,order_no,state,ordered_at,closed_at,notes | 状态合法；无金额、币种 |
| purchase_items | id,purchase_order_id,part_id,supplier_part_id,qty_ordered,qty_cancelled | qty_ordered>0；累计有效收货及取消不超订单 |
| purchase_allocations | purchase_item_id,purchase_request_id,allocated_qty | 多采购来源的数量分配 |
| receipts | id,purchase_order_id,state,confirmed_by,confirmed_at | 幂等键保护收货确认 |
| receipt_items | id,receipt_id,purchase_item_id,disposition,quantity,lot_id,location_id | disposition 为合格/隔离/拒收；拒收不产生库存 |
| attachments | id,kind,storage_key,url,filename,mime,size_bytes,sha256,state,created_by | file/link 互斥，随机存储路径 |
| part_attachments | part_id,attachment_id,doc_type | 不重复引用 |
| users | id,username,display_name,status,local_password_hash | OIDC 用户可无本地密码 |
| user_identities | id,user_id,issuer,subject | issuer+subject 唯一 |
| roles / user_roles | id,name / user_id,role_id | 角色关联唯一 |
| audit_logs | id,actor_id,action,target_type,target_id,summary,request_id,occurred_at,result | 不记录秘密值 |
| import_jobs | id,type,status,source_hash,policy_json,result_json,actor_id | 预览、确认、错误与重试记录 |
| api_credentials | id,provider,secret_ref,status,config_json | 仅引用密钥或受保护值 |

后续经确认才能增加 stock_reservations、notification_events。当前模型不含价格、币种、成本、扫码标签等表或字段。

### 4.3 精度、单位及索引

- 数量固定精度；建议 BIGINT 原子计量单位（例如 pcs 的 scale 为 1，耗材按约定精度）。定义溢出、舍入及换算规则，不使用二进制浮点作为库存记账值。
- 数值参数使用标准单位及可控标度整数；如果选用 NUMERIC/Decimal，必须验证两数据库行为一致。API 以字符串 Decimal 与明确单位表达高精度值。
- 不可在有历史库存的物料上任意切换基础单位；必须经明确迁移规则。
- 索引建议：parts/internal_code、规范化 MPN、category_id、manufacturer_id；stock_items/lot_id+location_id；stock_lots/part_id；movements/stock_item_id+occurred_at；parameter_values/definition_id+规范值；purchase_items/part_id；bom_items/part_id。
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

## 6. 接口、认证及安全

统一采用 REST API（`/api/v1`）、原生 OIDC 及本地管理员、RBAC。详细契约见 [api.md](api.md)，安全要求及角色映射见 [security.md](security.md)。

## 7. 部署与运维

默认单应用容器，同源服务前端及 API，SQLite + 本地附件，外部 PostgreSQL 可选。详见 [deployment.md](deployment.md)、[configuration.md](configuration.md)、[backup.md](backup.md)。

## 8. 仓库结构建议

```text
partstow/
├── backend/                   # 后端，V0.1.0 已实现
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
│   │   │   └── integration/
│   │   └── infrastructure/
│   ├── migrations/
│   └── tests/
├── frontend/                  # 前端，V0.1.0 已实现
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
