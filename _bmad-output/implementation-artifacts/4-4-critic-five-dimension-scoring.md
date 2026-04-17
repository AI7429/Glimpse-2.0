# Story 4.4: 实现 Critic 五维评分服务

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 运营者,
I want 让系统对 CEU、Strategy Card 和 Experiment 执行五维评分,
so that 我能基于统一评价而不是单一流量判断做经营决策。

## Acceptance Criteria

1. 某个对象具备可评分窗口事实时，系统必须输出收入贡献、资产复利、可迁移性、风险损耗和人工耗时五个维度分数，并给出总分与建议状态。
2. 某次评分结果被查询时，系统必须返回所采用的时间窗口、主要输入摘要、权重版本和关键依据说明，而不是只返回一个总分。
3. 某次评分缺少关键维度证据、引用到不完整 State Snapshot，或只能看到单一流量信号时，系统必须返回 evidence-insufficient 或 data-insufficient 结论，并阻断可直接用于放量的建议。
4. 某个 CriticEvaluation 被下游消费时，系统必须稳定暴露对象范围、窗口、五维分拆、总分、建议状态、权重版本与证据摘要，为 4.5 权重治理和 4.6 回放中心复用。

### Review Findings

- [x] [VS][Remediation] 4.4 原文写 CEU、Strategy Card 和 Experiment 三类对象统一评分，但 4.3 当前只稳定落地了 experiment-scope State Snapshot。若不先锁第一版范围，DS 很容易临时发明 strategy / ceu 级 snapshot 聚合器。现已明确：4.4 MVP 先锁定 subject_type=experiment，后续对象泛化留待 snapshot 能力扩展后再进入。
- [x] [VS][Remediation] 4.4 需要引用权重版本，但 4.5 才实现权重治理与回滚。若不补护栏，DS 容易在 4.4 中顺手实现可编辑权重配置。现已明确：4.4 只消费单一稳定的 current weight version，允许 seed 或只读仓储读取，但不得提前实现权重变更、审批、回滚和月内冻结治理流程。
- [x] [VS][Remediation] “不允许只依据单一流量指标输出放量建议”如果没有实现级约束，DS 容易把 execution 指标稍好就映射成 promote。现已明确：只有在引用 formal-use allowed 的完整 snapshot，且五维中至少收入贡献、风险损耗、人工耗时三类关键证据可解释时，才允许输出 promote / retain / watch / freeze / retire 这类正式建议；否则必须落为证据不足结论。

## Tasks / Subtasks

- [x] 定义 CriticEvaluation 与权重读取契约（AC: 1, 2, 3, 4）
  - [x] 新增 CriticEvaluation、CriticDimensionScore、CriticEvidenceSummary 或等价稳定模型，至少覆盖 evaluation_no、subject_type、subject_id、window_start、window_end、weight_version_no、五维分数、total_score、recommendation、evidence_status、generated_at。
  - [x] 为评分结果显式建模 evidence_status / blocking_reason / allow_formal_recommendation 或等价字段，避免调用方自行猜测总分是否可直接使用。
  - [x] 新增当前权重版本读取契约；4.4 MVP 只允许读取单一稳定 current weight version，不在本 story 提前实现权重治理写路径。

- [x] 实现五维评分服务与建议生成规则（AC: 1, 2, 3, 4）
  - [x] 新增 CriticService 或等价统一服务，集中执行评分、证据校验、总分汇总和建议状态映射，不允许调用方在查询层拼装评分。
  - [x] 评分输入必须优先消费 4.3 已存储的 State Snapshot 与 4.2 已稳定的 Experiment 结果事实，而不是直接从 Experiment 主记录自由推断。
  - [x] 将收入贡献、资产复利、可迁移性、风险损耗、人工耗时五个维度做成确定性、可测试的规则，并输出分拆说明。
  - [x] 只有在 snapshot formal-use allowed 且关键维度证据成立时，才允许生成正式建议；否则必须输出 evidence-insufficient / data-insufficient，并阻断 promote 类建议。
  - [x] 建议状态至少稳定覆盖 promote、retain、watch、freeze、retire 或等价集合，并把映射规则固化为可测试逻辑。

