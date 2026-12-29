from pathlib import Path


FRONTEND_SOURCE_FILES = [
    "web/src/App.tsx",
    "web/src/components/ConversationStream.tsx",
    "web/src/components/DecisionCard.tsx",
    "web/src/components/ArtifactDrawer.tsx",
    "web/src/components/FinalOutputCard.tsx",
    "web/src/components/PlanBlockStream.tsx",
    "web/src/components/TravelSidebar.tsx",
    "web/src/decisionMessage.ts",
    "web/src/hooks/useAgentEvents.ts",
    "web/src/hooks/useAgentSession.ts",
    "web/src/selectors/agentSelectors.ts",
]


def frontend_sources() -> str:
    return "\n".join(Path(path).read_text(encoding="utf-8") for path in FRONTEND_SOURCE_FILES)


def test_codex_style_single_conversation_layout() -> None:
    css = Path("web/src/styles.css").read_text(encoding="utf-8")
    app = Path("web/src/App.tsx").read_text(encoding="utf-8")
    sources = frontend_sources()

    assert "codex-shell" in app
    assert "topbar-main" in app
    assert "stage-dot" in app
    assert "stage-pill" in app
    assert "artifact-button" in app
    assert "conversation-stream" in sources
    assert "artifact-drawer" in sources
    assert "work-trace-block" in sources
    assert "final-output-card" in sources
    assert "batch-decision-card" in sources
    assert "decision-item-card" in sources
    assert "decision-option-list" in sources
    assert "max-width: 840px;" in css
    assert "grid-template-columns: 280px minmax(520px, 1fr) 430px;" not in css
    assert "task-rail" not in app
    assert "delivery-panel" not in app
    assert "artifact-card-grid" not in app
    assert "ArtifactCards" not in app
    assert "disabled={!latestSnapshot}" not in app


def test_conversation_cards_are_left_aligned() -> None:
    css = Path("web/src/styles.css").read_text(encoding="utf-8")
    conversation = Path("web/src/components/ConversationStream.tsx").read_text(encoding="utf-8")

    assert "{messages.map((item) => (" in conversation
    assert "newestMessages" not in conversation
    assert "[...messages].reverse()" not in conversation
    assert ".message-row.user {\n  justify-content: flex-start;\n}" in css
    assert ".message-bubble {\n  width: min(100%, 690px);" in css
    assert ".message-row.user {\n  justify-content: flex-end;\n}" not in css
    assert "message-avatar" in conversation
    assert "CompassOutlined" in conversation
    assert "agent-avatar-mark" not in conversation
    assert "message-author" not in conversation
    assert ".message-avatar" in css


def test_process_and_final_output_have_distinct_styles() -> None:
    css = Path("web/src/styles.css").read_text(encoding="utf-8")
    app = Path("web/src/App.tsx").read_text(encoding="utf-8")
    sources = frontend_sources()

    assert ".work-trace-block" in css
    assert ".final-output-card" in css
    assert "ArtifactDrawer" in app
    assert "过程产物" in sources
    assert "最终方案" in sources
    assert "final-plan-preview" in sources
    assert "行程规划" in sources
    assert "餐饮推荐" in sources
    assert "打卡拍照" in sources
    assert "推荐报价估算" in sources
    assert "订单状态" in sources


def test_plan_blocks_stream_before_completion() -> None:
    app = Path("web/src/App.tsx").read_text(encoding="utf-8")
    stream = Path("web/src/components/PlanBlockStream.tsx").read_text(encoding="utf-8")
    event_hook = Path("web/src/hooks/useAgentEvents.ts").read_text(encoding="utf-8")
    types = Path("web/src/types.ts").read_text(encoding="utf-8")
    css = Path("web/src/styles.css").read_text(encoding="utf-8")

    assert "PlanBlockStream" in app
    assert "resultReady={agent.session?.stage === \"completed\"}" in app
    assert '"agent.block"' in types
    assert "BlockEvent" in types
    assert "export interface PlanBlock" in types
    assert "blocks?: PlanBlock[]" in types
    assert '"agent.block"' in event_hook
    assert "mergeBlockIntoSnapshots" in event_hook
    assert "mergePlanBlock" in event_hook
    assert "plan-block-stream" in stream
    assert "当前方案" in stream
    assert "最终方案" in stream
    assert "Skeleton" in stream
    assert "deriveBlocksFromSnapshot" in stream
    assert "行程规划" in stream
    assert "餐饮推荐" in stream
    assert "打卡拍照" in stream
    assert ".plan-block-list" in css
    assert ".plan-block-item" in css


