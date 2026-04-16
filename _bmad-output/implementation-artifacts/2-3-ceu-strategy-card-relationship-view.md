# Story 2.3: 实现 CEU 与 Strategy Card 关联视图

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 查看 CEU 与 Strategy Card 的双向关联,
so that 我可以知道一个经营单元为何被当前策略纳入或排除，并能处理未完成关联的治理对象。

## Acceptance Criteria

1. 某个 CEU 已关联一张或多张 Strategy Card 时，系统必须支持查询其关联策略列表，并返回每张策略的当前状态、最近结果摘要、关联时间、关联原因和可跳转标识；建立或移除关联时必须记录操作者、时间和原因，并同步维护 CEU 的关联摘要。
2. 某张 Strategy Card 被一个或多个 CEU 使用时，系统必须支持查询其覆盖的 CEU 列表，并返回这些 CEU 的当前状态、最近经营摘要和风险摘要；双向查询结果必须来自确定性关联模型，而不是仅依赖自由文本或摘要字段推断。
3. 某个 CEU 暂未关联任何有效 Strategy Card 时，系统必须在查看详情或生成默认执行候选集合时明确标记该对象为未完成关联，并阻止其进入默认执行候选集合，直到关联关系被补齐；详情返回必须提供结构化关联完整性标记与阻断原因，而不是仅依赖调用方自行推断。
4. 系统中存在未完成关联的 CEU 时，治理者或运营者查询治理工作面必须能看到待补齐队列或等价治理视图，并显示责任人、阻断原因、补齐时限和当前治理状态；缺少关联必须作为显式缺失项进入治理链路，而不是静默失败。若系统发现某个 active CEU 缺少有效关联、仅关联已淘汰策略或关联目标不存在，必须以确定性规则将其置入 needs-completion 或等价治理阻断状态，并分配责任人及 review_due_at。
5. 某个 CEU 的关联被删除、失效或仅指向已淘汰 Strategy Card 时，系统必须将该 CEU 重新视为关联不完整对象，并在默认执行候选过滤、恢复一致性校验和治理队列中保持同一口径。

## Tasks / Subtasks

- [x] 定义 CEU 与 Strategy Card 的确定性关联模型与读模型（AC: 1, 2, 3, 4, 5）
  - [x] 新增独立关联实体，至少覆盖 ceu_no、strategy_card_no、associated_by、associated_at、association_reason。
  - [x] 定义 CEU 详情侧的关联策略读模型，至少包含 card_no、status、latest_result_evidence、last_transition_reason、associated_at、association_reason。
  - [x] 定义 Strategy Card 详情侧的关联 CEU 读模型，至少包含 ceu_no、status、performance_summary、risk_summary、governance_snapshot，以及该 CEU 与当前策略的关联原因或关联时间摘要。
  - [x] 为 CEU 详情定义结构化 association_completeness 或等价标记，至少能表达 has_valid_association、blocking_reason、missing_items。
  - [x] 明确 relationship_summary 只是派生摘要；真实关联状态必须由独立关联模型决定，不能继续把摘要字段当作唯一真相源。
- [x] 实现 SQLite 关联持久化与双向查询（AC: 1, 2, 3, 4, 5）
  - [x] 在现有 schema_migrations 链路下新增 CEU-Strategy 关联表及必要索引，不破坏现有 ledger、CEU 与 Strategy 迁移顺序。
  - [x] 提供按 ceu_no 查询关联策略、按 strategy_card_no 查询关联 CEU、建立关联、移除关联和判定是否存在有效关联的方法。
  - [x] 关联写入或删除后，同步刷新 CEU.relationship_summary 中的 strategy_card_refs 与关联数量摘要，避免摘要与真实关系漂移。
- [x] 将关联完整性接入 CEU 候选过滤与治理规则（AC: 3, 4, 5）
  - [x] 扩展 CEU 默认执行候选集合规则：不仅要求 status=active，还要求至少存在一条有效 Strategy Card 关联。
  - [x] 扩展 CEU 恢复一致性校验：缺少关联、仅关联已淘汰策略或关联目标不存在时，统一输出结构化缺失项并进入 needs-completion / needs-governance 流程。
  - [x] 将“strategy-card-association-missing”或等价缺失项纳入治理队列视图，与责任人、review_due_at、governance_status 一起返回。
  - [x] 明确 active CEU 在发现缺少有效关联时的治理入口：系统必须以确定性规则写入 responsible_party、review_due_at、governance_status，并避免对象长期停留在 active 但静默阻断的模糊状态。
  - [x] 若关联删除或策略淘汰导致 CEU 失去有效覆盖，治理检查必须能识别该对象并保持幂等升级语义。
