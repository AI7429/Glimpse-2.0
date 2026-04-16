# Story 2.2: 实现 Strategy Card 定义、状态机与非法迁移阻断

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 管理 Strategy Card 的状态与原因,
so that 系统能明确哪些策略该放量、保留、观察、冻结或淘汰，并阻止不合法迁移。

## Acceptance Criteria

1. 新建 Strategy Card 时，填写适用赛道、适用平台、适用前台角色、内容形态、目标收益路径和已知风险后，系统必须生成唯一 Strategy Card 编号；若未显式提供可审计的初始判定依据，则初始状态默认为观察，只有在创建时同时提供结构化判定依据时才允许直接落为保留。
2. 某张 Strategy Card 发生状态变更时，系统必须要求填写变更原因和结构化触发依据，并保留可查询的状态切换历史，且同一时刻只能存在一个当前状态。
3. 某张 Strategy Card 发生非法迁移时，系统必须阻断迁移并记录阻断原因；至少覆盖“淘汰直接回主干状态”和“无依据直接切换到放量”两类非法路径。
4. 某张 Strategy Card 缺少最近结果依据时，系统不得直接切换到放量，即使用户显式请求也必须返回结构化阻断结果。
5. 某张 Strategy Card 被标记为淘汰后，系统必须将其视为终态对象；当前 Story 不允许其直接回到观察、保留或放量等主干状态。

## Tasks / Subtasks

- [x] 定义 Strategy Card 领域模型、数据契约与稳定编号规则（AC: 1, 2, 3, 4, 5）
  - [x] 新增 Strategy Card 核心实体，至少覆盖 card_no、track、platforms、frontstage_roles、content_format、revenue_path、known_risks、status、latest_result_evidence、last_transition_reason、last_transition_basis。
  - [x] latest_result_evidence 与 last_transition_basis 必须支持结构化字段，至少覆盖 evidence_source_type、evidence_source_ref、evidence_summary；不能只保存一段自由文本。
  - [x] 为状态切换历史设计可序列化且可审计的最小结构，至少记录 from_status、to_status、reason、basis、changed_by、changed_at、blocked；被阻断的迁移也必须进入历史或等价审计记录，而不是仅返回错误。
  - [x] 设计稳定可读的 Strategy Card 编号规则，沿用架构文档要求，例如 STR-0001。
- [x] 实现 Strategy Card SQLite 持久化与增量迁移（AC: 1, 2, 3, 4, 5）
  - [x] 在现有 schema_migrations 链路下新增 Strategy Card 主表与状态历史表，不破坏现有 ledger 与 CEU 迁移顺序。
  - [x] 为当前状态、最近状态切换时间和可查询历史建立必要索引。
  - [x] 为状态历史提供按 card_no 顺序读取的方法，便于后续工作台与治理能力复用。
- [x] 实现 Strategy Card 状态机服务与迁移规则（AC: 1, 2, 3, 4, 5）
  - [x] 提供创建、编辑、查看详情、查询历史与执行状态迁移的服务入口。
  - [x] 将允许迁移规则固定为：观察→保留/冻结/淘汰，保留→放量/冻结/淘汰，放量→保留/冻结/淘汰，冻结→观察/淘汰，淘汰为终态。
  - [x] 所有状态迁移必须要求变更原因和结构化触发依据，且成功迁移后更新最近状态切换元数据。
  - [x] 非法迁移必须返回结构化阻断结果，而不是仅抛出裸字符串异常。
- [x] 实现放量前依据校验与非法迁移阻断（AC: 3, 4, 5）
  - [x] 定义“最近结果依据”最小口径，至少可记录最近 30 天胜率、最近 30 天利润贡献和证据来源摘要；若证据来自账本、critic 或人工复核，必须能区分 source_type 与 source_ref。
  - [x] 创建时若请求直接以保留作为初始状态，也必须提供结构化判定依据；否则自动回落为观察。
  - [x] 缺少最近结果依据时，不允许任何状态直接迁移到放量。
  - [x] 淘汰状态不得直接回到观察、保留或放量；若未来需要恢复，必须由后续 Story 单独建模，而不是在本 Story 留隐式后门。
  - [x] 记录每次阻断的原因、请求者、请求时间和目标状态，供后续治理和工作台复用。
