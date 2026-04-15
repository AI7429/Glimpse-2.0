# Story 1.1: 统一账本数据模型

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 系统实现者,
I want 建立市场、执行、风险、经营四类账本的统一数据契约,
so that 后续所有业务对象和决策都能基于一致数据口径运行。

## Acceptance Criteria

1. 系统实现第一阶段核心数据层时，四层账本必须具备统一编号、时间戳、来源对象和载荷结构，且关键字段与 PRD 保持一致。
2. 新增任一账本记录时，系统必须校验 ledger_type、source_type 与必填字段合法性；缺失关键字段、非法来源值或载荷不满足最小字段要求时必须拒绝写入，不允许以 incomplete、partial 或其他降级状态落库。
3. 统一账本写入后，created_by、occurred_at、source_type、source_id 等审计关键字段不得被静默改写；如需修正，必须通过显式更正或补录路径处理。
4. 本 Story 必须同时提供按 source_id 反查与按 occurred_at 时间窗口查询的基础查询骨架，并至少有最小集成测试覆盖其中一条查询路径。

## Tasks / Subtasks

- [x] 设计统一 Ledger 基础实体与编号规则（AC: 1, 3）
  - [x] 定义统一主键、可读编号、时间戳、source_type、source_id、payload、created_by 等通用字段。
  - [x] 明确 market、execution、risk、operating 四类 ledger_type 的扩展字段边界与最小字段集合。
  - [x] 将 created_by、occurred_at、source_type、source_id 标记为写入后不可静默改写的审计关键字段。
  - [x] 保证统一编号规则与架构文档中的实体命名保持一致。
- [x] 建立数据库迁移与约束（AC: 1, 2, 3, 4）
  - [x] 创建 Ledger 基础表与必要索引。
  - [x] 为 ledger_type、occurred_at、source_type 等关键字段建立白名单或约束。
  - [x] 为 source_id 反查与 occurred_at 时间窗口查询建立最低必要索引与字段约束。
- [x] 实现字段校验服务（AC: 2）
  - [x] 按 PRD 的四层账本字段要求建立类型校验与必填校验。
  - [x] 对缺失关键字段、非法 source_type 或最小字段集合不满足的记录直接拒绝写入。
  - [x] 为 manual 与 adapter 来源统一走同一校验链路。
- [x] 建立基础查询与审计挂接能力（AC: 1, 2, 3, 4）
  - [x] 提供按对象 source_id 反查、按 occurred_at 时间窗口查询的基础接口骨架。
  - [x] 为后续状态快照、回放、阶段检查预留审计关联能力。
- [x] 补充测试（AC: 1, 2, 3, 4）
  - [x] 编写模型校验单元测试。
  - [x] 编写账本写入集成测试。
  - [x] 编写至少一条 source_id 反查或 occurred_at 时间窗口查询的集成测试。
  - [x] 覆盖错误 ledger_type、错误 source_type、缺失关键字段、最小字段集合缺失、审计关键字段非法变更等失败路径。

## Dev Notes

- 本 Story 是后续 CEU、Experiment、Critic、State Snapshot、Approval、Replay 的共同地基，优先级高于所有业务对象层 Story。
- 第一阶段坚持模块化单体与关系型数据库，不引入微服务、流式管线或重型中台。
- 账本是统一事实层，任何外部输入都必须先落账本校验，再进入领域服务；不要让 adapter 或后续 Skill 直接改写业务核心状态。
- 该 Story 只需要建立“统一数据模型 + 校验 + 基础查询骨架”，不要提前实现工作台、审批流、状态快照或 Critic 逻辑。

### Technical Requirements

- 主存储遵循架构文档建议，采用关系型数据库模型承载强约束与时间窗口查询。
- 账本统一基表必须至少覆盖 id、ledger_type、occurred_at、source_type、source_id、payload、created_by。
- source_type 第一阶段至少支持 manual 与 adapter 两种来源。
- 非白名单 source_type 必须被拒绝写入，不允许透传或默认降级处理。
- Story 1.1 采用严格写入策略：关键字段缺失或最小字段集合不满足时直接拒绝入库，不实现“不完整账本记录”落库语义。
- 所有字段校验必须与 PRD 的四层账本字段要求一致，避免后续出现语义漂移。
- 四类账本在本 Story 中至少落实以下最小字段集合：market 需可表达价格/行情点；execution 需可表达动作、执行对象与结果；risk 需可表达风险事件、等级或指标；operating 需可表达经营事件、成本/收益或资源变化。具体 schema 命名可按实现栈细化，但语义字段不得缺位。

### Architecture Compliance

