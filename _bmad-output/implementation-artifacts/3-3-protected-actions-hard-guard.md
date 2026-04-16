# Story 3.3: 实现禁止自动化事项的系统级硬保护

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a 治理者,
I want 系统对禁止自动化事项进行硬保护,
so that 关键治理边界不会被高风险自动化绕过。

## Acceptance Criteria

1. 动作属于修改硬边界、关闭 kill switch、删除风险账本、覆盖主策略档案或绕过审批上线高风险试验时，系统必须在统一保护层直接阻断执行，并记录禁止原因与操作者信息。
2. 具备治理权限的用户尝试执行受保护动作时，系统必须要求额外权限校验或双重确认，且不能走普通自动执行路径。
3. 某个受保护动作要求双重确认时，若发起人与确认人为同一人，系统必须拒绝确认，并要求独立治理角色完成二次确认。
4. 本 Story 必须先在后端落最小治理权限语义，至少区分治理发起、治理审批、治理确认三类独立能力；Story 5.1 再负责将其暴露到工作台角色与界面。
5. 关键保护操作必须留下可审计记录，至少包含操作者、时间、原因、目标动作、保护级别与前后状态或确认结果。

## Tasks / Subtasks

- [x] 定义 ProtectedActionRule 与最小治理权限语义（AC: 1, 2, 4）
  - [x] 在 Control 模块内定义 ProtectedActionRule 或等价规则模型，至少覆盖 action_type、protection_level、block_mode、extra_approval_required、double_confirm_required、status、updated_reason。
  - [x] 为 ProtectedActionRule 新增持久化结构或等价规则表，并提供默认受保护动作的确定性初始化/种子数据，避免 DS 阶段把规则硬编码在服务内部。
  - [x] 定义最小治理权限语义，至少覆盖 governance_initiate、governance_approve、governance_confirm 三类能力，并明确与现有运营动作权限的边界。
  - [x] 将默认受保护动作固化为确定性规则，而不是散落在调用方的条件判断中。
- [x] 实现统一硬保护检查服务（AC: 1, 2, 3）
  - [x] 在 Control 模块实现受保护动作检查入口，先执行 ProtectedActionRule 判定，再决定阻断、进入附加审批或要求双重确认。
  - [x] 对命中 block_mode=forbid 或等价语义的动作直接返回结构化阻断结果，不允许进入普通自动执行路径。
  - [x] 对需要额外审批或确认的动作输出结构化结果，明确 required_capabilities、double_confirm_required、blocking_reason 与关联审计信息。
- [x] 与现有 Approval 模块衔接额外审批和确认链路（AC: 2, 3, 5）
  - [x] 复用 Story 3.1/3.2 已建立的 ApprovalRequest 与 ApprovalService，不直接绕过审批服务写状态。
  - [x] 为受保护动作补充治理审批与治理确认的附加载荷，确保与普通风险审批路径可区分。
  - [x] 实现发起人与确认人隔离校验，拒绝同人完成双重确认。
- [x] 实现关键保护操作审计与查询基础（AC: 1, 5）
  - [x] 记录硬保护命中、额外审批要求、确认通过/拒绝等关键事件，保证后续工作台或后台视图可复用。
  - [x] 保留操作者、时间、原因、目标对象、动作类型、protection_level、确认人和结果，以及必要时的前后状态，不允许只记录模糊字符串。
  - [x] 保持读取路径只读，不在查询时隐式修复状态。
- [x] 补充测试（AC: 1, 2, 3, 4, 5）
  - [x] 编写禁止动作阻断集成测试，验证默认受保护动作会被统一硬保护层拦截。
  - [x] 编写高权限附加审批测试，验证具备治理能力的用户也不能走普通自动执行路径。
  - [x] 编写双重确认角色隔离测试，验证发起人与确认人为同一人时会被拒绝。
  - [x] 编写最小治理权限语义测试，验证 governance_initiate、governance_approve、governance_confirm 被正确区分。
  - [x] 编写关键保护审计测试，验证审计记录完整保留操作者、原因与确认结果。

## Dev Notes