- [x] 实现双向详情查询服务（AC: 1, 2, 4, 5）
  - [x] 提供 CEU 详情关联查询入口，返回关联 Strategy Card 列表及最近结果摘要。
  - [x] 提供 Strategy Card 详情关联查询入口，返回被覆盖 CEU 列表及最近经营/风险摘要。
  - [x] 复用现有 LedgerBackedCEUSummaryProvider 与 StrategyCardRecord，避免再造新的经营事实存储或策略状态缓存。
- [x] 补充测试（AC: 1, 2, 3, 4, 5）
  - [x] 编写关联建立/删除单元测试，覆盖去重、摘要同步和双向查询入口。
  - [x] 编写双向查询集成测试，验证 CEU 侧和 Strategy 侧都能读到正确关联对象与摘要。
  - [x] 编写未关联 CEU 默认候选阻断测试，验证 active 但无有效关联的 CEU 不会进入默认执行候选集合。
  - [x] 编写未关联 CEU 治理队列测试，验证缺少关联会进入待补齐/治理视图并保留责任人与时限。
  - [x] 编写“仅关联已淘汰 Strategy Card”测试，验证对象会被视为关联不完整并进入相同治理口径。

## Dev Notes

- 本 Story 承接 Story 2.1 的 CEU 生命周期与 Story 2.2 的 Strategy Card 状态机，目标不是做一层展示用拼装，而是把 CEU 与 Strategy Card 之间的关系从摘要字段升级为可治理、可双向查询、可阻断候选进入的确定性模型。
- 当前仓库没有前端工作台代码，现阶段“关联视图”应优先落在领域服务、查询 DTO 与 SQLite 关系模型上，保证后续工作台 Story 可以直接复用；不要为了满足“详情页”措辞提前引入 UI scaffold。
- Story 2.1 目前仍把 strategy_card_refs 放在 relationship_summary 中，且恢复一致性校验依赖该摘要字段。2.3 的关键是把真实关系迁移到独立关联表，但保留并同步摘要字段，避免 2.1 与 2.3 之间出现双源真相冲突。
- Story 2.2 已明确 Strategy Card 的 retired 为终态，因此 2.3 不能把“存在任意关联”视为合格关联。若 CEU 仅关联已淘汰策略，应被视为关联不完整对象，而不是错误进入默认执行候选集合。
- AR 已明确指出 2.3 若只做“可查看关联”而不定义待补齐队列或治理视图，会把坏对象挡在门外却没有处理出口；因此本 Story 必须把未关联 CEU 的治理可见性写成硬要求，而不是留给后续工作台再补。

### Technical Requirements

- 必须新增独立 CEU-Strategy 关联模型或关联表，不允许继续只依赖 CEU.relationship_summary.strategy_card_refs 这类摘要字段来判断真实关联状态。
- 关联关系必须支持一对多与多对多读取语义，至少允许一个 CEU 关联多张 Strategy Card，并允许一张 Strategy Card 覆盖多个 CEU。
- 建立、删除关联都必须要求 associated_by 与 association_reason，并保留 associated_at；不能只做无审计的静态映射。
- CEU 默认执行候选集合的完整口径必须下沉到服务层：status=active 且存在至少一条有效关联；“有效关联”至少要求 Strategy Card 记录存在且当前状态不为 retired。
- CEU 与 Strategy 的双向读模型必须保留关系级依据，至少能够回答“这条关联是谁、何时、因为什么建立的”；仅返回策略最近状态原因不足以回答本 Story 的业务问题。
- CEU 恢复一致性校验必须升级为依赖真实关联关系，而不是仅检查 strategy_card_refs 字符串列表是否非空。
- “缺少关联”必须成为与 risk-summary-missing 同级的结构化缺失项，进入 governance snapshot、待补齐队列和升级检查，而不是仅在详情页显示提示文字。
- active CEU 一旦被发现缺少有效关联，必须有确定性治理出口，至少明确状态变更、责任人分配与补齐时限；不能只在候选过滤阶段临时拦截。
- Strategy Card 详情查询返回的 CEU 摘要必须优先复用现有 CEU 详情摘要聚合边界，不要在 Strategy 侧复制一份经营事实缓存。
- 不要在本 Story 中提前实现权限系统、工作台前端、审批流、策略恢复路径或自动修复流程；本 Story 边界是关系建模、双向查询、候选阻断与治理可见性。

### Architecture Compliance

