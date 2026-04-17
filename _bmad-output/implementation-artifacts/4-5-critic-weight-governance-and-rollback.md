# Story 4.5: 实现 Critic 权重治理与回滚

Status: done

## Story

As a 治理者,
I want 管理 Critic 权重并审计其变化,
so that 评价器本身不会变成不可追责的黑盒。

## Acceptance Criteria

1. 某次权重调整被提交时，系统必须要求填写调整日期、原因、受影响对象、调整前后数值、预计影响和复核日期，并保留完整版本历史与审批引用。
2. 某个新的权重版本准备生效时，系统必须校验其生效月份与现有版本不冲突；若窗口重叠或违反月内冻结规则，则拒绝发布。
3. 某次权重调整导致结果异常时，系统必须支持回滚到上一个已记录版本，并记录回滚原因、来源版本与新的生效版本引用，而不是覆盖历史记录。
4. 某个 CriticEvaluation 已使用历史权重版本生成后，后续权重治理或回滚不得重写既有 evaluation；4.5 只影响未来评分所读取的 current weight version。

### Review Findings

- [x] [VS][Remediation] 4.4 已把 CriticWeightVersion 落地为只读版本表，并让 CriticEvaluation 持久引用 weight_version_no。4.5 若直接原地修改旧版本，会破坏历史 evaluation 的可追溯性。现已明确：权重变更与回滚都必须追加新版本或显式切换 current 指针，不得改写已被引用的历史版本载荷。
- [x] [VS][Remediation] PRD 与架构都要求 Critic 权重“版本化并月内冻结”。若只做一个简单的 update current weight，会漏掉生效月份冲突和月度复核机制。现已明确：4.5 必须把 effective_month、review_due_at、窗口冲突校验和月内冻结作为硬规则实现。
- [x] [VS][Remediation] 现有仓库已经有 Approval / Protected Action / Rollback 等治理模式。若 4.5 再发明一套独立审批语义，会把治理边界做散。现已明确：4.5 优先复用现有 ApprovalRequest 作为权重变更审批引用，不新造第二套审批基础设施。

## Tasks / Subtasks

- [x] 扩展 Critic 权重治理领域模型与契约（AC: 1, 2, 3, 4）
  - [x] 在 critic domain 中补充权重治理所需的请求/审计模型或等价稳定结构，至少覆盖 version_no、effective_month、weight_payload、change_reason、expected_impact、review_due_at、approval_request_ref、rolled_back_from_ref。
  - [x] 显式定义权重变更与回滚的读写契约，区分 draft / approved-current / historical-only 或等价稳定状态，不允许调用方直接 update 当前版本载荷。
  - [x] 固化五维权重 payload 校验规则，至少保证维度键完整、数值非负且满足统一总量约束。

- [x] 实现权重版本治理服务（AC: 1, 2, 3, 4）
  - [x] 新增 CriticWeightGovernanceService 或等价统一服务，集中处理版本提案、冲突校验、审批落地、current 切换与回滚。
  - [x] 新版本提交时必须记录调整日期、原因、受影响对象、调整前后值、预计影响和复核日期，并返回稳定审批引用或阻断原因。
  - [x] 只有审批通过后，版本才允许成为 current；审批前不得污染 4.4 正在使用的 current weight version。
  - [x] 回滚必须恢复到上一个已记录的权重版本语义，并保留 rolled_back_from_ref / rollback_reason / approval_request_ref，而不是覆盖旧记录。

- [x] 实现生效窗口冲突校验与月内冻结（AC: 1, 2, 3）
  - [x] 同一 effective_month 只能有一个生效中的 current 权重版本；新提案若与已存在版本冲突，必须稳定拒绝。
  - [x] 第一阶段按 PRD 执行月内冻结：自然月内不得随意临时改动已生效的 current 权重版本。
  - [x] review_due_at 必须被持久化并可查询，供后续月度复核和回放使用。

- [x] 扩展持久化与只读查询接口（AC: 1, 2, 3, 4）
  - [x] 在 critic 持久化层新增权重版本创建、按 version_no 查询、历史列表、冲突检测、审批落地和回滚写入接口。
  - [x] 若需要新增迁移，必须延续现有 migration 轨道，并保留 approval_request_ref / rolled_back_from_ref 的稳定引用关系。
  - [x] 读取路径必须保持只读；不得在查询 current 版本时偷偷修正历史记录或重写旧 evaluation 绑定。

- [x] 补充测试（AC: 1, 2, 3, 4）
  - [x] 编写权重 payload 与治理校验单元测试，验证缺维度、非法总量、负值和同月冲突会被阻断。
  - [x] 编写审批落地集成测试，验证提案不会提前污染 current，审批通过后才切换为新版本。
  - [x] 编写回滚集成测试，验证异常版本可回滚并保留完整历史链，不覆盖旧版本。
  - [x] 编写历史稳定性测试，验证已有 CriticEvaluation 继续绑定旧 weight_version_no，不受后续治理写路径影响。

## Dev Notes

- 4.5 是 Epic 4 把“可评分”推进到“可治理”的关键一步。4.4 已经实现了 experiment-scope 的 CriticEvaluation 和只读 current weight version，但它刻意没有暴露任何权重修改路径；4.5 的任务就是把这条治理写路径补齐，同时不破坏 4.4 已经稳定下来的历史引用。
- PRD 和架构都把 Critic 权重治理提升为一级约束：权重必须版本化、可审计、可回滚，并按自然月冻结，而不是根据单次结果即时漂移。因此 4.5 不能只是新增一个 update weight API，而必须把 effective_month、review_due_at、审批引用和回滚链做成稳定契约。
- 现有仓库在 3.x 已有 ApprovalRequest、ProtectedAction 和 RollbackCoordinator 等治理模式。4.5 不需要重做基础治理框架，而应复用已有审批模型来挂接权重提案，避免 Critic 模块产生第二套孤立审批语义。
- 4.4 已让 CriticEvaluation 持久引用 weight_version_no，这意味着 4.5 对历史版本的任何原地修改都会污染既有评分解释。因此回滚的正确语义应是“恢复先前已记录版本作为新的 current 语义”，而不是把旧版本行直接改回去。

