# Story 4.3: 实现 State Snapshot 生成与存储

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 系统生成并保存状态快照,
so that Observe、Model、Judge 和 Evolve 之间有稳定的中间事实层，而不是临时汇总结果。

## Acceptance Criteria

1. 某个时间窗口内已经具备四层账本数据时，系统必须生成包含平台角色状态、赛道成熟度、模式有效度、风险健康度和收益前台优先级的 State Snapshot，并为其分配唯一标识。
2. 某个对象后续需要回放、阶段检查或对比历史状态时，系统必须能够按对象范围与时间窗口读取已存储的 State Snapshot，而不依赖实时重新汇总才能查看历史状态。
3. 某个快照窗口缺少任一必需账本覆盖时，系统必须将该 State Snapshot 标记为不完整，并保留缺失来源摘要，且不得把该快照直接视为正式阶段门槛依据。
4. 某个已标记不完整的 State Snapshot 被下游引用时，系统必须显式暴露其证据不完整状态与 formal-use 阻断语义；4.3 不提前实现 Critic/Replay 全量逻辑，但必须提供稳定、可查询、可复用的阻断字段或服务入口，防止 4.4 / 4.6 再次临时发明规则。

### Review Findings

- [x] [VS][Remediation] 4.3 原文没有锁定第一版的 subject scope，DS 容易把 Snapshot 扩张成 CEU / Strategy / Experiment 全对象通用引擎，超出当前已落地事实层范围。现已明确：4.3 MVP 先锁定 subject_type=experiment、subject_id=experiment_no；跨对象泛化留待后续 story 明确扩展。
- [x] [VS][Remediation] “缺少必需账本覆盖”原文未定义第一版完整性矩阵，DS 容易对 market / execution / operating / risk 各自发明不同 gating 口径。现已明确：4.3 MVP 的 formal-use completeness 先锁定为 execution、operating、risk 三类窗口覆盖必需；market ledger 在 4.3 中仅作为可选观察输入，不作为 complete 判定前置。

## Tasks / Subtasks

- [x] 定义 State Snapshot 领域模型与稳定枚举（AC: 1, 2, 3, 4）
  - [x] 新增 StateSnapshot、StateSnapshotCoverage 或等价稳定模型，至少覆盖 snapshot_no、window_start、window_end、subject_type、subject_id、platform_role_state、track_maturity、pattern_effectiveness、risk_health、frontstage_priority、input_summary、generated_at。
  - [x] 显式建模 evidence_complete / incomplete_reason / missing_sources / include_in_formal_decision 或等价稳定字段，避免调用方仅靠空值猜测是否可用于阶段判断。
  - [x] 为对象范围建模稳定查询维度，至少支持按 subject_type、subject_id 和时间窗口定位快照，而不是只支持最新一条读取；4.3 MVP 先锁定 subject_type=experiment、subject_id=experiment_no，不在本 story 提前泛化到 CEU / Strategy / System 全对象范围。

- [x] 实现状态建模服务与覆盖度校验（AC: 1, 3, 4）
  - [x] 新增 StateSnapshotService 或等价统一服务，集中执行窗口期账本汇总、状态建模和覆盖度校验，不允许调用方直接拼装并写入 snapshot。
  - [x] 状态建模输入必须来自已落账的四层账本窗口数据，不允许适配器或外部调用方绕过账本直接写入 Snapshot 事实。
  - [x] 将平台角色状态、赛道成熟度、模式有效度、风险健康度、收益前台优先级的生成逻辑做成稳定、可测试的规则，而不是散落在查询层临时计算；4.3 第一版允许把这五个字段实现为确定性的分类/摘要值，而不是提前引入 4.4 Critic 式权重评分。
  - [x] 缺少必需账本覆盖时必须生成“不完整但可查询”的 snapshot，并保留 missing_sources / incomplete_reason；不得因为不完整而完全丢弃该窗口事实。4.3 MVP 的 formal-use completeness 先锁定 execution、operating、risk 三类窗口覆盖必需；market 只作为可选观察输入，不作为 complete gating 前置。
  - [x] 提供 require_complete_snapshot、can_use_for_formal_decision 或等价下游判断入口，供 4.4 Critic 与 4.6 Replay 直接复用，而不是让下游各自重新解释不完整语义。