- 对齐架构职责：CEU 模块负责关联 Strategy Card 并控制是否进入候选执行集合；Strategy 模块负责维护自身状态机与最近结果摘要。2.3 必须通过两者协作实现关联视图，而不是把状态管理塞回 CEU 或把 CEU 摘要塞进 Strategy 主表。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L160]
- 对齐产品数据契约：CEU 数据契约明确包含“关联 Strategy Card”，Strategy Card 数据契约也要求能追踪最近状态和结果依据，因此 2.3 的双向查询必须返回真实对象关系和最小摘要，而不是仅回传编号列表。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#L186]
- 对齐设计原则：任何关键动作都必须留下可审计轨迹，因此关联建立/移除必须有操作者、原因和时间。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#L176]
- 对齐 AR 结论：未关联 CEU 不仅要阻断进入默认执行候选，还必须有待补齐队列或治理视图，否则对象只能被挡住却没有治理出口。[Source: _bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md#L13]

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 migration 机制，不额外引入 ORM、图数据库或查询构建器。
- 关系查询与摘要拼装优先通过现有 CEURepository / StrategyCardRepository 风格实现；如果需要新的读模型，放在 src/domain/ceu/ 或 src/domain/strategy/ 的 dataclass 中。
- 继续使用 datetime 与 UTC 处理关联时间、治理时限和审计字段，保持与现有 CEU/Strategy 仓储一致。

### File Structure Requirements

- 关联领域逻辑优先放在 src/domain/ceu/ 下的新服务或读模型文件中，必要时可新增专用关系服务；不要把 CEU-Strategy 关系逻辑散落到 ledger 模块。
- SQLite 关联持久化可新增到 src/infrastructure/persistence/ceu/ 或独立关系仓储文件中，但必须保持与现有 CEU/Strategy 仓储的一致风格，并复用同一 migration 目录。
- 关联相关单元测试可放在 tests/unit/ceu/ 或新增明确命名文件；集成测试可放在 tests/integration/ceu/，不要把 2.3 的验证塞进 strategy 目录后导致 CEU 候选规则缺失。
- implementation_artifacts 只记录 BMAD 上下文，不是运行时代码位置；真实实现仍必须落到 src/ 与 tests/。

### Testing Requirements

- 必须验证关联建立后，CEU 侧可查到关联策略列表，Strategy 侧可查到关联 CEU 列表。
- 必须验证双向查询结果包含关系级审计信息，至少覆盖 associated_at 与 association_reason 或其等价字段。
- 必须验证建立或移除关联会同步刷新 CEU.relationship_summary 的 strategy_card_refs，且摘要与真实关联表保持一致。
- 必须验证 active 但无有效关联的 CEU 不会进入默认执行候选集合。
- 必须验证 active CEU 在失去有效关联时会进入确定性的治理阻断状态，并被分配 responsible_party 与 review_due_at，而不是继续停留在无显式治理出口的 active 状态。
- 必须验证 CEU 恢复或治理检查时，缺少关联会产生结构化缺失项并进入待补齐/治理视图。
- 必须验证仅关联 retired Strategy Card 的 CEU 会被视为关联不完整对象，而不是候选合格对象。
- 必须验证重复建立同一 CEU-Strategy 关联时的确定性行为，至少保证不生成脏重复关系。
- 必须验证双向查询返回的摘要来源于现有 CEU/Strategy 事实边界，而不是手工拼接的平行缓存。

### Previous Story Intelligence

- Story 2.1 已经落地了治理队列、恢复一致性校验和默认执行候选过滤。2.3 应在其基础上扩展“有效关联”校验，而不是重新发明第二套候选过滤入口。
- Story 2.1 的一个关键边界是 relationship_summary 只是轻量摘要；2.3 应把它升级为派生字段而不是唯一真相源，这样才能避免恢复校验与双向查询继续依赖字符串列表。
- Story 2.2 已建立独立 Strategy 模块、稳定编号、状态机和最新结果依据字段。2.3 不应修改其状态机规则，只应消费 card_no、status 和 latest_result_evidence 等既有输出。
- Story 2.2 的 code review 已暴露“不要把不同语义字段混写”的护栏。对应到 2.3，不要把关联审计、治理状态和业务摘要塞进同一个自由文本字段。

### Git Intelligence Summary

- 当前主干模式仍然是“独立领域模块 + SQLite 仓储 + unittest 集成测试 + BMAD artifact 同步”，2.3 应继续遵循这个节奏，小步增加关联模型与查询服务。
- 2.1 和 2.2 的实现都未形成额外提交边界，因此 2.3 的 story 文件需要把复用点和新增约束写得足够明确，避免后续 DS 直接在已有服务上做隐式耦合修改。

### Project Structure Notes

- 当前代码里 CEU 对 Strategy 的关系仍停留在 relationship_summary.strategy_card_refs 摘要层，没有独立关联表或双向查询服务；2.3 将是第一次把这层关系显式建模。
- 现有 grep 结果显示 strategy_card_refs 只在 CEU service 的恢复校验和摘要归一化里使用，这意味着 2.3 需要从根上改写关联判定来源。
- 当前仓库没有工作台 UI，因此“治理工作面”应先通过治理队列查询服务或等价读模型落地，让后续 UI Story 直接复用。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L318)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L160)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L147)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L186)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md#L13)
- [_bmad-output/implementation-artifacts/2-1-ceu-lifecycle-management.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/2-1-ceu-lifecycle-management.md)
- [_bmad-output/implementation-artifacts/2-2-strategy-card-state-machine.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/2-2-strategy-card-state-machine.md)
- [src/domain/ceu/service.py](/workspace/Glimpse-2.0/src/domain/ceu/service.py)
- [src/domain/strategy/service.py](/workspace/Glimpse-2.0/src/domain/strategy/service.py)
- [src/infrastructure/persistence/ceu/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/ceu/repository.py)
- [src/infrastructure/persistence/strategy/repository.py](/workspace/Glimpse-2.0/src/infrastructure/persistence/strategy/repository.py)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 已根据 Epic 2 的 Story 2.3、PRD、Architecture、AR Round 4、Story 2.1 和 Story 2.2 的实际实现结果，生成 ready-for-dev 级上下文。
- 已把 2.3 的关键边界明确为“独立关联模型 + 双向查询 + 候选阻断 + 治理出口”，避免 DS 只做展示型 join 而忽略未关联对象的治理问题。
- 已把 relationship_summary 降级为派生摘要，明确真实关联状态必须来自确定性关系模型，避免 CEU 恢复校验继续依赖自由文本列表。
- 已把 retired Strategy Card 对关联有效性的影响显式写入 2.3 验收与测试要求，避免后续把“存在任意关联”误当成合格候选条件。
- 已在 VS 中进一步明确关系级审计信息必须进入双向读模型，并补齐 active CEU 失去有效关联后的确定性治理入口，降低 DS 阶段把关联阻断实现成“只拦候选、不进治理”的风险。
- DS 已新增 CEU-Strategy 独立关联表、关系读模型与 CEUStrategyRelationshipService，并将 CEU 默认候选过滤、恢复一致性校验和治理队列改为依赖真实关联关系。
- DS 已让关联写入/删除自动同步 relationship_summary.strategy_card_refs 与 strategy_card_count，避免摘要与真实关联表漂移。
- DS 已补齐单元与集成测试，覆盖双向查询、关系级审计信息、active CEU 失去有效关联后的治理阻断、retired 策略边界，以及全仓 41 项回归通过。
- CR 修复已将关联表写入与 relationship_summary 同步收敛为单事务，避免摘要刷新失败时出现半提交关系。
- CR 修复已把 get_detail 保持为纯读路径；治理状态归一化仅发生在候选过滤与显式治理检查中，避免读取详情时产生隐式状态变更。
- CR 修复已补充回归测试并新增 .gitignore，工作树中的 Python 缓存产物已从本次 Story 交付范围中清理出去。

### File List

- _bmad-output/implementation-artifacts/2-3-ceu-strategy-card-relationship-view.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/ceu/models.py
- src/domain/ceu/service.py
- src/domain/ceu/relationships.py
- src/domain/ceu/__init__.py
- src/infrastructure/persistence/ceu/repository.py
- src/infrastructure/persistence/migrations/0005_create_ceu_strategy_associations.sql
- tests/unit/ceu/test_service.py
- tests/integration/ceu/test_repository_and_service.py
- .gitignore

## Change Log

- 2026-04-16: 创建 Story 2.3 implementation artifact，并将 sprint-status 中 2-3 更新为 ready-for-dev。
- 2026-04-16: 完成 Story 2.3 验证修订，补齐关系级关联原因/时间输出与 active CEU 失去有效关联后的确定性治理入口。
- 2026-04-16: 完成 Story 2.3 开发实现，新增 CEU-Strategy 关联表、双向查询服务、关联驱动的候选/治理规则，并将故事状态推进到 review。
- 2026-04-16: 完成 Story 2.3 CR 修复，消除关联写入非原子同步与详情读路径副作用问题，补齐回归测试并在全量 41 项测试下验证通过，将故事状态推进到 done。