### Technical Requirements

- 必须沿用 CriticWeightVersion 作为稳定版本实体，并在其基础上补齐治理写路径与历史查询，不新增平行的临时配置表绕开它。
- 权重 payload 必须继续锁定五维键：revenue_contribution、asset_compounding、transferability、risk_loss、human_effort。
- 权重变更必须记录 effective_month、change_reason、expected_impact、review_due_at、approval_request_ref 和 rolled_back_from_ref 或等价稳定字段。
- 新版本在审批通过前不得成为 current；审批通过后的 current 切换必须与历史保留保持一致，不得产生多个 current 版本。
- 同一自然月窗口内必须执行冻结和冲突阻断；不得允许两个生效窗口重叠的版本并存。
- 回滚只影响未来评分读取的 current version，不得重写已经生成的 CriticEvaluation 或其 evidence_summary。

### Architecture Compliance

- 对齐 CriticWeightVersion 抽象：版本对象必须继续承载 effective_month、weight_payload、change_reason、expected_impact、review_due_at、approval_request_ref、rolled_back_from_ref。
- 对齐 Judge / Evolve 数据流：CriticEvaluation 引用权重版本；权重治理与回滚属于 Critic 自身治理面，但输出需供 Evolve 和 Replay 复用。
- 对齐 ADR-07：Critic 权重必须版本化并月内冻结，避免评价器随结果即时漂移。

### Library / Framework Requirements

- 继续沿用当前仓库的 Python 标准库、dataclass、sqlite3、SQL migration 与 unittest 机制。
- 如需审批引用，优先复用现有 approval 模块接口和持久化模式，不引入新的工作流引擎。

### File Structure Requirements

- 优先扩展 src/domain/critic/ 与 src/infrastructure/persistence/critic/，不要把 Critic 权重治理散落到 control 或 experiment 模块。
- 新迁移建议接续 0014，并与现有 schema_migrations 轨道保持一致。
- 单元测试优先放在 tests/unit/critic/；集成测试优先放在 tests/integration/critic/。

### Testing Requirements

- 必须验证权重 payload 与 effective_month 冲突规则。
- 必须验证审批前后 current version 的切换语义。
- 必须验证回滚保留完整历史链与 rollback 原因。
- 必须验证历史 CriticEvaluation 对旧 version_no 的绑定稳定性。

### Previous Story Intelligence

- Story 4.4 已稳定落地 CriticWeightVersion 的只读 current 读取与 CriticEvaluation 对 weight_version_no 的持久引用；4.5 必须保护这条历史引用语义。
- Story 4.4 将 experiment scope 锁为第一版范围；4.5 的治理目标仍然围绕 experiment-scope critic，而不是提前扩展到 ceu / strategy 级评分。
- Story 3.1~3.5 已形成审批、保护动作、回滚与冻结的治理语义；4.5 应优先复用这些模式，而不是自建平行审批体系。

### References

- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-4-context.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-4-context.md)
- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-4-critic-five-dimension-scoring.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-4-critic-five-dimension-scoring.md)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L781)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L347)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L724)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L307)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L547)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 4.5 create-story 已基于有效的 epic-4-context 与 4.4 done story 连续性生成。
- 本 story 已锁定为 Critic 权重治理与回滚，不提前扩张到 Replay Center 或多对象评分泛化。
- 已明确 4.5 的核心护栏：历史 evaluation 不得被重写、权重版本必须月内冻结、治理审批优先复用现有 approval 模块。
- 已实现 CriticWeightVersionStatus、CriticWeightChangeDraft、CriticWeightProposalResult 和 CriticWeightGovernanceService，统一承接版本提案、审批引用、current 激活与回滚提案。
- 已扩展 CriticRepository 的权重版本写入/查询接口，并新增 0014 migration，为权重版本补充 status 字段与有效月份索引。
- 已完成 4.5 单元与集成测试，覆盖 payload 校验、月内冻结、审批后激活、回滚历史链和历史 evaluation 绑定稳定性。
- 全量 unittest 回归提升到 180 项并全部通过；未发现需要额外修复的 4.5 有效 review findings。

### Debug Log References

- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/sprint-status.yaml
- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-4-context.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-4-critic-five-dimension-scoring.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md
- dev-test: python -m unittest tests.unit.critic.test_weight_governance tests.integration.critic.test_weight_governance
- regression: python -m unittest
- review: get_errors critic weight governance files

### File List

- _bmad-output/implementation-artifacts/4-5-critic-weight-governance-and-rollback.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/critic/__init__.py
- src/domain/critic/models.py
- src/domain/critic/service.py
- src/infrastructure/persistence/critic/repository.py
- src/infrastructure/persistence/migrations/0014_add_critic_weight_version_status.sql
- tests/unit/critic/test_weight_governance.py
- tests/integration/critic/test_weight_governance.py

## Change Log

- 2026-04-17: 创建 Story 4.5 implementation artifact，固定 Critic 权重治理、审批引用、月内冻结、窗口冲突校验与版本回滚的实现边界。
- 2026-04-17: 完成 4.5 DS，实现权重版本提案、审批后激活、回滚提案、历史状态跟踪和月内冻结/权重载荷校验。
- 2026-04-17: 新增 4.5 单元/集成测试并完成 180 项全量回归，确认权重治理不会污染既有 CriticEvaluation 历史绑定。