- [x] 实现 State Snapshot 持久化与只读查询（AC: 1, 2, 3, 4）
  - [x] 在持久化层新增 State Snapshot 主表及必要索引，保证 snapshot_no 唯一，并支持 subject_type + subject_id + window_start/window_end 的稳定查询。
  - [x] Snapshot 写入必须与输入摘要、覆盖度状态保持同一事务语义，避免出现主快照已保存但 missing_sources 或 formal-use 标记缺失的半状态。
  - [x] 提供历史列表与单条明细查询接口，保证读取路径只读，不在读取时补算状态或修复不完整标记。
  - [x] 若当前窗口重复生成 snapshot，必须定义明确策略：要么幂等复用同一窗口结果，要么以新 snapshot_no 追加版本，并将策略写成稳定规则与测试，不得默默覆盖历史事实。

- [x] 接入 4.2 结果事实层并固化下游复用契约（AC: 1, 3, 4）
  - [x] 状态建模优先消费 4.2 已落地的 Experiment 结果摘要与账本事实，而不是重新从 Experiment 主记录自由推断临时状态。
  - [x] 明确 4.3 不直接实现 Critic 打分与 Replay 结论，但必须把 Snapshot 的 evidence_complete、missing_sources、formal-use gating 作为稳定输出契约写入模型与查询接口。
  - [x] 若窗口期内存在共享归因或半自动结果摘要，Snapshot 必须保留足够输入摘要以支撑后续评分/回放解释，不得把 4.2 的来源语义压缩丢失。
  - [x] 4.3 MVP 的对象范围先与 4.2 已落地事实层对齐到 experiment scope，不提前构建跨 CEU / Strategy / Resource 的统一状态聚合器。

- [x] 补充测试（AC: 1, 2, 3, 4）
  - [x] 编写快照生成单元测试，验证完整窗口可以生成五个核心状态字段与唯一 snapshot_no。
  - [x] 编写历史快照读取集成测试，验证按对象范围与时间窗口可查询历史 snapshot，且读取不依赖实时重算。
  - [x] 编写不完整快照测试，验证缺失必需账本覆盖时会写出 evidence_complete=False、missing_sources 和 formal-use 阻断字段，而不是静默生成“看起来完整”的快照。
  - [x] 编写下游复用测试，验证不完整快照会通过统一服务或字段语义阻断正式阶段门槛使用，并为 4.4 / 4.6 暴露稳定的 incomplete 标记。
  - [x] 编写幂等或版本追加测试，锁定同一对象同一窗口重复生成 snapshot 的预期行为，防止历史被覆盖或无控制膨胀。

## Dev Notes

- Epic 4 的目标不是只让 Experiment 能执行，而是让 Observe、Model、Judge、Evolve 之间共享一层诚实、稳定、可回放的中间事实。4.3 正是这层事实的第一次正式落地，因此不能退化成“查询时临时汇总”。
- 架构已通过 ADR-06 明确 State Snapshot 是独立领域实体，而不是 Stage Gate 或 Critic 的附属缓存。DS 阶段必须把快照当成主实体设计，保证编号、历史查询和 formal-use gating 都稳定可复用。
- 4.2 已经把 Experiment 结果摘要、共享归因、manual/adapter 来源语义做成稳定事实层；4.3 应优先消费这些已落地事实，而不是回头从 Experiment 主记录重新推断窗口状态。
- 当前仓库还没有独立的 State Snapshot 模块实现，DS 阶段需要建立最小后端骨架，但不要提前把 4.4 Critic 打分、4.6 Replay 界面或 Stage Gate 全量逻辑一起塞进 4.3。
- adversarial review 已经指出，如果 State Snapshot 不作为独立交付物落地，Model 与 Evolve 会继续依赖临时汇总，后续回放与阶段检查会失真。4.3 必须一次性把这条护栏写实。
- 结合当前仓库现实，4.3 第一版的可执行范围应先锁到 experiment scope：Experiment 已经稳定持有 window_start/window_end，4.2 也已经把 execution / operating / risk 结果事实接到 Experiment 上；若此时直接泛化到 CEU / Strategy 全对象，会把范围从“中间事实层”扩大为“全局状态汇总引擎”。
- 结合 4.2 的 MVP 白名单，4.3 的 complete gating 第一版也应先锁 execution / operating / risk 三类覆盖；market 观察信号仍可进入 input_summary，但不应在 4.3 中提前成为 formal-use completeness 的硬门槛。