- 对齐 Ledger 模块职责：统一存储、校验、查询、对象反查、审计挂接。
- 对齐统一标识规则：后续核心对象使用可读编号；账本层实现时不得采用会因状态变更而重建的编号方案。
- 为后续 StateSnapshot、StageCheckpoint、Replay 等模块保留可复用查询边界，不要在 Story 1.1 内直接耦合上层业务判断。
- 审计关键字段一旦写入，不允许通过普通更新路径静默覆盖；如实现栈需要修正机制，必须保留显式修正痕迹。

### Library / Framework Requirements

- 优先使用仓库后续实际实现栈中原生 ORM 或数据库迁移工具，不要在本 Story 中自行引入额外数据访问框架。
- 如果实现阶段尚未确定具体 ORM，先在 Story 实现中保持数据库约束与实体映射层清晰分离，避免把 schema 细节绑死到业务服务里。

### File Structure Requirements

- 所有实现文件都应放在后续实际项目代码目录的领域数据层或基础设施层，不应写入 planning_artifacts。
- Story 实现产出应围绕 Ledger 模块展开，不要把 CEU、Strategy、Experiment 逻辑混进本 Story。
- 当前仓库尚无真实工程骨架，因此本 Story 约定默认落点如下，除非后续正式 scaffold 采用等价语义目录：
  - 领域模型与校验服务：src/domain/ledger/
  - 持久化映射与迁移：src/infrastructure/persistence/ledger/ 与 src/infrastructure/persistence/migrations/
  - 单元测试：tests/unit/ledger/
  - 集成测试：tests/integration/ledger/
- 如果 dev-story 阶段需要先创建最小工程骨架，必须沿用上述语义分层，不得把迁移、实体、服务、测试混放到 implementation_artifacts。

### Testing Requirements

- 必须至少覆盖：合法写入、非法 ledger_type、缺失关键字段、manual 来源、adapter 来源。
- 必须覆盖：非法 source_type 被拒绝、最小字段集合缺失被拒绝、审计关键字段非法变更被拒绝。
- 必须至少覆盖一条基础查询路径：按 source_id 反查或按 occurred_at 时间窗口查询。
- 集成测试要验证写入路径确实经过统一校验，而不是仅在调用方层面做表面验证。

### Project Structure Notes

- 当前仓库是文档优先工作区，implementation_artifacts 只用于 BMAD 实施产物跟踪，还没有实际代码目录。
- 本 Story 已为 dev-story 阶段预设默认代码落点；如果后续创建工程骨架，应优先遵循这些语义目录，避免实现时再次自行发散解释。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L106)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L110)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L129)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L280)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L181)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L218)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Debug Log References

- python -m unittest discover -s tests -t . -p 'test_*.py'

### Completion Notes List

- 已根据 PRD、Architecture、Epics/Stories 生成 ready-for-dev 级别上下文。
- 已根据 VS 反馈补充默认代码落点、严格拒绝写入口径、非法 source_type 阻断、审计关键字段不可静默改写、基础查询测试要求。
- 已建立 src 与 tests 最小工程骨架，并按 Story 约定的语义目录落位 Ledger 模块。
- 已实现统一账本领域模型、严格字段校验、SQLite 迁移脚本、source_id 与时间窗口查询骨架。
- 已通过 6 条单元与集成测试，覆盖合法写入、非法 source_type、最小字段缺失、source_id 查询、时间窗口查询与审计字段非法变更阻断。
- 已根据 CR findings 补充 payload 类型校验、数据库层空白审计字段约束与 create_entry 失败回滚，并扩展测试到 9 条。
- 修复后二次 CR 未发现新的阻断问题，Story 1.1 可正式出 review 并标记为 done。

### File List

- _bmad-output/implementation-artifacts/1-1-unified-ledger-data-model.md
- src/__init__.py
- src/domain/__init__.py
- src/domain/ledger/__init__.py
- src/domain/ledger/models.py
- src/domain/ledger/validators.py
- src/infrastructure/__init__.py
- src/infrastructure/persistence/__init__.py
- src/infrastructure/persistence/ledger/__init__.py
- src/infrastructure/persistence/ledger/repository.py
- src/infrastructure/persistence/migrations/0001_create_ledger_entries.sql
- tests/__init__.py
- tests/unit/__init__.py
- tests/unit/ledger/__init__.py
- tests/unit/ledger/test_validation.py
- tests/integration/__init__.py
- tests/integration/ledger/__init__.py
- tests/integration/ledger/test_repository.py

## Change Log

- 2026-04-15: 完成 Story 1.1 开发，实现统一账本模型、严格校验、SQLite 持久化与基础查询测试覆盖。
- 2026-04-15: 根据代码审查结果修复类型校验缺口、数据库审计字段约束不足和事务失败未回滚问题。
- 2026-04-15: 修复后二次代码审查通过，Story 状态由 review 变更为 done。