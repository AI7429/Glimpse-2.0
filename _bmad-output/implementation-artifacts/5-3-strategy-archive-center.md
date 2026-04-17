# Story 5.3: 实现策略档案中心

Status: done

## Story

As a 运营者,
I want 查看当前主策略、历史高绩效策略、冻结策略和淘汰策略,
so that 我能理解系统当前偏好与历史演化轨迹。

## Acceptance Criteria

1. 某张 Strategy Card 完成状态切换后，系统进入档案中心时必须把它归入当前主策略、历史高绩效策略、冻结策略或淘汰策略中的一个或多个稳定分类，并展示最近一次状态变化原因。
2. 某张策略被淘汰后，系统在档案中心检索时仍必须返回该策略的历史表现、淘汰原因和关联回放入口；该策略不得再出现在当前主干候选分类中。
3. 档案中心必须复用 5.1/5.2 的 workbench 导航与权限骨架，并通过只读查询聚合 Strategy、Experiment、Replay 事实层；不得引入绕过既有治理约束的编辑入口。

### Review Findings

- [x] [VS][Remediation] 5.3 很容易被误解成新增一套人工档案后台或标签管理。现已明确：MVP 以只读派生分类为主，分类直接基于 Strategy 状态机、结果证据和历史事实层，不新增人工维护流程。
- [x] [VS][Remediation] 若把档案中心直接做成 5.2 对象视图的延伸，会把创建/编辑、分类、回放聚合混在一起。现已明确：5.3 新增独立 archive service，专门负责分类、检索和 detail 聚合，保持 5.2 对象视图边界不变。
- [x] [VS][Remediation] “历史高绩效策略”如果没有稳定规则就会变成拍脑袋分类。现已明确：5.3 第一版使用显式阈值规则，只对非当前主干策略判定，要求存在完整 30 天 win_rate 和 profit_contribution，且 win_rate >= 0.55 且 profit_contribution > 0。

## Tasks / Subtasks

- [x] 定义档案分类模型与派生规则（AC: 1, 2, 3）
  - [x] 新增 StrategyArchiveCategory、档案摘要与详情模型，显式表示当前主策略、历史高绩效、冻结、淘汰四类归档语义。
  - [x] 固化分类规则：RETAIN/SCALE 进入当前主策略；FROZEN 进入冻结；RETIRED 进入淘汰；非主干且满足高绩效阈值的 FROZEN/RETIRED 可同时进入历史高绩效。
  - [x] 保证 RETIRED 策略不会重新出现在当前主干候选分类中。

- [x] 实现只读档案查询与详情聚合服务（AC: 1, 2, 3）
  - [x] 新增 workbench archive service，支持列出全部档案分类、按 query 检索和按 record_no 返回详情。
  - [x] 详情必须返回最近一次状态变化原因、最新结果证据、状态历史摘要和 replay 入口信息。
  - [x] 复用 ReplayService 的 strategy replay 能力，不复制平行回放存储。

- [x] 接入 workbench 路由骨架（AC: 3）
  - [x] 将 archive-stage 纳入 workbench 的只读对象查询边界，保证角色访问遵循既有导航/权限模型。
  - [x] 对档案中心保持只读动作集合，不暴露 create/update/transition 入口。

- [x] 补充测试（AC: 1, 2, 3）
  - [x] 编写分类单元测试，验证四类档案及历史高绩效阈值规则。
  - [x] 编写淘汰策略检索测试，验证其保留历史表现、淘汰原因和 replay 入口，同时不进入当前主策略分类。
  - [x] 编写 archive service 集成测试，验证与真实 Strategy/Experiment/Replay 数据协同工作。

## Dev Notes

- 5.3 的关键是把 Strategy 生命周期和 Replay 聚合收口为统一只读档案视图，而不是做新的编辑流。现有仓库已经有完整的 Strategy 状态机、Transition history 和 ReplayService，最小正确实现是派生分类 + detail 聚合。
- 为了避免和 5.2 重叠，档案中心不复用 create/update 路径，不写入对象变更审计表，不新增 workflow state；它只消费 Strategy、Experiment、Replay 的稳定事实层。
- 第一版高绩效分类采用明确阈值而不是分位数计算，目的是保持规则稳定、测试简单、行为可解释。后续若需要更复杂的统计门槛，再交给独立 story 调整。

### References

- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-5-context.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-5-context.md)
- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/5-2-core-object-operation-views.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/5-2-core-object-operation-views.md)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L929)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 2026-04-17: create-story，基于 Epic 5 context、Story 5.2 continuity 和 Strategy/Replay 勘探，锁定 5.3 为只读派生档案中心。
- 已新增 WorkbenchArchiveService，按 Strategy 状态和结果证据派生 current-main、historical-high-performance、frozen、retired 四类档案。
- 已新增 StrategyArchiveSummary / StrategyArchiveDetail 模型，档案 detail 现可返回最近状态变化原因、结果证据、完整 transition history 和 strategy replay。
- 已复用 ReplayService.get_strategy_replay 作为档案详情回放入口，不新增平行 archive/replay 存储。
- 已补充档案中心单元与集成测试，覆盖高绩效阈值、退役策略检索、回放挂接与 current-main 排除规则。
- 全量 unittest 回归提升到 198 项并全部通过。

### Debug Log References

- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/sprint-status.yaml
- dev-test: python -m unittest tests.unit.workbench.test_service tests.unit.workbench.test_object_service tests.unit.workbench.test_archive_service tests.integration.workbench.test_service_and_repository tests.integration.workbench.test_object_service tests.integration.workbench.test_archive_service
- regression: python -m unittest

### File List

- _bmad-output/implementation-artifacts/5-3-strategy-archive-center.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/workbench/__init__.py
- src/domain/workbench/archive_service.py
- src/domain/workbench/models.py
- tests/integration/workbench/test_archive_service.py
- tests/unit/workbench/test_archive_service.py

## Change Log

- 2026-04-17: 创建 Story 5.3 implementation artifact，固定策略档案分类、检索与 replay 挂接边界。
- 2026-04-17: 完成 5.3 DS，新增只读 archive service 与策略档案分类规则，并复用 strategy replay 作为档案详情入口。
- 2026-04-17: 补充 5.3 单元/集成测试并完成 198 项全量回归。