- [x] 实现 CriticEvaluation 持久化与依据摘要查询（AC: 1, 2, 4）
  - [x] 在持久化层新增 CriticEvaluation 主表及必要索引，保证 evaluation_no 唯一，并支持按 subject_type、subject_id 和时间窗口查询历史评分。
  - [x] 评分写入必须与五维分数、总分、recommendation、evidence_status、weight_version_no 和 evidence_summary 保持同一事务语义。
  - [x] 提供单条明细与历史列表查询接口，保证读取路径只读，不在读取时补算评分、补写结论或重解释旧权重。
  - [x] 为 4.5 / 4.6 保留稳定只读接口，使其可以直接读取 evaluation 及依据摘要，而不是再次重算评分。

- [x] 固化 4.4 的 MVP 范围和跨 story 边界（AC: 2, 3, 4）
  - [x] 4.4 MVP 先锁定 experiment scope：subject_type=experiment，subject_id=experiment_no；对于 ceu / strategy 输入，必须返回稳定未支持语义，而不是静默回退到临时聚合。
  - [x] 4.4 只消费 current weight version，不得实现权重修改、版本审批或回滚；这些能力留给 4.5。
  - [x] 评分依据摘要必须保留 snapshot 编号、窗口、主要输入来源、link source 构成和关键证据摘要，避免 4.6 回放时只能看到最终总分。

- [x] 补充测试（AC: 1, 2, 3, 4）
  - [x] 编写五维评分单元测试，验证完整 experiment snapshot 可生成五维分拆、总分和正式建议。
  - [x] 编写依据摘要测试，验证查询结果会返回窗口、snapshot 引用、权重版本和关键输入摘要。
  - [x] 编写单一流量放量阻断测试，验证在只有单一流量信号或 snapshot formal-use blocked 时不能产出 promote 类建议。
  - [x] 编写数据不足测试，验证关键维度证据缺失时返回 evidence-insufficient / data-insufficient，而不是伪造总分。
  - [x] 编写历史查询测试，验证同一对象同一窗口可追加新的 evaluation_no 并保留历史版本。

## Dev Notes

- 4.4 是 Epic 4 从“中间事实层”走向“统一评价层”的第一步，但前提是评分必须消费已经稳定落地的事实，而不是退回到临时判断。当前仓库里最稳定的 Judge 输入不是 CEU 或 Strategy 聚合结果，而是 4.3 刚完成的 experiment-scope State Snapshot。
- 架构要求 Critic 模块承担五维评分、权重版本读取、建议状态输出和评分依据摘要；但 4.5 才负责权重治理，因此 4.4 必须保持只读权重消费，不要把评分器扩张成治理器。
- PRD 明确要求任何 critic 建议都能看到评分依据和窗口，而且禁止只根据单一流量指标做放量建议。因此 4.4 的核心不是把五个数字算出来，而是把“什么时候可以给正式建议，什么时候必须坦诚地说证据不足”做成可执行规则。
- 4.3 已经提供 formal-use gating，这正是 4.4 应直接复用的边界；如果 snapshot 已经 evidence incomplete，4.4 不应自行降级解释或放宽门槛。
- 由于 Strategy / CEU 级 snapshot 还未落地，4.4 第一版若直接支持三类对象，会迫使 DS 临时发明跨对象窗口聚合规则，和 4.3 已锁定的 experiment-first 路线冲突。因此本 story 先把对象范围收口到 experiment，是当前最小且一致的实现路径。

### Technical Requirements