### Technical Requirements

- 必须把 State Snapshot 建模为独立领域实体，至少包含唯一编号、时间窗口、对象范围、五个核心状态维度、输入摘要与生成时间。
- 必须显式输出 evidence_complete、missing_sources、incomplete_reason、include_in_formal_decision 或等价稳定语义，避免后续模块再猜测 snapshot 是否可用于正式判断。
- Snapshot 生成必须严格消费账本事实层；任何外部观察或适配器输入都必须先成为 Ledger 记录，再进入状态建模服务。
- Snapshot 查询接口必须保持只读，不能在读取时补算窗口状态、自动修复 coverage，或根据当前账本覆盖重写历史 snapshot。
- 需要定义同一对象同一时间窗口重复生成的稳定行为。推荐优先采用“同一窗口追加新 snapshot_no 并保留历史版本”的显式策略，除非 DS 能证明幂等复用更符合后续回放语义。
- 不完整 snapshot 必须可被保存和查询，但默认不得作为正式阶段门槛依据；该 gating 语义必须可直接被 4.4 / 4.6 消费。
- 输入摘要至少要保留能解释快照的主要来源线索，尤其是 4.2 中已建立的 manual / adapter 和 shared attribution 相关结果事实，不得只留下最终五维状态值。
- 4.3 MVP 的对象范围必须先锁定为 experiment scope，不在本 story 提前覆盖 CEU / Strategy / Resource / System 级 snapshot 聚合。
- 4.3 MVP 的 completeness matrix 必须先锁定 execution、operating、risk 三类必需覆盖；market 作为可选观察输入，仅影响 input_summary 或 evidence summary，不作为 formal-use gating 前置。
- 五个状态字段在 4.3 中必须采用确定性的分类或摘要规则实现，不得提前引入 4.4 的五维打分、权重版本或建议状态逻辑。

### Architecture Compliance