def test_work_trace_card_shows_server_run_status() -> None:
    conversation = Path("web/src/components/ConversationStream.tsx").read_text(encoding="utf-8")
    selectors = Path("web/src/selectors/agentSelectors.ts").read_text(encoding="utf-8")
    session_hook = Path("web/src/hooks/useAgentSession.ts").read_text(encoding="utf-8")
    css = Path("web/src/styles.css").read_text(encoding="utf-8")

    assert "serverRunStatus" in selectors
    assert '"完成"' in selectors
    assert '"进行中"' in selectors
    assert '"出错"' in selectors
    assert 'event?.event === "agent.tool"' in selectors
    assert 'event.data.status === "running"' in selectors
    assert 'event?.event === "agent.rationale"' in selectors
    assert "server-status-tag" in conversation
    assert 'aria-label="服务端运行状态"' in conversation
    assert '"agent.completed"' in session_hook
    assert ".server-status-tag.running" in css
    assert ".server-status-tag.completed" in css
    assert ".server-status-tag.error" in css


def test_thinking_process_is_typed_and_visible_in_main_flow_and_drawer() -> None:
    conversation = Path("web/src/components/ConversationStream.tsx").read_text(encoding="utf-8")
    drawer = Path("web/src/components/ArtifactDrawer.tsx").read_text(encoding="utf-8")
    selectors = Path("web/src/selectors/agentSelectors.ts").read_text(encoding="utf-8")
    session_hook = Path("web/src/hooks/useAgentSession.ts").read_text(encoding="utf-8")
    event_hook = Path("web/src/hooks/useAgentEvents.ts").read_text(encoding="utf-8")
    types = Path("web/src/types.ts").read_text(encoding="utf-8")
    css = Path("web/src/styles.css").read_text(encoding="utf-8")

    assert '"agent.thinking"' in types
    assert "ThinkingEvent" in types
    assert "ThinkingEventData" in types
    assert '"agent.thinking"' in event_hook
    assert '"agent.thinking"' in session_hook
    assert "latestThinkingEvent" in session_hook
    assert "thinking-card" in conversation
    assert "最近思考" in conversation
    assert "thinking-inline-panel" in conversation
    assert "thinking-inline-collapsed" in conversation
    assert "thinking-inline-motion" in conversation
    assert "ThinkingProcessCard" in conversation
    assert "ThinkingProcessCard" in drawer
    assert "thinking-process-list" in drawer
    assert "toolIOSections" in conversation
    assert "查看输入输出" in conversation
    assert "收起输入输出" in conversation
    assert "thinking-tool-io" in conversation
    assert "collapsedPreview = newestTimeline.slice(0, 2)" in conversation
    assert "useEffect" not in conversation
    assert "setInlineOpen(status.key === \"running\")" not in conversation
    assert "compactTraceEvents" in conversation
    assert 'label: "思考过程"' in drawer
    assert "ThinkingTimeline" in drawer
    assert "thinkingStatus" in selectors
    assert ".thinking-card" in css
    assert ".thinking-inline-panel" in css
    assert ".thinking-inline-collapsed" in css
    assert ".thinking-process-card" in css
    assert ".thinking-process-list" in css
    assert ".thinking-inline-motion" in css
    assert ".thinking-tool-io" in css
    assert ".thinking-tool-toggle" in css
    assert "@keyframes thinking-card-enter" in css
    assert "max-height: 300px;" in css


def test_work_trace_actions_are_grouped_with_inline_expand_control() -> None:
    conversation = Path("web/src/components/ConversationStream.tsx").read_text(encoding="utf-8")
    css = Path("web/src/styles.css").read_text(encoding="utf-8")

    assert "thinking-card-header" in conversation
    assert "thinking-card-actions" in conversation
    assert "查看全部" in conversation
    assert "收起" in conversation
    assert "展开" in conversation
    assert ".thinking-card-actions" in css


