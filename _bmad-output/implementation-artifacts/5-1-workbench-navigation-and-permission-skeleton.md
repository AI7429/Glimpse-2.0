# Story 5.1: 实现基础 Workbench 导航与权限骨架

Status: done

## Story

As a 运营者,
I want 在一个统一后台中进入市场观察、CEU、Strategy、Experiment、Critic、审批和档案视图,
so that 我不需要在多个分散工具之间切换。

## Acceptance Criteria

1. 某个已分配角色的用户打开工作台时，系统必须返回市场观察、CEU、Strategy、Experiment、State Snapshot、Critic 回放、审批与熔断、档案与阶段等核心视图入口，并为每个入口提供基础列表 / 详情路由骨架。
2. 某个用户按不同工作台角色进入后台时，系统必须根据角色返回不同的可操作权限；未分配对应权限的用户不得执行治理动作。
3. 某个治理动作要求发起、审批和确认分离时，系统必须以独立权限语义区分治理发起者、治理审批者和治理确认者；同一用户不得在同一条治理路径中同时完成这三类关键动作。
4. 5.1 只交付导航与权限骨架，不提前实现 5.2 的对象视图页面或 5.3 的档案中心业务逻辑；但必须给后续 story 暴露稳定导航和权限检查接口。

### Review Findings

- [x] [VS][Remediation] 当前仓库没有 Web 前端或 API 框架，若把 5.1 直接解释成“做界面”会在实现时硬引入新技术栈并打乱现有分层。现已明确：5.1 第一版落为后端 workbench 模块，交付导航项、角色矩阵、用户角色分配和权限检查服务，视图 UI 留给后续 story。
- [x] [VS][Remediation] Story 3.3 已明确治理发起、治理审批、治理确认是独立 capability；5.1 若只落三角色或把审批/确认合并，会让前面的治理隔离失效。现已明确：5.1 必须稳定落五角色矩阵，显式包含只读观察者、运营者、治理发起者、治理审批者、治理确认者。
- [x] [VS][Remediation] Story 5.1 容易和 5.2 的“核心对象操作视图”重叠。现已明确：5.1 只提供 list/detail 路由骨架与权限元数据，不实现对象视图内容、编辑表单或并发冲突处理。

## Tasks / Subtasks

- [x] 定义 Workbench 角色、导航项与权限矩阵（AC: 1, 2, 3, 4）
  - [x] 新增 WorkbenchRole、WorkbenchViewKey、WorkbenchNavigationItem、WorkbenchRoleProfile 或等价稳定模型。
  - [x] 固化五角色权限矩阵，并显式对齐 GovernanceCapability 的 initiate / approve / confirm 语义。
  - [x] 为每个核心视图提供基础 list_route / detail_route 骨架和角色对应的可操作动作元数据。

- [x] 实现用户角色分配与权限检查服务（AC: 1, 2, 3, 4）
  - [x] 新增 WorkbenchRepository / WorkbenchService 或等价统一服务，支持分配用户角色、查询用户角色、列出角色矩阵和获取可见导航项。
  - [x] 提供按用户检查 view access、治理 capability 和职责分离的接口。
  - [x] 对未分配角色或缺少治理 capability 的用户，必须稳定返回拒绝语义，而不是默认放行。

- [x] 扩展持久化与初始化路径（AC: 1, 2, 3）
  - [x] 新增最小 migration 存储 user-role 分配关系，并沿用现有 migrations 轨道。
  - [x] 保证 workbench repository 初始化不会绕开现有 schema 初始化链。

- [x] 补充测试（AC: 1, 2, 3, 4）
  - [x] 编写五角色权限矩阵单元测试。
  - [x] 编写导航骨架测试，验证核心视图入口齐全且包含 list/detail route 骨架。
  - [x] 编写权限控制集成测试，验证未授权用户不能执行治理动作。
  - [x] 编写治理职责分离测试，验证同一用户不能在同一路径中兼任发起、审批、确认。

## Dev Notes

- 5.1 是 Epic 5 的基础骨架 story，目标不是做出完整后台页面，而是把“统一工作台”真正收口成稳定的后端契约。当前仓库没有 Web 前端，因此工作台第一版更适合落为导航项、角色矩阵、用户角色分配与权限检查服务。
- Story 3.3 已经把治理 capability 收口为 governance_initiate、governance_approve、governance_confirm 三个独立能力。5.1 的关键职责是把这些 capability 提升到工作台角色模型里，避免后续 5.2/5.3 视图层各自解释角色语义。
- 为了避免和 5.2 重叠，5.1 的导航只提供 list/detail route skeleton，不实现真正对象内容。这样后续 story 只需要接入既有导航和权限中间层，不需要再重复设计角色模型。

### References

- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-5-context.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-5-context.md)
- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-6-replay-center.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-6-replay-center.md)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L871)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 5.1 create-story 已基于 Epic 5 上下文与 3.3/4.x 连续性生成。
- 本 story 已锁定为后端导航与权限骨架，不提前做 UI 或 5.2 对象视图。
- 已新增独立 workbench 模块，落地导航项、五角色矩阵、用户角色分配和治理职责分离检查。
- 已通过 WorkbenchRepository 与 0015 migration 持久化 user-role 分配关系，并沿用现有 migrations 轨道。
- 已补充 workbench 单元与集成测试，覆盖导航骨架、角色矩阵、治理 capability 和职责分离。
- 全量 unittest 回归提升到 189 项并全部通过。

### Debug Log References

- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/sprint-status.yaml
- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-5-context.md
- dev-test: python -m unittest tests.unit.workbench.test_service tests.integration.workbench.test_service_and_repository
- regression: python -m unittest

### File List

- _bmad-output/implementation-artifacts/epic-5-context.md
- _bmad-output/implementation-artifacts/5-1-workbench-navigation-and-permission-skeleton.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/workbench/__init__.py
- src/domain/workbench/models.py
- src/domain/workbench/service.py
- src/infrastructure/persistence/workbench/__init__.py
- src/infrastructure/persistence/workbench/repository.py
- src/infrastructure/persistence/migrations/0015_create_workbench_user_roles.sql
- tests/unit/workbench/__init__.py
- tests/unit/workbench/test_service.py
- tests/integration/workbench/__init__.py
- tests/integration/workbench/test_service_and_repository.py

## Change Log

- 2026-04-17: 创建 Epic 5 context 与 Story 5.1 implementation artifact，固定工作台导航、五角色权限矩阵和治理职责分离边界。
- 2026-04-17: 完成 5.1 DS，实现 workbench 导航骨架、五角色权限矩阵、用户角色分配与治理职责分离检查。
- 2026-04-17: 新增 5.1 单元/集成测试并完成 189 项全量回归。