- [x] 补充测试（AC: 1, 2, 3, 4, 5）
  - [x] 编写状态机单元测试，覆盖创建、允许迁移、非法迁移和终态阻断。
  - [x] 编写无最近结果依据时放量阻断测试。
  - [x] 编写状态历史持久化与顺序读取集成测试。
  - [x] 编写淘汰终态不可直接回主干的集成测试。

## Dev Notes

- 本 Story 承接 Story 2.1 的 CEU 生命周期落地，目标是在 Epic 2 中建立第二个核心经营对象 Strategy Card，使系统能显式表达“观察 / 保留 / 放量 / 冻结 / 淘汰”这组状态边界。
- 当前仓库已经有 Ledger 模块与 CEU 模块，但还没有 Strategy、Experiment、Approval 或 Workbench 模块；因此 Story 2.2 应先完成最小可审计的 Strategy Card 定义与状态机，不提前实现审批流、自动并入主干或工作台页面。
- 这条 Story 的关键不是“能切状态”，而是“只能按规则切状态”。状态机一旦允许隐式越级，就会破坏后续 Critic、审批和回退控制层的成立前提。
- PRD 已要求缺少最近结果依据时不得直接切换到放量，因此本 Story 需要为“依据”建立最小可测试表达，而不是把校验延后到 Experiment 或 Approval Story。
- 对于“淘汰后是否允许恢复”，本 Story 的明确边界是：淘汰为终态，不提供直接恢复路径；如后续需要恢复机制，应在独立 Story 中显式建模并附带审批/治理要求。

### Technical Requirements

- 必须新增独立 Strategy Card 模块，而不是把状态机继续塞进 CEU 关系摘要、Ledger payload 或临时配置中；Ledger 只保存事实，不保存策略对象主状态。
- Strategy Card 编号必须稳定且可读，格式与架构命名保持一致，采用 STR-0001 这类编号；状态切换不得重建编号。
- 状态机必须固定支持以下状态：观察、保留、放量、冻结、淘汰。实现时可使用稳定枚举值，但必须保留与这些业务状态的一一映射。
- 允许迁移规则必须明确写在服务层或规则表中，不允许依赖调用方自行判断，也不允许把规则散落到测试里。
- 任意状态切换都必须要求 reason 与结构化 basis；成功迁移和阻断迁移都要留痕，至少记录请求者、请求时间、目标状态和处理结果。
- 初始状态规则必须确定且可测试：默认观察；只有在创建时提供结构化判定依据时才允许直接初始化为保留。
- 缺少最近结果依据时，不允许直接切换到放量；最近结果依据至少需要可表达最近 30 天胜率、最近 30 天利润贡献及证据来源摘要。
- 淘汰必须作为终态实现，至少在本 Story 中不可直接回到观察、保留、放量等主干状态。
- 非法迁移阻断必须返回结构化结果，建议至少包含 allowed、from_status、to_status、blocking_reason、requested_by、requested_at、basis_snapshot。
- 状态历史必须可查询且按时间顺序稳定输出，便于后续 Strategy 工作台、档案中心与回放能力直接复用。
- 不要在本 Story 中提前实现 Approval、Critic 权重治理、Archive 档案视图或前端工作台页面；本 Story 的边界是 Strategy Card 定义、状态机和阻断规则。

### Architecture Compliance

- 对齐架构模块划分：Strategy 模块职责是管理 Strategy Card 的定义、状态机与档案关系，不应混入 CEU 或 Ledger 模块实现。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L171]
- 对齐架构核心能力：Strategy Card 需要支持记录适用场景与收益路径，并驱动放量 / 保留 / 观察 / 冻结 / 淘汰切换，同时将切换写入审计事件流。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L171]
- 对齐架构状态机：允许迁移规则必须遵守观察、保留、放量、冻结、淘汰之间的受限通路，且淘汰为终态，不可直接回到主干。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L452]
- 对齐产品工作台要求：任一状态切换都需要可见原因、时间和触发依据，且缺少最近结果依据时不允许直接切换到放量。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#L414]
- 对齐 PRD 数据契约：Strategy Card 至少需要能表达最近 30 天胜率、最近 30 天利润贡献、当前状态和最近一次状态切换原因，因此状态与依据字段不能退化成不可追溯的自由文本占位。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#L209]