def test_artifact_drawer_imports_all_components_used_by_thinking_timeline() -> None:
    drawer = Path("web/src/components/ArtifactDrawer.tsx").read_text(encoding="utf-8")

    assert "ThinkingProcessCard" in drawer
    # 只检查时间线实际依赖，不锁死预算、报价等其它面板的组件顺序。
    assert "Timeline" in drawer and "<Timeline " in drawer
    assert "percent={total ? 86" not in drawer


def test_thinking_timeline_collapses_duplicate_consecutive_steps() -> None:
    drawer = Path("web/src/components/ArtifactDrawer.tsx").read_text(encoding="utf-8")

    assert "collapseDuplicateThinkingEvents" in drawer
    assert "repeatCount" in drawer
    assert "repeatCount={item.repeatCount}" in drawer


def test_completed_session_does_not_keep_progress_as_latest_thinking() -> None:
    session_hook = Path("web/src/hooks/useAgentSession.ts").read_text(encoding="utf-8")

    assert "terminalTraceEvent" in session_hook
    assert 'terminalTraceEvent?.event === "agent.completed"' in session_hook
    assert 'terminalTraceEvent?.event === "agent.error"' in session_hook


def test_running_work_trace_card_uses_subtle_motion_cues() -> None:
    conversation = Path("web/src/components/ConversationStream.tsx").read_text(encoding="utf-8")
    css = Path("web/src/styles.css").read_text(encoding="utf-8")

    assert "work-trace-block thinking-card ${status.key}" in conversation
    assert ".work-trace-block.running::before" in css
    assert "animation: trace-sweep" in css
    assert "animation: status-breathe" in css
    assert "animation: trace-icon-pulse" in css
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_refresh_travel_visual_density_tokens() -> None:
    # 新工作台把首页输入和主视觉组合，进行中的补充输入仍随滚动可见。
    css = Path("web/src/workspace.css").read_text(encoding="utf-8")
    main = Path("web/src/main.tsx").read_text(encoding="utf-8")
    assert "fontSize: 14" in main
    assert "controlHeight: 36" in main
    assert ".landing .codex-composer {position:relative" in css
    assert ".planning .codex-composer {position:sticky" in css
    assert ".sidebar-plan-section.mobile-open" in css


def test_decision_card_has_one_primary_submit_action() -> None:
    app = Path("web/src/App.tsx").read_text(encoding="utf-8")
    decision_card = Path("web/src/components/DecisionCard.tsx").read_text(encoding="utf-8")
    decision_message = Path("web/src/decisionMessage.ts").read_text(encoding="utf-8")
    sources = frontend_sources()

    assert "确认并继续" in decision_card
    assert "submitOnEnter" in app
    assert "submitOnEnter" in decision_card
    assert 'event.key === "Enter"' in app
    assert "event.nativeEvent.isComposing" in app
    assert "event.shiftKey" in decision_card
    assert "确认当前卡片全部问题" in decision_message
    assert "下一题" in decision_card
    assert "请先选择一个选项" in decision_card
    assert "buildDecisionCardMessage(items, answers, preference)" in decision_card
    assert decision_card.count('type="primary"') == 1
    assert "onSubmit(submission)" in decision_card
    assert "findFirstUnansweredDecisionIndex" in decision_card
    assert "buildSingleDecisionMessage" not in sources
    assert "buildBatchDecisionMessage" not in sources
    assert "items.map((item)" not in decision_card
    assert "decision-nav-button" in decision_card
    assert "LeftOutlined" in decision_card
    assert "上一题" in decision_card
    assert "decision-item-list" not in sources
    assert 'onAction("confirm"' not in sources
    assert 'onAction("accept"' not in sources
    assert 'onAction("advise"' not in sources
    assert 'onAction("revise"' not in sources
    assert "采纳推荐" not in sources
    assert "要求调整" not in sources


def test_decision_options_filter_descriptive_recommendations() -> None:
    decision_message = Path("web/src/decisionMessage.ts").read_text(encoding="utf-8")

    assert "isActionableOption" in decision_message
    assert "descriptionPunctuation" in decision_message
    assert "rawOptions = item.options.length ? item.options : [item.recommended_option]" in decision_message


def test_meal_and_photo_details_live_in_artifact_drawer() -> None:
    drawer = Path("web/src/components/ArtifactDrawer.tsx").read_text(encoding="utf-8")
    types = Path("web/src/types.ts").read_text(encoding="utf-8")

    assert 'label: "餐饮"' in drawer
    assert 'label: "打卡"' in drawer
    assert "MealPreview" in drawer
    assert "PhotoSpotPreview" in drawer
    assert "meal_recommendations" in types
    assert "photo_spots" in types
    assert "xhs_examples" in types


