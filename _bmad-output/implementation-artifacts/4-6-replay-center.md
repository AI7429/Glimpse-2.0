# Story 4.6: 实现回放中心

Status: done

## Story

As a 运营者,
I want 按 Strategy Card、Experiment 和时间窗口回放历史决策链路,
so that 我可以验证系统的判断是否真的成立。

## Acceptance Criteria

1. 某个 Experiment 或 Strategy Card 被回放时，系统必须返回按时间排序的历史链路，至少覆盖状态变化、结果链接、State Snapshot、Critic 结论和最终状态说明。
2. 某次回放涉及数据不完整、证据不足、manual / adapter 来源差异或共享归因时，系统必须把这些语义标记和解释一并返回，而不是把结果渲染成普通成立结论。
3. 某个时间窗口被用于比较多个对象时，系统必须返回该窗口内各对象的 snapshot / critic 摘要、建议状态或阻断原因，并支持定位 promote / retain / watch / freeze / retire 的依据。
4. 某个回放结果被导出或供外部消费时，如果消费方不支持语义字段透传，系统必须把输出标记为 semantic-degraded 或不可信，而不是伪装成完整可审计结果。

### Review Findings

- [x] [VS][Remediation] 4.4 与 4.5 当前稳定支持的 Critic 评分范围仍是 experiment scope，因此 4.6 不能假设已有 ceu / strategy 级 CriticEvaluation。现已明确：Strategy 回放第一版通过聚合其关联 Experiment 的时间线来实现，而不是虚构 strategy-scope critic 表。
- [x] [VS][Remediation] 现有仓库已经有 Experiment history、Strategy history、Snapshot、CriticEvaluation、Approval detail 和 Protected Action audit 等历史事实层。若 4.6 再新增一套平行时间线表，会把真实事件复制成第二份来源。现已明确：4.6 MVP 先采用只读聚合服务直接拼装回放链，不新增重复审计表。
- [x] [VS][Remediation] PRD 明确要求语义标记在 API、导出和外部消费层透传，且不支持语义字段时必须降级。现已明确：4.6 不只返回 timeline events，还要返回 semantic markers、trust state 和 export degradation 结果。

## Tasks / Subtasks

- [x] 定义 Replay 领域模型与语义标记契约（AC: 1, 2, 3, 4）
  - [x] 新增 ReplayDetail、ReplayEvent、ReplayComparisonRow、ReplayExportResult 或等价稳定模型，至少覆盖 subject、timeline、semantic markers、trust state 和导出降级结果。
  - [x] 明确回放语义标记集合，至少覆盖 manual-source、adapter-source、shared-attribution、snapshot-incomplete、formal-use-blocked、evidence-insufficient。

- [x] 实现 Experiment / Strategy 回放聚合服务（AC: 1, 2, 3, 4）
  - [x] 新增 ReplayService 或等价统一服务，复用已有 Experiment / Strategy / Snapshot / Critic 历史读取接口拼装按时间排序的回放链。
  - [x] Experiment 回放必须纳入状态变更、结果链接、Snapshot 和 Critic 评价。
  - [x] Strategy 回放第一版必须纳入 strategy 自身状态变化和其关联 experiments 的关键事件，不提前发明 strategy-scope critic 表。

- [x] 扩展最小查询入口以支持比较视图（AC: 1, 3）
  - [x] 补齐按 strategy_card_ref 和时间窗口聚合 experiment 的最小读取接口。
  - [x] 提供按窗口比较多个 experiment 的 replay comparison 结果，包含 critic 建议、阻断原因和关键依据摘要。

- [x] 实现导出 / 外部消费降级语义（AC: 2, 4）
  - [x] 提供 replay export 结果，在语义字段可透传时保留完整 markers。
  - [x] 当外部消费方不支持语义字段时，必须返回 semantic-degraded / untrusted 标记，而不是把结果伪装成完整审计输出。

- [x] 补充测试（AC: 1, 2, 3, 4）
  - [x] 编写 experiment replay 集成测试，验证 timeline 顺序和 manual / adapter / evidence 标记。
  - [x] 编写 strategy replay 集成测试，验证 strategy 与关联 experiments 的历史可合并回放。
  - [x] 编写窗口比较测试，验证多 experiment 比较输出 critic 摘要与依据。
  - [x] 编写 export degradation 测试，验证不支持语义透传时结果被标记为降级输出。