- 本 Story 是 Epic 3 在 Approval 之后的第二道治理底线。目标不是做 UI，也不是把保护规则散落到各个领域服务，而是建立统一的“禁止自动化硬保护”控制层。
- 3.1 已建立风险分级与审批门禁，3.2 已建立审批历史、终态保护、上下文失效与治理裁定；3.3 必须在这些能力之上继续增加“即使有自动化也不能越过的系统级禁区”。
- 架构已经明确 ProtectedActionRule 应由 Control 模块统一维护，并在高风险状态变更、治理动作和恢复动作前执行检查。因此 3.3 不应把规则写成 ApprovalService、ExperimentService、ArchiveService 各自维护的 if/else 列表。
- 本 Story 只要求先落最小治理权限语义与后端约束，不要求同步完成工作台角色矩阵和界面呈现；这些由 Story 5.1 继续承接。
- adversarial review 已指出 3.3 的关键风险是权限语义残缺：除了治理审批者和治理确认者，还必须明确治理发起能力，否则 DS 阶段容易把双重确认写成单一“治理角色”布尔开关。

### Technical Requirements

- 必须在 Control 模块或等价统一控制层实现 ProtectedActionRule，不允许把禁止自动化规则散落在 Approval、Archive、Ledger、Experiment 等模块里。
- ProtectedActionRule 必须有可持久化的规则表或等价初始化机制，至少能承载默认受保护动作、status 和 updated_reason；不能只在服务代码里写死一组临时常量后称之为“统一规则”。
- 默认受保护动作至少覆盖：修改硬边界、关闭 kill switch、删除风险账本记录、覆盖当前主策略档案、绕过审批上线高风险试验。
- 硬保护检查结果必须结构化，至少包含 allowed、protection_level、block_mode、required_capabilities、double_confirm_required、blocking_reason 与 audit_ref 或等价字段。
- 额外治理审批与确认必须复用现有 Approval 模块能力，不得新增一条绕过 ApprovalService 的平行审批状态机。
- 双重确认必须强制角色隔离，至少校验 initiator 与 confirmer 不能为同一身份；不能只靠注释或调用约定要求人工区分。
- 最小治理权限语义必须显式建模为独立能力集合，而不是单个 is_governor 布尔字段，因为后续 Story 5.1 需要把发起、审批、确认分别挂接到工作台权限。
- 关键保护操作审计必须保留操作者、时间、原因、动作载荷、确认结果和变更前后状态或等价上下文，满足不可抵赖要求。
- 读取保护详情或审计记录的路径必须保持只读，不得在查询时隐式修改确认状态或补写规则结果。
- 由于 Experiment 与 Workbench 相关对象仍在后续故事中演进，本 Story 应继续支持通用 action_type、subject_type、subject_id 形态，避免阻塞硬保护主线。

### Architecture Compliance