- 对齐 Model 数据流：四层账本窗口数据必须经状态建模器生成状态快照并写入 State Snapshot，而不是查询时临时汇总。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L392]
- 对齐模块职责：State Snapshot 模块负责生成、存储时间窗口与对象范围，并为阶段门槛检查和回放提供中间事实层。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L204]
- 对齐 ADR-06：State Snapshot 必须作为独立领域实体，不能依赖实时重算。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L720]
- 对齐 PRD 数据契约：每个 State Snapshot 至少包含 Snapshot 编号、时间窗口、对象范围、五类状态、主要输入来源摘要与生成时间。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L292]
- 对齐 PRD 流程：Model 流程输入是四层账本最新数据，输出是当前状态表征与可存储的 State Snapshot。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L340]
- 对齐 Story 4.3 AC：必须同时实现快照生成、历史读取、不完整标记与下游 formal-use 限制四类能力。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L702]
- 对齐 adversarial review：State Snapshot 若不单独建模并交付，会削弱回放与阶段检查的稳定性；4.3 必须避免继续依赖临时汇总逻辑。[Source: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15.md#L27]

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 SQL migration 机制，不引入 ORM、消息总线或批处理框架。
- 新领域模型建议采用与 CEUGovernanceSnapshot、CircuitBreakerEvaluationSnapshot 相同的显式 dataclass 风格，保持 snapshot 语义和只读查询语义清晰。
- 若需要跨模块读取账本或 Experiment 结果摘要，优先通过现有 repository / service 注入模式接入，不要在 State Snapshot 模块里复制 Ledger 或 Experiment 模型。
- 时间字段继续使用 datetime 与 UTC；结构化摘要与 missing_sources 继续沿用仓库当前 sqlite + json.dumps 的持久化风格。

### File Structure Requirements

- 当前仓库尚无独立 State Snapshot 模块，优先新增 src/domain/state_snapshot/ 与 src/infrastructure/persistence/state_snapshot/，而不是把 4.3 逻辑硬塞回 experiment 或 control 模块。
- 若 DS 认为 4.3 必须直接复用 Experiment 查询，可在 src/domain/experiment/ 增加薄接口适配层，但核心 snapshot 模型与服务仍应落在独立 state_snapshot 模块中。
- 新迁移建议使用下一个序号 0012，并为 snapshot 主表与对象窗口查询增加必要索引。
- 单元测试优先放在 tests/unit/state_snapshot/；集成测试优先放在 tests/integration/state_snapshot/。若新增测试目录，必须补 __init__.py 以保证 unittest discover 不跳过。
- 当前 tests 里尚无 snapshot 目录；不要把 4.3 的核心测试继续堆进 experiment 目录，避免模块边界再次模糊。

### Testing Requirements

- 必须验证完整窗口快照能够生成五个核心状态字段、唯一 snapshot_no 和主要输入摘要。
- 必须验证历史读取按 subject_type、subject_id 和时间窗口工作，并且不依赖实时重算历史状态。
- 必须验证缺失必需账本覆盖时，snapshot 仍可查询，但 evidence_complete=False，missing_sources 与 formal-use 阻断字段会被稳定保存。
- 必须验证下游 formal-use 判断通过统一字段或服务语义工作，而不是由调用方重新发明“不完整”判断条件。
- 必须验证同一窗口重复生成 snapshot 的行为是稳定且可预期的，不会静默覆盖历史或制造不可解释的重复版本。
- 必须验证 4.3 第一版仅对 experiment scope 生效；超出 experiment 的 subject_type 若未实现，必须返回稳定阻断或明确未支持语义，而不是静默落空。
- 必须验证 complete gating 以 execution、operating、risk 为必需覆盖，market 缺失不会单独把 snapshot 降级为 incomplete。

### Previous Story Intelligence

- Story 4.2 已把 Experiment 结果关联和结果摘要收口为稳定事实层，因此 4.3 应直接消费这些事实，而不是重新从 Experiment 主记录或当前账本临时拼装窗口语义。
- Story 4.2 CR 暴露出两个重要经验：空数据不能冒充“已完成”，保留语义不能提前被业务 API 放开。4.3 同样必须防止“不完整 snapshot 看起来像正式 snapshot”或“未来才允许的下游用法被当前 story 提前放行”。
- Story 4.1 已经证明 Experiment 模块采用主表 + 历史 + 事务内更新是稳定模式；4.3 若需要版本化或重复生成策略，也应沿用显式历史保留而不是隐式覆盖。
- Repo memory 已明确 unittest discover 对新子目录要求 __init__.py；4.3 新建 tests/unit/state_snapshot/ 与 tests/integration/state_snapshot/ 时必须遵守。
- 当前全量回归基线是 2026-04-17 的 134 项 unittest 通过，4.3 至少应保持这一基线不回退。
- 4.2 已把 Experiment 结果事实白名单锁定为 execution / operating / risk，并明确 market 暂不进入结果归因口径；4.3 的 formal-use completeness 第一版应与这条已落地口径保持一致，避免 Story 之间互相打架。

### Project Structure Notes

- 当前 src/domain/ 下已有 approval、ceu、control、experiment、ledger、strategy，但没有 state_snapshot 模块；4.3 是引入这一独立模块的合适时机。
- 当前 src/infrastructure/persistence/migrations/ 已到 0011_create_experiment_result_links.sql，4.3 的最小持久化通常应接续为 0012。
- 代码库中已有 CEUGovernanceSnapshot 与 CircuitBreakerEvaluationSnapshot 两类 snapshot 命名先例，说明“显式 Snapshot 模型 + 结构化字段”符合现有风格。
- 当前 implementation artifacts 目录中还不存在 4.3 文档，本次 create-story 需要同时把 sprint-status 中 4-3 从 backlog 推进为 ready-for-dev。
- 当前最稳定的窗口语义来自 Experiment.window_start/window_end，因此 4.3 第一版若要尽量减少范围扩张，优先以 Experiment 作为 Snapshot subject 是最小可实现路径。

### References

- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L598)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L702)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L204)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L392)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L720)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L292)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L340)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15.md#L27)
- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-2-experiment-result-linking-mvp.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-2-experiment-result-linking-mvp.md)
- [/workspace/Glimpse-2.0/src/domain/ceu/models.py](/workspace/Glimpse-2.0/src/domain/ceu/models.py)
- [/workspace/Glimpse-2.0/src/domain/control/models.py](/workspace/Glimpse-2.0/src/domain/control/models.py)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 已根据 sprint-status 自动定位下一条 backlog story 为 4-3-state-snapshot-generation-and-storage。
- 已整合 Epic 4.3 原始 AC、架构中的 State Snapshot 模块职责、PRD 数据契约、4.2 已落地结果事实层，以及 adversarial review 对独立 Snapshot 交付的风险提醒，生成可直接进入 VS/DS 的 story artifact。
- 已将 4.3 的核心范围收口为“独立 State Snapshot 事实层”：生成、存储、历史读取、覆盖度校验和下游 formal-use gating，不提前扩张到 4.4 Critic 打分或 4.6 Replay UI。
- 已明确建议新增独立 state_snapshot 模块，并把新测试目录、迁移编号与只读查询约束写成开发护栏，降低 dev 阶段发明临时汇总方案的风险。
- 已完成 4.3 DS：新增独立 state_snapshot 领域模型、生成服务、SQLite 仓储和 0012 migration，并将快照 scope 锁定为 experiment。
- 已把 4.3 formal-use gating 落成稳定契约：execution / operating / risk 为必需覆盖，market 仅进入可选 input_summary，不参与 hard gating。
- 已补齐 state_snapshot 单元与集成测试，覆盖完整快照、不完整快照、历史查询和同窗口追加版本策略。
- 已完成 4.3 定向回归 7 项与全量 unittest 134 项复测，未发现额外 code review findings，story 达到 clean review 并可推进 done。