### Library / Framework Requirements

- 优先沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 migration 机制，不额外引入 ORM、Pydantic、FastAPI、事件总线或状态机第三方库。
- 若需要状态枚举、迁移结果对象或审计记录，优先放在 src/domain/strategy/ 下的 dataclass 与 Enum 中，保持与 CEU 模块一致的实现风格。
- 时间字段继续使用 datetime 与 UTC 处理模式，保持与 LedgerRepository 和 CEURepository 当前实现一致。

### File Structure Requirements

- 新增 Strategy Card 领域代码优先放在 src/domain/strategy/，至少可拆分为 models.py、service.py，以及必要时的 transition_rules.py 或 history.py。
- SQLite 持久化实现应放在 src/infrastructure/persistence/strategy/；新增迁移继续放在 src/infrastructure/persistence/migrations/，沿用现有 schema_migrations 机制。
- 单元测试放在 tests/unit/strategy/；集成测试放在 tests/integration/strategy/。不要把 Strategy 状态机测试继续塞进 ceu 或 ledger 目录。
- 如果需要最小详情 DTO、阻断结果对象或状态历史对象，也应留在 Strategy 模块中，不要让 LedgerRepository 或 CEURepository 承担 Strategy 查询职责。

### Testing Requirements

- 必须验证 Strategy Card 编号生成稳定、可读且不会因状态切换而改变。
- 必须验证允许迁移矩阵中的每条合法通路至少有一个测试用例。
- 必须验证非法迁移至少覆盖：淘汰→放量、淘汰→保留、无依据直接→放量。
- 必须验证成功迁移会留下完整历史记录，且历史输出顺序稳定可查询。
- 必须验证阻断迁移也会留下可审计的阻断记录或等价结构化结果，不能只在调用栈里丢一个字符串异常。
- 必须验证创建时未提供结构化初始判定依据会默认落为观察，而提供完整依据时才允许直接创建为保留。
- 必须验证同一时间只有一个当前状态生效，不能出现主表状态与历史末项不一致。

### Previous Story Intelligence

- Story 2.1 已经建立了一个新的独立领域模块样板：src/domain/ceu/ + src/infrastructure/persistence/ceu/ + 单独迁移 + unittest/integration 分目录。Story 2.2 应尽量复用这套增量模式，而不是重新发明目录结构。
- Story 2.1 的 CR 已暴露出两个重要护栏：一是不要把不同语义字段混写在一起，例如 owner 与 responsible_party；二是不要让普通编辑污染 last_status_change 审计字段。对应到本 Story，当前状态、最近状态切换元数据和状态历史要保持职责清晰。
- Story 2.1 已经证明默认查询与阻断规则应下沉到服务层和仓储层，而不是依赖调用方额外记住过滤条件。对应到本 Story，非法迁移和放量前依据校验必须成为服务默认行为。
- 当前 Git 历史仍然很短，说明代码库还处于小步增量阶段；本 Story 应继续保持低复杂度，不在状态机之外额外引入 UI、审批或自动化管道。

### Git Intelligence Summary

- 最近提交仍停留在 Epic 1 收尾，说明当前主干约定仍以“最小可运行领域模块 + SQLite 仓储 + unittest 集成测试”为核心节奏。
- Story 2.1 的实现与修复都还未提交，因此 Story 2.2 的上下文文件需要显式写清楚模式和护栏，避免后续 DS 在无提交参考时走偏。

### Project Structure Notes

- 当前 src/domain 下已有 ledger 与 ceu 两个模块，还没有 strategy 模块，这意味着本 Story 需要第一次建立 Strategy Card 的主模块骨架。
- implementation_artifacts 目录只用于 BMAD 跟踪，不是运行时代码位置；真实实现应进入 src/ 与 tests/。
- Story 2.3 会补 CEU 与 Strategy Card 的双向关联视图，因此 Story 2.2 只需要为 Strategy Card 提供稳定主键、状态与历史，不要提前做双向详情视图。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L284)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L171)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L452)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L209)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L414)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15.md#L15)
- [_bmad-output/implementation-artifacts/2-1-ceu-lifecycle-management.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/2-1-ceu-lifecycle-management.md)
- [src/domain/ceu/service.py](/workspace/Glimpse-2.0/src/domain/ceu/service.py)
- [src/infrastructure/persistence/ceu/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/ceu/repository.py)
- [src/infrastructure/persistence/ledger/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/ledger/repository.py)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Debug Log References