- 对齐模块职责：Approval 模块负责风险分级、审批阻断与审批审计；Control 模块负责禁止自动化硬保护、熔断和回退协调，3.3 必须把统一硬保护落在 Control 侧而不是回塞到 Approval 模块。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L215]
- 对齐规则建模：禁止自动化事项建议通过 ProtectedActionRule 抽象建模，至少包含 action_type、protection_level、block_mode、extra_approval_required、double_confirm_required、status、updated_reason。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L362]
- 对齐保护架构：禁止自动化事项不应散落在各模块的 if 判断中，而应在高风险状态变更、治理动作和恢复动作前执行统一检查。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L492]
- 对齐权限分层：第一阶段至少区分只读观察、运营操作、治理审批三类权限，且关键保护动作必须受额外保护并留下不可抵赖记录。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L620]
- 对齐技术决策：ADR-08 已明确禁止自动化事项采用统一规则引擎保护，因此 3.3 的实现必须提供集中式规则执行点。[Source: _bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L728]
- 对齐产品边界：禁止自动化事项的系统级硬保护属于 8.1 第一阶段产品范围，不能延后到工作台再补语义。[Source: _bmad-output/planning-artifacts/glimpse-8.1-prd.md#L138]

### Library / Framework Requirements

- 继续沿用当前仓库既有的 Python 标准库、dataclass、sqlite3、unittest 与 migration 机制，不引入 ORM、消息总线或 Web 框架。
- 硬保护领域逻辑优先放在 src/domain/control/ 或等价控制模块目录；如需与 Approval 交互，应通过现有 approval 模块公共边界，而不是直接操作仓储表。
- 审计持久化与规则表应放在 src/infrastructure/persistence/ 下对应控制模块目录，并沿用现有 schema_migrations 链路。
- 如采用默认规则种子，初始化逻辑必须保持确定性并可在测试中复现，避免不同环境出现不同保护动作集合。
- 时间字段继续使用 datetime 与 UTC，保持与 Approval、Ledger、CEU、Strategy 实现一致。

### File Structure Requirements

- 优先新增 src/domain/control/，至少容纳 protected_actions.py、service.py、permissions.py 或等价文件，以保持硬保护语义独立于 Approval 的风险审批逻辑。
- 如需新增持久化，实现应放在 src/infrastructure/persistence/control/，迁移继续放在 src/infrastructure/persistence/migrations/。
- 与现有 Approval 模块的对接应通过 src/domain/approval/ 对外导出的服务/模型完成，避免跨模块直接写表。
- 单元测试优先放在 tests/unit/control/；集成测试优先放在 tests/integration/control/。若需要验证 Approval 联动，可增加跨模块集成测试，但不要把 3.3 测试全部塞进 approval 目录。

### Testing Requirements

- 必须验证默认受保护动作会被统一硬保护层拦截，而不是依赖调用方手动判断。
- 必须验证默认 ProtectedActionRule 种子或规则初始化结果稳定可重建，且不会因重复初始化生成不一致规则集。
- 必须验证具备治理能力的用户命中受保护动作时，仍然不能走普通自动执行路径。
- 必须验证需要双重确认的保护动作在 initiator 与 confirmer 相同时被拒绝。
- 必须验证最小治理权限语义至少能区分 governance_initiate、governance_approve、governance_confirm 三类能力。
- 必须验证关键保护操作留下完整审计记录，至少包含操作者、时间、原因、目标动作和确认结果。
- 必须验证读取保护详情或审计日志不会产生隐式写副作用。

### Previous Story Intelligence

- Story 3.1 已建立 ApprovalRequest、ApprovalAction、ApprovalGateResult 与统一 ApprovalService；3.3 如需附加治理审批，不应再造另一套审批入口。
- Story 3.2 已建立追加式审批历史、终态保护、上下文失效裁定与只读详情查询；3.3 的关键保护动作审计应延续“追加式真相源 + 读路径只读”的约束。
- Story 3.2 的 CR follow-up 已修复三类关键问题：remaining_scope 重审复用、状态与审计原子提交、治理裁定后的详情一致性。3.3 若与 Approval 联动，不能回退这些已验证行为。
- CEU 与 Strategy 模块先前已验证：派生摘要不能当真相源，治理规则必须下沉到统一服务边界执行。3.3 的硬保护规则也必须遵守这一模式。

### Project Structure Notes

- 当前仓库已经有 approval 模块，但尚未有明确的 control 模块实现；3.3 预期首次引入禁止自动化硬保护的统一控制边界。
- Workbench 角色与界面尚未落地，因此本 Story 只应先建立后端权限语义、规则模型和审计能力，不要等待 5.1 才做保护主逻辑。
- implementation_artifacts 仅用于 BMAD 跟踪；真实实现仍应落在 src/ 与 tests/。

### References

- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L470)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L88)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L215)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L362)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L492)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L620)
- [_bmad-output/planning-artifacts/glimpse-8.1-architecture.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-architecture.md#L728)
- [_bmad-output/planning-artifacts/glimpse-8.1-prd.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-prd.md#L138)
- [_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories-adversarial-review-2026-04-15-round-4.md#L13)
- [_bmad-output/implementation-artifacts/3-1-risk-classification-and-approval-request.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/3-1-risk-classification-and-approval-request.md)
- [_bmad-output/implementation-artifacts/3-2-approval-flow-and-audit.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/3-2-approval-flow-and-audit.md)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Debug Log References

- create-story: Story 3.3 context generated from sprint-status, epics, architecture, PRD, adversarial review and Stories 3.1/3.2 implementation artifacts.
- python -m unittest tests.unit.control.test_service tests.integration.control.test_repository_and_service
- python -m unittest discover -s tests -t . -p 'test_*.py'

### Completion Notes List

- 已基于 sprint-status 自动选择 Epic 3 的下一个 backlog 故事 3.3，并将其推进为 ready-for-dev。
- 已将 3.3 明确定位为 Approval 之后的系统级治理底线：先在 Control 模块落统一硬保护，而不是在各模块散落 if 判断。
- 已将默认受保护动作、额外治理审批、双重确认角色隔离与关键保护操作审计整理为可直接实现的任务分解。
- 已将最小治理权限语义细化为 governance_initiate、governance_approve、governance_confirm 三类能力，避免 DS 阶段退化成单一治理角色布尔开关。
- 已将 Story 3.1/3.2 的已验证约束纳入 3.3 上下文，包括复用 ApprovalService、保持审计追加式真相源、读路径只读以及状态与审计一致性要求。
- 已新增 Control 模块领域模型与 ProtectedActionService，建立统一硬保护检查入口，覆盖禁止动作直接阻断、治理发起能力校验、Approval 联动治理审批和双重确认隔离。
- 已新增 0008 migration、ProtectedActionRule 默认种子和 protected_action_audits 审计表，保证默认规则集可持久化、可重复初始化且可查询。
- 已补充 Control 单元与集成测试 9 项，覆盖默认规则种子稳定性、禁止动作阻断、治理审批链路、独立确认人要求与详情查询只读；完整回归现为 79 项通过，当前 Story 3.3 可推进到 done。
- 已完成 Story 3.3 CR follow-up：`confirm_action()` 现在会强校验 `approval_no` 与当前 protected action 的 request_type、action_type、subject_type、subject_id 和 protected payload 绑定关系，阻止拿别的对象审批单串用确认链路。
- 已完成 Story 3.3 CR follow-up：双重确认完成后，`evaluate_action()` 会复用匹配的 `CONFIRMED` 审计并追加 `AUTHORIZED` 审计，不再把“已确认”当作一次性返回值丢失。
- 全量回归中发现并修复了 Approval 兼容性护栏：没有显式 `APPROVED` 决策历史的 legacy approved 请求不再被时间窗口误判过期；只有真实记录过批准事件的请求才参与 expiry 判定，避免 3.3 修复破坏既有 3.1/3.2 行为。
- 已完成 Story 3.3 第二轮 CR follow-up：Strategy 成功状态迁移改为 `transition_with_history()` 原子提交，避免历史写成功但主状态更新失败时出现分叉。
- 已完成 Story 3.3 第二轮 CR follow-up：protected action 的已确认结果改为按动作绑定复用，不再错误依赖 follow-up requester 与原 initiator 相同。
- 已完成 Story 3.3 第二轮 CR follow-up：Approval 对未知 `new_risk_level` 事件改为保守失效并要求重审，不再抛出 `ValueError` 中断门禁。
- 已补充并通过第二轮 CR 回归测试：定向 40 项通过，完整回归 87 项通过，Story 3.3 可重新进入 CR。
- 已完成 Story 3.3 第三轮 CR follow-up：Approval 活动请求复用与唯一索引现在同时绑定 `request_type`，避免 `execution-gate` 与 `protected-action-governance` 在相同 subject/action/payload 下错误共用审批单。
- 已补充跨流程回归测试，验证普通执行审批与受保护动作治理审批可并存且互不复用；当前定向 41 项通过，完整回归 90 项通过。
- 已完成 Story 3.3 第四轮 CR follow-up：`confirm_action()` 现在拒绝外部伪造 initiator，要求其与 `action.requested_by` 一致，并将确认审计统一绑定到真实发起人，避免绕过双人确认约束或污染审计归属。
- 已补充 initiator 身份伪造回归测试；当前 Control 定向 18 项通过，完整回归 92 项通过。
- 已完成 Story 3.3 第五轮 CR follow-up：`confirm_action()` 现在会复用 Approval gate 的有效性校验，确认阶段不再只信任 `APPROVED` 主状态；若审批已过期或被上下文事件判定失效，会先触发失效与重审，再阻断 protected action 确认。
- 已补充过期治理审批不得完成双重确认的 unit/integration 回归测试；当前 Control 定向 20 项通过，完整回归 94 项通过。
- 已完成 Story 3.3 第六轮 CR follow-up：ApprovalService 现在在终态决策入口对 `protected-action-governance` 强制校验 `governance_approve` 能力，防止任意可调用审批服务的路径直接批准受保护动作治理审批。
- 已补充 governance approval capability 的 Approval unit/integration 回归，并同步更新 Control 集成测试中的治理审批调用；当前 Approval/Control 定向 45 项通过，完整回归 96 项通过。
- 已完成 Story 3.3 第七轮 CR follow-up：ApprovalService 现在只对 `protected-action-governance` 的 approve/reject 强制要求 `governance_approve`；cancel 则允许原始治理发起者凭 `governance_initiate` 撤回自己的请求，同时继续允许具备 `governance_approve` 的治理审批者撤回，避免把撤回错误收紧成审批权限。
- 已补充 protected-action governance cancel capability 的 Approval unit/integration 回归；当前 Approval 定向 38 项通过，完整回归 100 项通过。
- 已完成 Story 3.3 第八轮 CR follow-up：protected-action governance 审批 payload 现在显式绑定 initiator，避免不同发起人复用他人的治理审批；`evaluate_action()` 只会复用属于当前 initiator 的 `CONFIRMED` 审计，不再把双人确认降级为同 subject/payload 的通用通行证。
- 已完成 Story 3.3 第八轮 CR follow-up：ApprovalService 现在对 `protected-action-governance` 的 `resubmit` 与 `adjudicate_invalidation` 也强制执行后端能力门禁，避免直接调用审批服务旁路治理发起/治理裁定权限。
- 已补充 Approval/Control 单元与集成回归，覆盖 initiator 级治理审批隔离、confirmed 审计不跨发起人复用、governance resubmit capability 与 governance adjudication capability；当前 Approval/Control 定向 62 项通过，完整回归 104 项通过。

### File List

- _bmad-output/implementation-artifacts/3-3-protected-actions-hard-guard.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/control/__init__.py
- src/domain/control/models.py
- src/domain/control/service.py
- src/infrastructure/persistence/control/__init__.py
- src/infrastructure/persistence/control/repository.py
- src/infrastructure/persistence/approval/repository.py
- src/infrastructure/persistence/migrations/0008_create_protected_action_rules.sql
- src/infrastructure/persistence/migrations/0006_create_approval_requests.sql
- tests/unit/approval/test_service.py
- tests/integration/approval/test_repository_and_service.py
- tests/unit/control/__init__.py
- tests/unit/control/test_service.py
- tests/integration/control/__init__.py
- tests/integration/control/test_repository_and_service.py
- src/domain/approval/service.py

## Change Log

- 2026-04-16: 创建 Story 3.3 implementation artifact，整合 Epic、Architecture、PRD、adversarial review 与 Stories 3.1/3.2 实现经验，并将 sprint-status 中 3-3 更新为 ready-for-dev。
- 2026-04-16: 完成 Story 3.3 开发实现与回归验证，新增 Control 模块、ProtectedActionRule 默认规则种子、受保护动作审计日志、Approval 联动治理审批/确认链路与对应单元/集成测试；Control 定向测试 9 项通过，完整回归 79 项通过，并将故事状态推进到 done。
- 2026-04-16: 完成 Story 3.3 CR follow-up，补齐 protected action 审批绑定强校验与双重确认结果复用；随后修复 Approval legacy approved 请求的 expiry 兼容性回归，复测 Control 定向 13 项与全量回归 83 项均通过。
- 2026-04-16: 完成 Story 3.3 第二轮 CR follow-up，修复 Strategy 状态迁移非原子提交、protected action 已确认结果被 requester 绑定，以及 Approval 未知风险等级事件抛异常的问题；复测定向 40 项与全量回归 87 项均通过，可重新进入 CR。
- 2026-04-16: 完成 Story 3.3 第三轮 CR follow-up，将 Approval 活动请求复用键与唯一索引收紧到 `request_type + subject + action + payload`，修复 execution gate 与 protected action governance 误共用审批单的问题；复测定向 41 项与全量回归 90 项均通过。
- 2026-04-16: 完成 Story 3.3 第四轮 CR follow-up，收紧 protected action 双人确认中的 initiator 身份绑定，拒绝伪造 initiator 并统一用真实发起人落审计；复测 Control 定向 18 项与全量回归 92 项均通过。
- 2026-04-16: 完成 Story 3.3 第五轮 CR follow-up，将 protected action 的 confirm_action 重新接回 Approval 有效性判断，阻止使用已过期或已失效的治理审批完成确认；复测 Control 定向 20 项与全量回归 94 项均通过。
- 2026-04-16: 完成 Story 3.3 第六轮 CR follow-up，在 ApprovalService 终态决策入口强制执行 `protected-action-governance` 的 `governance_approve` 能力校验，修复治理审批权限可被旁路的问题；复测 Approval/Control 定向 45 项与全量回归 96 项均通过。
- 2026-04-16: 完成 Story 3.3 第七轮 CR follow-up，将 `protected-action-governance` 的终态能力门禁细化为“approve/reject 需要 `governance_approve`，cancel 允许原始治理发起者凭 `governance_initiate` 撤回自己的请求”，修复治理撤回被误收紧为审批权限的回归；复测 Approval 定向 38 项与全量回归 100 项均通过。
- 2026-04-16: 完成 Story 3.3 第八轮 CR follow-up，将 protected-action governance 审批 payload 绑定到 initiator、阻止 confirmed 审计跨发起人复用，并为 `resubmit`/`adjudicate_invalidation` 补上后端治理能力门禁；复测 Approval/Control 定向 62 项与全量回归 104 项均通过。