### Debug Log References

- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/sprint-status.yaml
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-2-experiment-result-linking-mvp.md
- create-story: git --no-pager log --oneline -5
- dev-story: python -m unittest tests.unit.state_snapshot.test_service tests.integration.state_snapshot.test_repository_and_service
- dev-story: python -m unittest

### File List

- _bmad-output/implementation-artifacts/4-3-state-snapshot-generation-and-storage.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/state_snapshot/__init__.py
- src/domain/state_snapshot/models.py
- src/domain/state_snapshot/service.py
- src/infrastructure/persistence/migrations/0012_create_state_snapshots.sql
- src/infrastructure/persistence/state_snapshot/__init__.py
- src/infrastructure/persistence/state_snapshot/repository.py
- tests/integration/state_snapshot/__init__.py
- tests/integration/state_snapshot/test_repository_and_service.py
- tests/unit/state_snapshot/__init__.py
- tests/unit/state_snapshot/test_service.py

## Change Log

- 2026-04-17: 创建 Story 4.3 implementation artifact，整合 Epic 4.3、State Snapshot 架构职责、PRD 数据契约、4.2 已落地结果事实层与 adversarial review 风险提示，并将 sprint-status 中 4-3 更新为 ready-for-dev。
- 2026-04-17: 完成 Story 4.3 VS remediation，锁定第一版 snapshot subject scope 为 experiment，并将 formal-use completeness 矩阵收口为 execution / operating / risk 三类必需覆盖；同时明确五个状态字段在 4.3 中采用确定性分类/摘要规则，不提前引入 4.4 Critic 权重打分。
- 2026-04-17: 完成 Story 4.3 DS，新增独立 state_snapshot 模块、SQLite 持久化、0012 migration 与 state snapshot 单元/集成测试；快照策略采用同窗口追加新 snapshot_no 保留历史版本。
- 2026-04-17: 完成 4.3 clean review 收尾，定向 state_snapshot 回归 7 项与全量 unittest 134 项均通过，未发现需要继续修复的 code review findings，story 状态推进为 done。