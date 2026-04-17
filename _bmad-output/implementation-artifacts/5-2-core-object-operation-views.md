# Story 5.2: 实现核心对象操作视图

Status: done

## Story

As a 运营者,
I want 在工作台中操作账本、CEU、Strategy Card 和 Experiment,
so that 前期主要经营活动可以在统一后台中完成。

## Acceptance Criteria

1. 某个已授权用户打开核心对象视图时，系统必须返回账本、CEU、Strategy Card 和 Experiment 的基础列表与详情摘要；每个对象摘要必须包含最近结果、关键状态和可跳转的关联对象引用。
2. 某个已授权用户执行创建或编辑动作时，系统必须记录操作者、时间和变更原因；对关键字段缺失、非法关联或不允许编辑的对象类型必须给出稳定阻断语义。
3. 某个用户基于旧版本提交 CEU、Strategy Card 或 Experiment 更新时，系统必须检测并发版本冲突并拒绝覆盖；响应中必须返回当前对象版本基准，要求先刷新再提交。
4. 5.2 必须复用 5.1 的导航与权限骨架，不得绕开现有 Approval / Control / Critic / Replay 约束；Ledger 在本 story 内只交付只读列表/详情，不提前实现账本编辑后台。

### Review Findings

- [x] [VS][Remediation] 当前仓库没有前端框架，5.2 若被解释成“做页面”会引入新技术栈并破坏现有分层。现已明确：5.2 继续落为后端 workbench 对象视图服务，交付统一 list/detail/create/update 契约与并发控制语义。
- [x] [VS][Remediation] Strategy 模块当前缺少通用列表接口；如果直接拼视图会迫使 workbench 绕过领域层读仓储。现已明确：5.2 需要在 strategy 领域补最小 list 能力，再由 workbench 统一编排。
- [x] [VS][Remediation] Ledger 条目本质上是事实记录，不适合作为通用可编辑对象；若强行补编辑会破坏审计一致性。现已明确：5.2 中 Ledger 只读，创建仍通过既有 intake 路径，编辑能力不在本 story 范围内。

## Tasks / Subtasks

- [x] 扩展核心对象最小列表/详情读取口（AC: 1, 4）
  - [x] 为 Strategy 补充 list_all / list_by_statuses 或等价稳定读取接口。
  - [x] 统一收口 Ledger、CEU、Strategy、Experiment 的列表与详情摘要结构，保证能返回最近结果、关键状态和关联对象引用。
  - [x] 保持详情查询只读，不把治理动作、回放聚合或档案逻辑提前塞进 5.2。

- [x] 实现 workbench 对象视图与编辑服务（AC: 1, 2, 4）
  - [x] 新增统一 workbench object view service，按 view_key 和 user_id 返回对象列表、详情和可执行动作。
  - [x] 为 CEU、Strategy、Experiment 暴露 create/update 入口，并要求写入 changed_by / reason 或等价审计字段。
  - [x] 对 Ledger 编辑、非法关联、缺失关键字段和无权限访问返回稳定拒绝语义。

- [x] 实现乐观并发控制（AC: 2, 3）
  - [x] 为 CEU、Strategy、Experiment 更新入口引入 expected_updated_at 或等价版本基准参数。
  - [x] 当提交基准落后于当前对象版本时，返回冲突结果而不是静默覆盖。
  - [x] 冲突响应必须包含当前对象版本基准，便于调用方刷新后重试。

- [x] 补充测试（AC: 1, 2, 3, 4）
  - [x] 编写核心对象列表/详情集成测试，验证摘要与关联跳转字段齐全。
  - [x] 编写 CEU、Strategy、Experiment 创建/编辑测试，验证必填字段、非法关联和审计字段写入。
  - [x] 编写并发冲突测试，验证旧版本提交被拒绝且返回当前 updated_at。
  - [x] 编写权限测试，验证 workbench 角色骨架仍然控制对象视图访问。

## Dev Notes

- 5.2 的目标不是做完整 UI，而是把 5.1 的导航入口补成真正可消费的核心对象视图服务层。当前仓库已经有 CEU、Strategy、Experiment 的成熟领域服务，以及 Ledger 的只读/入账路径；最小正确实现是由 workbench 做统一编排，而不是重写这些领域逻辑。
- 并发控制优先采用现有主对象上的 updated_at 做乐观锁，不额外引入 revision 表或全局锁。CEU、Strategy、Experiment 更新必须要求调用方提交 expected_updated_at；Ledger 不进入编辑流，因此不需要新增版本字段。
- 为了不和 5.3 重叠，本 story 只做核心对象 list/detail/create/update 与冲突语义，不提前做档案分类、阶段门槛或复杂回放组合视图。

### References

- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-5-context.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-5-context.md)
- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/5-1-workbench-navigation-and-permission-skeleton.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/5-1-workbench-navigation-and-permission-skeleton.md)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L902)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 2026-04-17: create-story，基于 Epic 5 context、Story 5.1 continuity 和现有领域服务勘探，锁定 5.2 边界为核心对象视图、编辑与乐观并发控制。
- 已新增 WorkbenchObjectViewService，统一编排 Ledger、CEU、Strategy、Experiment 的列表、详情、创建与更新入口。
- 已为 Strategy、Experiment、CEU 和 Ledger 补最小 list 读取口，避免 workbench 绕过领域服务直接拼仓储查询。
- 已通过 0016 migration 与 WorkbenchRepository 落地对象变更审计，记录 changed_by、reason、时间、冲突结果和当前版本基准。
- 已实现 expected_updated_at 乐观并发控制；对旧版本提交稳定返回 workbench-version-conflict。
- 新增 workbench 对象视图单元/集成测试；全量 unittest 回归提升到 195 项并全部通过。

### Debug Log References

- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/sprint-status.yaml
- dev-test: python -m unittest tests.unit.workbench.test_service tests.unit.workbench.test_object_service tests.integration.workbench.test_service_and_repository tests.integration.workbench.test_object_service
- regression: python -m unittest

### File List

- _bmad-output/implementation-artifacts/5-2-core-object-operation-views.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/ceu/service.py
- src/domain/experiment/service.py
- src/domain/strategy/service.py
- src/domain/workbench/__init__.py
- src/domain/workbench/models.py
- src/domain/workbench/object_service.py
- src/domain/workbench/service.py
- src/infrastructure/persistence/experiment/repository.py
- src/infrastructure/persistence/ledger/repository.py
- src/infrastructure/persistence/migrations/0016_create_workbench_object_change_audits.sql
- src/infrastructure/persistence/strategy/repository.py
- src/infrastructure/persistence/workbench/repository.py
- tests/integration/workbench/test_object_service.py
- tests/unit/workbench/test_object_service.py

## Change Log

- 2026-04-17: 创建 Story 5.2 implementation artifact，固定对象视图、编辑审计和并发冲突边界。
- 2026-04-17: 完成 5.2 DS，新增 workbench 对象视图服务、对象变更审计和 expected_updated_at 乐观并发控制。
- 2026-04-17: 补充 5.2 单元/集成测试并完成 195 项全量回归。