## Dev Notes

- 4.6 不是再造一套历史事实层，而是把前面 stories 已经落地的历史读取能力汇总成统一回放视图。当前仓库已经具备 Experiment transition history、Strategy transition history、State Snapshot、CriticEvaluation、Approval detail 和 Protected Action audit；第一版 replay center 的最小实现路径就是只读聚合这些事实，而不是额外物化重复时间线表。
- 4.4 和 4.5 仍然把 Critic 的正式评分范围锁定在 experiment scope，因此 4.6 的 Strategy 回放不应该虚构 strategy-scope CriticEvaluation。更稳妥的实现是：把 strategy 自身状态变化与其关联 experiments 的 snapshot / critic 关键事件拼装到同一条时间线中。
- PRD 对 replay 的关键要求不只是“看时间线”，而是“语义不能丢”。manual / adapter 来源差异、shared attribution、snapshot formal-use gating、critic evidence insufficiency 都必须在回放结果和导出结果里显式透传；如果外部消费方不支持这些字段，系统必须直接说输出已降级。

### Technical Requirements

- 优先新增 src/domain/replay/ 作为只读聚合模块，不把 replay 逻辑散落到 experiment / critic / state_snapshot 内部。
- 4.6 MVP 不新增重复时间线表；回放结果优先由现有历史查询接口动态拼装。
- Strategy 回放依赖其关联 experiments 的历史链路，因此需要最小的 experiment 聚合读取接口。
- 回放 trust state 至少区分 audit-ready、qualified 和 semantic-degraded 或等价稳定语义。

### References

- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-4-context.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-4-context.md)
- [/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-5-critic-weight-governance-and-rollback.md](/workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-5-critic-weight-governance-and-rollback.md)
- [/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md](/workspace/Glimpse-2.0/_bmad-output/planning-artifacts/glimpse-8.1-epics-and-stories.md#L816)

## Dev Agent Record

### Agent Model Used

GPT-5.4

### Completion Notes List

- 4.6 create-story 已基于有效的 epic-4-context 与 4.5 done story 连续性生成。
- 本 story 已锁定为只读聚合式 replay center，不新增平行审计表。
- 已新增独立 replay 领域模块，落地 ReplayDetail / ReplayEvent / ReplayComparisonRow / ReplayExportResult 与 ReplayService。
- 已扩展 experiment 的最小聚合读取接口，支持按 strategy_card_ref 与时间窗口收集 experiments，为 Strategy 回放和窗口比较提供输入。
- replay service 已支持 experiment timeline、strategy timeline、窗口比较和 semantic-degraded 导出。
- 已补充 replay 单元与集成测试；全量 unittest 回归提升到 184 项并全部通过。

### Debug Log References

- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/sprint-status.yaml
- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/epic-4-context.md
- create-story: /workspace/Glimpse-2.0/_bmad-output/implementation-artifacts/4-5-critic-weight-governance-and-rollback.md
- dev-test: python -m unittest tests.unit.replay.test_service tests.integration.replay.test_service
- regression: python -m unittest

### File List

- _bmad-output/implementation-artifacts/4-6-replay-center.md
- _bmad-output/implementation-artifacts/sprint-status.yaml
- src/domain/experiment/service.py
- src/domain/replay/__init__.py
- src/domain/replay/models.py
- src/domain/replay/service.py
- src/infrastructure/persistence/experiment/repository.py
- tests/unit/replay/__init__.py
- tests/unit/replay/test_service.py
- tests/integration/replay/__init__.py
- tests/integration/replay/test_service.py

## Change Log

- 2026-04-17: 创建 Story 4.6 implementation artifact，固定 replay center 的只读聚合、语义透传和导出降级边界。
- 2026-04-17: 完成 4.6 DS，实现 experiment / strategy 回放聚合、窗口比较和 semantic-degraded 导出，并为 experiment 增加最小聚合查询接口。
- 2026-04-17: 新增 replay 单元/集成测试并完成 184 项全量回归。