def test_recent_three_plans_live_in_left_sidebar() -> None:
    app = Path("web/src/App.tsx").read_text(encoding="utf-8")
    api = Path("web/src/api.ts").read_text(encoding="utf-8")
    sidebar = Path("web/src/components/TravelSidebar.tsx").read_text(encoding="utf-8")
    css = Path("web/src/styles.css").read_text(encoding="utf-8")

    assert "TravelSidebar" in app
    assert "agent.recentPlans" in app
    assert "agent.loadPlan" in app
    assert "agent.newPlan" in app
    assert "activeSessionId={agent.activeSessionId}" in app
    assert "onNewPlan={handleNewPlan}" in app
    assert "fetchRecentPlans" in api
    assert "fetchPlanDetail" in api
    assert '"/api/plans/recent"' in api
    assert "`/api/plans/${sessionId}`" in api
    assert "新建行程" in sidebar
    assert "最近任务" in sidebar
    assert "plans.slice(0, 3)" in sidebar
    assert "activeSessionId === plan.id" in sidebar
    assert "travel-layout" in css
    assert "travel-sidebar" in css
    assert 'active ? "active" : ""' in sidebar
    assert ".sidebar-plan-row.active" in css
    assert "<RecentPlans" not in app


def test_plan_detail_route_survives_browser_refresh() -> None:
    session_hook = Path("web/src/hooks/useAgentSession.ts").read_text(encoding="utf-8")
    sidebar = Path("web/src/components/TravelSidebar.tsx").read_text(encoding="utf-8")

    assert "planRouteFor" in session_hook
    assert "planIdFromLocation" in session_hook
    assert "window.location.hash" in session_hook
    assert 'hashchange' in session_hook
    assert "loadPlanFromRoute" in session_hook
    assert "window.history.replaceState" in session_hook
    assert "window.history.pushState" in session_hook
    assert "onOpenPlan(plan.id)" in sidebar


def test_new_plan_clears_current_detail_and_decision_answers() -> None:
    app = Path("web/src/App.tsx").read_text(encoding="utf-8")
    session_hook = Path("web/src/hooks/useAgentSession.ts").read_text(encoding="utf-8")

    assert "newPlan" in session_hook
    assert "setSession(null)" in session_hook
    assert "setEvents([])" in session_hook
    # 新建行程与补充草稿隔离，回到旧对话时允许继续编辑。
    assert 'const advice = session ? notes.get(session.id) ?? "" : ""' in session_hook
    assert 'setInput("")' in session_hook
    assert "window.history.pushState(null, \"\", \"#/\")" in session_hook
    assert "activeSessionId" in session_hook
    assert "handleNewPlan" in app
    assert "setDecisionAnswers({})" in app
    assert "agent.newPlan()" in app
    assert "useEffect" in app
    assert "agent.session?.id" in app


def test_start_prompt_uses_example_as_placeholder_only() -> None:
    """示例只提示如何开口，不把其他人的行程预填为本次需求。"""
    app = Path("web/src/App.tsx").read_text(encoding="utf-8")
    assert 'placeholder={!session?"例如：周六两人' in app
    assert 'const entry=session?agent.advice:agent.input' in app
    assert 'disabled={!entry.trim()}' in app
    assert 'if(agent.loading||!entry.trim())return' in app
    assert '开始规划' in app


def test_time_holiday_weather_context_is_typed_and_visible() -> None:
    drawer = Path("web/src/components/ArtifactDrawer.tsx").read_text(encoding="utf-8")
    final_card = Path("web/src/components/FinalOutputCard.tsx").read_text(encoding="utf-8")
    types = Path("web/src/types.ts").read_text(encoding="utf-8")

    assert "export interface TemporalContext" in types
    assert "export interface HolidayContext" in types
    assert "export interface WeatherContext" in types
    assert "temporal_context" in types
    assert "holiday_context" in types
    assert "weather_context" in types
    assert 'label: "时间天气"' in drawer
    assert "ContextPreview" in drawer
    assert "出行环境" in final_card
    assert "住宿备选" in final_card
    assert "start_period" in types
    assert "end_period" in types
    assert "formatDateRange" in final_card