- 必须把 CriticEvaluation 建模为独立领域实体，至少包含唯一编号、对象范围、时间窗口、五维分数、总分、建议状态、权重版本和依据摘要。
- 必须显式输出 evidence_status、blocking_reason、allow_formal_recommendation 或等价稳定字段，防止后续模块重新猜测评分是否可直接执行。
- 评分服务必须优先消费已保存的 State Snapshot 与 Experiment 结果事实，不得直接从 Experiment 主记录零散字段拼出评分输入。
- 4.4 MVP 的对象范围必须先锁定为 experiment scope，不在本 story 提前实现 CEU / Strategy 评分聚合。
- 4.4 只能读取当前权重版本，不得新增权重修改、审批、窗口冲突校验或回滚逻辑；这些职责属于 4.5。
- “不允许只依据单一流量指标输出放量建议”必须落实为硬规则，而不是仅在 UI 提醒；当 snapshot formal-use blocked 或关键维度证据不足时，promote / retain 这类正式建议必须被阻断。
- 评分与依据摘要查询必须保持只读，不能在读取时补算评分或用当前权重重写历史 evaluation。
- 需要定义同一对象同一窗口重复评分的稳定行为。推荐沿用 4.3 的显式追加 evaluation_no 保留历史策略，避免覆盖旧评价结果。

### Architecture Compliance

- 对齐 Critic 模块职责：执行五维评分、输出建议状态、生成评分依据摘要，并为回放中心提供比较数据。
- 对齐实体关系：CriticEvaluation 是独立实体，并引用 CriticWeightVersion；评分结果不能只是 Experiment 上的附属字段。
- 对齐 Judge 数据流：Experiment 结果 + 时间窗口数据 + CriticWeightVersion -> CriticEvaluation -> 建议状态。
- 对齐 PRD 要求：任一 critic 结果都必须能看到评分依据、时间窗口和所使用的权重版本。
- 对齐 4.3 continuity：State Snapshot 不完整时不得假定正式判断已成立，4.4 必须直接复用 formal-use gating。

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 SQL migration 机制，不引入规则引擎、ORM 或消息框架。
- 新模块建议采用与 experiment / state_snapshot 一致的 service + models + repository 组织风格。
- 时间字段继续使用 datetime 与 UTC；结构化权重与依据摘要继续沿用 sqlite + json.dumps 风格持久化。

### File Structure Requirements

- 当前仓库尚无独立 critic 模块，优先新增 src/domain/critic/ 与 src/infrastructure/persistence/critic/，而不是把评分逻辑塞回 experiment 或 state_snapshot。
- 新迁移建议使用下一个序号 0013，并为 critic evaluation 的对象窗口查询增加必要索引。
- 单元测试优先放在 tests/unit/critic/；集成测试优先放在 tests/integration/critic/。若新增测试目录，必须补 __init__.py。

### Testing Requirements

- 必须验证完整 experiment snapshot 可生成五维分拆、总分、建议状态和依据摘要。
- 必须验证评分结果会带出 snapshot 编号、窗口、权重版本和主要输入来源摘要。
- 必须验证单一流量信号或 snapshot incomplete 时不会生成 promote 类建议。
- 必须验证关键维度证据不足时会返回 evidence-insufficient / data-insufficient。
- 必须验证同一对象同一窗口重复评分会产生新的 evaluation_no 并保留历史结果。

### Previous Story Intelligence

- Story 4.1 已经把 Experiment 状态机、历史和终态语义做成稳定主骨架，4.4 不应绕开 Experiment 的窗口和历史去临时拼对象语义。
- Story 4.2 已经把 result summary、manual / adapter 来源语义和 shared attribution 摘要做成稳定事实层，4.4 应直接复用这些输入摘要而不是压缩丢失来源信息。
- Story 4.3 已锁定 State Snapshot 第一版只支持 experiment scope，formal-use completeness 为 execution / operating / risk 三类必需覆盖，market 仅作可选观察输入；4.4 必须与这条口径保持一致。
- 当前全量回归基线是 2026-04-17 的 134 项 unittest 通过；4.4 至少应保持这一基线不回退。