- git --no-pager log --oneline -5
- python -m unittest tests.unit.strategy.test_service tests.integration.strategy.test_repository_and_service
- python -m unittest discover -s tests -t . -p 'test_*.py'

### Completion Notes List

- 已根据 Epic 2 的 Story 2.2 要求、PRD、Architecture、对抗式审查和 Story 2.1 的实际实现经验，生成 ready-for-dev 级上下文。
- 已把原始 Story 中缺失的非法迁移阻断、放量前依据校验和淘汰终态约束显式写入验收与测试要求，避免 DS 阶段把状态机实现成“可任意切换”的软约定。
- 已明确本 Story 只落地 Strategy Card 定义、状态机、历史与阻断规则，不提前实现审批流、档案中心、工作台页面或 CEU 双向关联视图。
- 已把 Story 2.1 的关键经验固化为护栏：独立领域模块、SQLite 增量迁移、服务层默认规则下沉、审计字段职责分离。
- 已在 VS 中进一步明确初始状态默认规则、结构化依据字段和阻断迁移留痕要求，降低 DS 阶段出现自由文本 basis 或任意初始状态的风险。
- Ultimate context engine analysis completed - comprehensive developer guide created.
- 已新增独立 Strategy Card 模块，落地状态枚举、结构化依据对象、当前状态元数据和状态迁移/阻断结果对象。
- 已新增 SQLite Strategy 仓储与 0004 迁移，持久化 Strategy Card 主表与迁移历史表，并保证 schema_migrations 链路兼容现有 ledger 与 CEU 模块。
- 已实现 StrategyCardService 的创建、编辑、详情、历史查询与受限状态迁移；默认初始状态为观察，具备结构化依据时才允许直接初始化为保留。
- 已实现放量前依据校验、非法迁移结构化阻断、淘汰终态保护，以及阻断迁移也进入审计历史的规则。
- 已完成 Strategy 单元测试与集成测试，定向测试 8 项通过，完整回归 36 项通过。
- 已根据 code review 修正 StrategyCard 的 evidence 语义边界，避免普通状态迁移把 last_transition_basis 误写为 latest_result_evidence。
- 已补齐状态机关键测试，覆盖“请求保留但缺少依据自动回落观察”、“允许迁移矩阵合法通路”、“放量缺少完整结果依据阻断”及阻断原因审计断言；修复后定向测试 13 项通过，完整回归 41 项通过。

### File List

- _bmad-output/implementation-artifacts/2-2-strategy-card-state-machine.md
- src/domain/strategy/__init__.py
- src/domain/strategy/models.py
- src/domain/strategy/service.py
- src/infrastructure/persistence/strategy/__init__.py
- src/infrastructure/persistence/strategy/repository.py
- src/infrastructure/persistence/migrations/0004_create_strategy_cards.sql
- tests/unit/strategy/__init__.py
- tests/unit/strategy/test_service.py
- tests/integration/strategy/__init__.py
- tests/integration/strategy/test_repository_and_service.py
- _bmad-output/implementation-artifacts/sprint-status.yaml

## Change Log

- 2026-04-16: 创建 Story 2.2 implementation artifact，并将 sprint-status 中 2-2 更新为 ready-for-dev。
- 2026-04-16: 完成 Story 2.2 验证修订，补齐初始状态默认规则、结构化依据字段和阻断迁移审计要求。
- 2026-04-16: 完成 Story 2.2 开发实现与测试，新增 Strategy Card 领域模型、状态机服务、SQLite 仓储、0004 迁移及对应单元/集成测试，并将 Story 状态推进到 review。
- 2026-04-16: 根据 code review 修正 latest_result_evidence 与 last_transition_basis 的语义混写问题，并补齐状态机关键路径与阻断审计测试，复测通过后保持 Story 为 review。
- 2026-04-16: Code review 修复完成并复测通过，Story 2.2 状态由 review 变更为 done。