def test_date_range_decision_control_is_typed_and_serialized() -> None:
    decision_card = Path("web/src/components/DecisionCard.tsx").read_text(encoding="utf-8")
    assert 'from "./DecisionDates"' in decision_card
    decision_card += Path("web/src/components/DecisionDates.tsx").read_text(encoding="utf-8")
    decision_message = Path("web/src/decisionMessage.ts").read_text(encoding="utf-8")
    types = Path("web/src/types.ts").read_text(encoding="utf-8")
    css = Path("web/src/styles.css").read_text(encoding="utf-8")

    assert 'input_type?: "text" | "date_range"' in types
    assert 'activeItem.input_type === "date_range"' in decision_card
    assert "DateRangeDecisionControl" in decision_card
    assert "date-range-group" in decision_card
    assert "PeriodToggle" in decision_card
    assert "DatePicker" in decision_card
    assert "Radio.Group" in decision_card
    assert "dayjs" in decision_card
    assert "dateRange" in decision_card
    assert "dateRange?: DateRangeAnswer" in decision_message
    assert "showPicker" not in decision_card
    assert 'type="date"' not in decision_card
    assert "上午" in decision_card
    assert "下午" in decision_card
    assert "formatDateRangeAnswer" in decision_message
    assert ".date-range-control" in css
    assert ".date-range-group" in css
    assert ".period-toggle" in css


def test_multi_select_decision_items_are_typed_and_serialized() -> None:
    decision_card = Path("web/src/components/DecisionCard.tsx").read_text(encoding="utf-8")
    decision_message = Path("web/src/decisionMessage.ts").read_text(encoding="utf-8")
    types = Path("web/src/types.ts").read_text(encoding="utf-8")
    css = Path("web/src/styles.css").read_text(encoding="utf-8")

    assert 'selection_mode?: "single" | "multiple"' in types
    assert "selectedOptions?: string[]" in decision_message
    assert 'selection_mode === "multiple"' in decision_card
    assert "toggleSelectedOption" in decision_card
    assert 'selectedOptions.join("、")' in decision_message
    assert "custom = answer?.custom.trim()" in decision_message
    assert "decision-multi-option" in decision_card
    assert ".decision-option-list .decision-multi-option.ant-btn" in css


def test_final_output_budget_uses_recommended_estimated_quote_copy() -> None:
    final_card = Path("web/src/components/FinalOutputCard.tsx").read_text(encoding="utf-8")
    selectors = Path("web/src/selectors/agentSelectors.ts").read_text(encoding="utf-8")

    assert "推荐报价估算" in final_card
    assert "暂无已选报价" not in final_card
    assert "quotePriceLabel" in final_card
    assert "hasEstimatedQuotes" in final_card
    assert "recommendedQuoteOptions" in selectors
    assert "selected_quote_ids.length ? selected : recommended" in selectors


def test_final_output_uses_domain_knowledge_when_quotes_are_missing() -> None:
    final_card = Path("web/src/components/FinalOutputCard.tsx").read_text(encoding="utf-8")

    assert "knowledgeTips" in final_card
    assert "住宿建议" in final_card
    assert "未接入真实报价" in final_card
    assert "lodging_suggestions" in final_card


def test_frontend_logic_is_split_into_hooks_components_and_selectors() -> None:
    app = Path("web/src/App.tsx").read_text(encoding="utf-8")

    assert len(app.splitlines()) < 260
    assert Path("web/src/hooks/useAgentSession.ts").exists()
    assert Path("web/src/hooks/useAgentEvents.ts").exists()
    assert Path("web/src/components/DecisionCard.tsx").exists()
    assert Path("web/src/components/ArtifactDrawer.tsx").exists()
    assert Path("web/src/components/FinalOutputCard.tsx").exists()
    assert Path("web/src/selectors/agentSelectors.ts").exists()
    assert Path("web/src/decisionMessage.ts").exists()
    assert "new EventSource" not in app
    assert "buildSingleDecisionMessage" not in app
    assert "applyAgentEvent" not in app


def test_frontend_core_types_are_explicit() -> None:
    types = Path("web/src/types.ts").read_text(encoding="utf-8")

    assert "export type AgentEventName" in types
    assert "export type AgentEvent =" in types
    assert "Record<string, unknown>" not in types