### Project Structure Notes

- 当前 src/domain/ 下已有 experiment、ledger、state_snapshot 等模块，但还没有 critic 模块；4.4 是引入该独立模块的合适时机。
- 当前 src/infrastructure/persistence/migrations/ 已到 0012_create_state_snapshots.sql，4.4 的最小持久化通常应接续为 0013。
- 4.4 需要为 4.5 和 4.6 提供稳定下游输入，因此 evaluation 字段命名现在就要稳定，避免后续再拆改历史表结构。

### References

- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-4-context.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-4-context.md)
- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-3-state-snapshot-generation-and-storage.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-3-state-snapshot-generation-and-storage.md)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L745)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L191)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L278)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L432)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L307)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L350)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L458)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 已在 4.3 done 后自动选择 Epic 4 的下一条 backlog story 4-4-critic-five-dimension-scoring。
- 已补齐 epic-4-context 缓存，收口 Epic 4 对 Experiment、State Snapshot、CriticEvaluation 和 CriticWeightVersion 的核心约束。
- 已完成 4.4 create-story 和 VS remediation：将第一版范围锁定为 experiment scope、权重版本限定为只读 current version、正式建议严格绑定 formal-use allowed 与多维证据成立。
- 已新增独立 critic 领域与持久化模块，落地 CriticEvaluation / CriticWeightVersion 模型、CriticService、0013 migration 与 SQLite 仓储接口。
- 五维评分规则已固定为确定性可测试逻辑；formal-use blocked、关键证据缺失或无 snapshot 时会稳定返回 evidence-insufficient / data-insufficient，并阻断正式建议。
- 已补充 critic 单元与集成测试，并修复 unittest discover 对新测试子目录的漏测问题；当前真实全量回归基线为 174 项通过。
- 已完成一次实现后复核，未发现需要额外修复的 4.4 有效 code review findings。

### Debug Log References

- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/sprint-status.yaml
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-3-state-snapshot-generation-and-storage.md
- create-story: git status --short --branch
- dev-test: python -m unittest tests.unit.critic.test_service tests.integration.critic.test_repository_and_service
- regression: python -m unittest discover -s tests -t . -p 'test_*.py'
- regression: python -m unittest
- review: get_errors critic domain/integration files

### File List

- _bmad-output/implementation-artifacts/epic-4-context.md
- _bmad-output/implementation-artifacts/4-4-critic-five-dimension-scoring.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/critic/__init__.py
- src/domain/critic/models.py
- src/domain/critic/service.py
- src/infrastructure/persistence/critic/__init__.py
- src/infrastructure/persistence/critic/repository.py
- src/infrastructure/persistence/migrations/0013_create_critic_evaluations.sql
- tests/unit/critic/__init__.py
- tests/unit/critic/test_service.py
- tests/integration/critic/__init__.py
- tests/integration/critic/test_repository_and_service.py
- tests/unit/experiment/__init__.py
- tests/integration/experiment/__init__.py
- tests/unit/state_snapshot/__init__.py
- tests/integration/state_snapshot/__init__.py

## Change Log

- 2026-04-17: 创建 Epic 4 context 缓存，提炼 Experiment、State Snapshot、Critic 和权重版本的跨 story 开发约束。
- 2026-04-17: 创建 Story 4.4 implementation artifact，并完成 VS remediation：将 MVP 评分范围锁定为 experiment scope，权重版本限定为只读 current version，正式建议绑定 snapshot formal-use gating 与多维证据成立。
- 2026-04-17: 完成 4.4 DS，实现 critic 领域模型、五维评分服务、持久化仓储和 0013 migration，并为同窗口重复评分保留历史 evaluation_no。
- 2026-04-17: 补充 critic 单元/集成测试，并补建 tests 下新增子目录的 __init__.py，修复 unittest discover 漏测；全量回归更新为 174 项通过。