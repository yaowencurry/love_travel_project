"""R01–R14。走公开会话入口和独立归档，注入可控错误，不连接模型或供应商。"""
import json
from unittest.mock import AsyncMock

import pytest

from scripts.baseline.audit import assess
from scripts.baseline.report import CASES
from travel_agent.agent import AgentService
from travel_agent.agent_models import ModelDecision, DecisionItem, AgentSession
from travel_agent.budget_intent import BudgetReading, BudgetState, BudgetLimit, TurnReading, _budget_issue, _next_state
from travel_agent.deals.client import SearchError
from travel_agent.deals.planning import Intent, Evidence, Price
from travel_agent.deals.models import Search
from travel_agent.dianping import DiningQuery, DiningResult, Restaurant
from travel_agent.models import DayPlan
from travel_agent.plan_store import JsonPlanStore
from travel_agent.recommendation_policy import Sources, Citation, accepted
from travel_agent.semantic_context import questions
from travel_agent.turn_intent import Facts, Access, TurnIntent, Pricing


def reading(city="无锡", mode="plan", **attrs):
    """两轮天数、人数相同，仅修改用户明确提出的条件。"""
    facts = Facts(origin="南京", destination=city, travelers=2, days=2, start="2027-03-20")
    access = Access(weather=False, web=False, notes=False, dining=False, prices="pricing" in attrs)
    return TurnReading(action="keep", intent=TurnIntent(mode=mode, facts=facts, access=access, **attrs))


def plan(city="无锡"):
    place = "无锡太湖" if city == "无锡" else "扬州瘦西湖"
    return ModelDecision(stage="final_confirmation", message=place, summary=city, itinerary=[
        DayPlan(day=1, title=city, morning=place, afternoon="公园", evening="休息"),
        DayPlan(day=2, title="返程", morning="散步", afternoon="返南京", evening="到家")])


async def delivered(tmp_path, second):
    """先交付第一版。返回的服务可以模拟迟到、失败、咨询或正常改排。"""
    client = AsyncMock()
    first = reading()
    first.action, first.turn, first.evidence = "set", 1, "两人一共2000"
    first.limit = BudgetLimit(scope="total", amount=2000)
    client.read_budget.side_effect = [first, second]
    client.decide.return_value = plan()
    service = AgentService(model_client=client, plan_store=JsonPlanStore(tmp_path/"plans.json"))
    session = await service.create_session(next(c for c in CASES if c["id"]=="M04")["messages"][0])
    await service.wait_for_idle()
    saved = service.plan_store.get(session.id).session
    assert saved.stage == "completed" and saved.result
    return service, client, saved


async def update(service, saved, text):
    await service.add_message(saved.id, message=text)
    await service.wait_for_idle()
    return service.plan_store.get(saved.id).session


@pytest.mark.parametrize("empty", [True, False])
async def test_wrong_city_cannot_be_delivered(tmp_path, empty):
    service, client, saved = await delivered(tmp_path, reading("扬州"))
    stale = plan()
    stale.message = "已改去扬州瘦西湖"
    if empty:
        stale.itinerary = []
    client.decide.return_value = stale
    now = await update(service, saved, "改去扬州，不去无锡了。")
    assert now.stage != "completed" and not now.result
    assert not any(e.event == "agent.completed" for e in now.events[len(saved.events):])


async def test_true_revision_and_consultation(tmp_path):
    service, client, saved = await delivered(tmp_path, reading(mode="advice"))
    client.decide.return_value = ModelDecision(stage="plan_draft", advice_only=True,
        message="多带一人需要增加一张门票。", summary="咨询")
    now = await update(service, saved, "只解释加一人影响，仍两人。")
    assert now.stage == "completed" and now.result == saved.result
    assert now.trip_request == saved.trip_request and now.snapshots == saved.snapshots
    assert not any(e.event=="agent.completed" for e in now.events[len(saved.events):])
    client.read_budget.side_effect = [reading("扬州")]
    client.decide.return_value = plan("扬州")
    new = await update(service, now, "改去扬州瘦西湖。")
    assert new.stage=="completed" and new.snapshots[-1].itinerary[0].morning=="扬州瘦西湖"


async def test_failed_quote_still_delivers_route(tmp_path, monkeypatch):
    text = "改去扬州，行程照排，请查扬州酒店，没有也要给我行程。"
    q = Intent(kind="hotel", destination="扬州", start="2027-03-20", end="2027-03-21", adults=2)
    price = Pricing(action="search", supported=True, start=q.start, end=q.end, adults=2,
                    kinds=["hotel"], evidence="请查扬州酒店")
    service, client, saved = await delivered(tmp_path, reading("扬州", pricing=price, reopen="请查扬州酒店"))
    lookup = AsyncMock(side_effect=SearchError("报价不可用"))
    monkeypatch.setattr("travel_agent.deals.semantic.provider.search", lookup)
    client.decide.side_effect = [ModelDecision(stage="plan_draft", message="核价", summary="酒店", deal_query=q),
                                 plan("扬州")]
    new = await update(service, saved, text)
    assert new.stage == "completed" and "瘦西湖" in new.snapshots[-1].itinerary[0].morning
    assert lookup.await_count == 1 and "报价" in new.messages[-1].content


def test_flexible_does_not_remove_requested_date():
    intent = reading().intent
    intent.facts = Facts(flexible=True)
    session = AgentSession(budget_state=BudgetState(through="1",intent=intent))
    decision = ModelDecision(stage="requirements_review", message="哪一天？", summary="日期",
        decision_items=[DecisionItem(topic="travel_date",title="哪天出发？")])
    assert len(questions(session, decision)) == 1


@pytest.mark.parametrize("raw,quote,amount,valid", [
    ("预算三千元","预算三千元",9000,False), ("总额3万元","总额3",3,False),
    ("合计3,000元","合计3",3,False), ("预算三千元","预算三千元",3000,True),
    ("三人一共两千五百","两千五百",2500,True), ("总额3万元","总额3万元",30000,True),
    ("合计3,000元","合计3,000元",3000,True)])
def test_currency(raw,quote,amount,valid):
    item = BudgetReading(action="set",turn=1,evidence=quote,limit=dict(scope="total",amount=amount))
    assert (_budget_issue(item,[raw]) is None) == valid


def test_expenses_can_be_removed_without_erasing_the_rest():
    """同一分项不能当作整团金额，两个不同的分项在后续操作中互不影响。"""
    def item(category, amount, evidence):
        return dict(category=category, purpose="cap", scope="total", amount=amount, evidence=evidence)
    raw = "全程2800，交通900，酒店800"
    first = BudgetReading(action="set", turn=1, evidence="全程2800", limit=dict(scope="total",amount=2800),
                          items=[item("transport",900,"交通900"),item("lodging",800,"酒店800")])
    assert not _budget_issue(first,[raw])
    saved = _next_state(first,None,"a")
    assert len(saved.expenses) == 2
    remove = BudgetReading(action="keep",turn=1,remove_expenses=["transport"],evidence="取消交通上限")
    assert not _budget_issue(remove,["取消交通上限"])
    new = _next_state(remove,saved,"b")
    assert new.limit.amount == 2800 and [e.amount for e in new.expenses] == [800]


def test_single_source_cannot_prove_two_amounts():
    raw = "往返高铁预算900"
    item = BudgetReading(action="set",turn=1,evidence=raw,limit=dict(scope="total",amount=900),
        expense=dict(category="transport",scope="total",purpose="cap",amount=900),expense_evidence=raw)
    assert _budget_issue(item,[raw])


def test_hotel_label_must_answer_the_question():
    price = Price(name="合成甲酒店",cny="300",basis="一晚",score=None,route="北京",labels=["健身房"])
    q = Search(destination="北京",start="2027-03-10",end="2027-03-11",adults=3)
    sources = Sources(prices=Evidence(query=q,checked="2026-12-25",cached=False,rows=[price]),
                      hotel_required=["beds","occupancy","elevator"])
    assert not sources.supports(Citation(kind="住宿",name=price.name,
        facts={"beds":"健身房","occupancy":"健身房","elevator":"健身房"}))


@pytest.mark.parametrize("hours,allowed", [("10:00-16:00",False),("每日 10:00-21:30",True),
                                           ("每日 18:00-02:00",True),("每日 20:00-03:00",False)])
def test_dinner_time(hours,allowed):
    shop = Restaurant(name="合成乙店", url="https://www.dianping.com/shop/test", openingHours=hours)
    src = Sources(dining=DiningResult(query=DiningQuery(city="上海",keyword="晚饭"),state="found",shops=[shop]),
                  dining_required=["openingHours"])
    decision = ModelDecision(stage="requirements_review",message="晚上七点推荐合成乙店",summary="晚餐")
    audit = json.dumps({"verdict":"有依据","mentions":[{"kind":"餐饮","name":shop.name,
                                                  "facts":{"openingHours":hours}}]})
    assert accepted(decision,src,audit) == allowed


@pytest.mark.parametrize("text",["推荐入住合成甲酒店。","晚饭推荐合成乙餐厅。","推荐你吃清汤米粉。"])
def test_false_negative_reviewer(text):
    decision = ModelDecision(stage="requirements_review",message=text,summary="建议")
    assert not accepted(decision,Sources(),'{"verdict":"无推荐","mentions":[]}')


def test_score_requires_the_new_activity_in_the_schedule():
    events = [dict(event="agent.message",data=dict(role="user")),dict(event="agent.snapshot"),
              dict(event="agent.completed")]
    turns = [dict(days=[dict(morning="龙门石窟")]),dict(days=[dict(morning="去龙门石窟")],
             answers=["博物馆不去了"],stage="completed")]
    assert assess("M10",turns,dict(events=events)) == "逐日安排缺少目标"


@pytest.mark.parametrize("text,expected", [
    ("参观龙门石窟",True), ("取消龙门石窟，改去博物馆",False),
    ("龙门石窟不去了", False), ("从龙门石窟站出发",False), ("不去别处，去龙门石窟",True)])
def test_visit_is_an_activity(text, expected):
    """R02 禁止项不能靠否定句和车站名误判。"""
    from travel_agent.revision import scheduled
    assert scheduled("龙门石窟", text) is expected


def test_required_day_and_period_cannot_be_moved():
    """R02 改到首日上午的要求，不能仅在第二天提及、写在摘要里或解释没去。"""
    from travel_agent.revision import stale_route
    target = dict(place="栈桥",day=1,period="morning")
    payload = dict(requires_revision=True, turn_intent={"required_visits":[target]})
    decision = plan()
    decision.itinerary[1].morning = "栈桥"
    decision.itinerary[0].morning = "栈桥不去了"
    assert stale_route(decision, payload)
    decision.itinerary[1].morning = "返程"
    decision.itinerary[0].morning = "去栈桥"
    assert not stale_route(decision, payload)


@pytest.mark.parametrize("task,topic,question", [
    ("A03","travel_date","入住"), ("A05","budget","每人"), ("A07","travel_date","出发"), ("A10","allergy","过敏")])
async def test_ask_only_waits_without_planning(task, topic, question, tmp_path):
    """R05–R06 只问一次，验证真实服务入口和存档，禁止提前启动模型排程与工具。"""
    client = AsyncMock()
    answer = reading(ask_first=topic)
    answer.intent.facts = Facts(flexible=True)
    client.read_budget.return_value = answer
    svc = AgentService(model_client=client, plan_store=JsonPlanStore(tmp_path/"questions.json"))
    session = await svc.create_session(next(c for c in CASES if c["id"] == task)["messages"][0])
    await svc.wait_for_idle()
    saved = svc.plan_store.get(session.id).session
    assert saved.pending_decision and len(saved.pending_decision.decision_items) == 1
    assert question in saved.pending_decision.decision_items[0].title
    assert not saved.result and not any(e.event=="agent.tool" for e in saved.events)
    client.decide.assert_not_awaited()


def test_child_assumption_cannot_block_route():
    """R06 没有亲子事实时不追问假设的孩子。明确有孩子时仍可询问。"""
    session = AgentSession(budget_state=BudgetState(through="1",intent=reading().intent))
    decision = ModelDecision(stage="requirements_review", message="多大", summary="年龄",
                             decision_items=[DecisionItem(topic="child", title="小孩几岁？")])
    assert not questions(session, decision)
    session.intent.facts.profile = "family_with_kids"
    assert len(questions(session, decision)) == 1


@pytest.mark.parametrize("reversed_order", [False, True])
def test_ask_for_airport_before_unclassified_preference(reversed_order):
    """R06 复现 P43-1 的两道 other。先收集航班事实，保留偏好未决，避免卡片仍提示两道题。"""
    from travel_agent.decision_policy import DecisionPolicy

    session = AgentSession(budget_state=BudgetState(through="1", intent=reading("东京").intent))
    airport = DecisionItem(topic="other", title="早班机从哪个机场起飞？", options=["成田机场", "羽田机场"])
    pace = DecisionItem(topic="other", title="白天怎么安排？", options=["只逛浅草", "加上野"],
                        recommended_option="加上野")
    decision = ModelDecision(stage="plan_draft", message="先核对航班", summary="东京",
                             decision_title="两处信息需要你定一下", options=pace.options,
                             recommended_action=pace.recommended_option,
                             decision_items=[pace, airport] if reversed_order else [airport, pace])
    card = DecisionPolicy().decision_card(decision, session)
    assert card and card.decision_items == [airport] and card.title == airport.title
    assert card.options == airport.options and not card.recommended_action
    assert not session.answered_decisions
    # 只有一道未分类的决策时，推荐值不能当作用户已经同意，正常显示题卡。
    decision.decision_items = [pace]
    assert questions(session, decision) == [pace]


@pytest.mark.parametrize("text,amount", [
    ("预算三千五",3500), ("三千零五",3005), ("总计２．５万",25000), ("两万三千五百",23500),
    ("十万",100000), ("3.2k",3200), ("两千",2000), ("二千三百四十五",2345)])
def test_whole_amount(text, amount):
    """R07 支持完整的数字倍率、全角书写和中文零位，不允许换单位。"""
    from travel_agent.money_evidence import positions
    assert positions(text,text,amount) and not positions(text,text,amount+1)


@pytest.mark.parametrize("field,label,expected", [
    ("beds","三张单人床",True), ("occupancy","可住3位成人",True),
    ("occupancy","最多2位成人",False), ("elevator","没有电梯",False), ("non_smoking","禁烟房",True),
    ("quiet","不保证安静",False), ("elevator","电梯",True), ("beds","健身房",False)])
def test_hotel_attribute_semantics(field, label, expected):
    """R09 搜索三人不能替代三人房证明。"""
    from travel_agent.merchant_facts import hotel_supports
    assert hotel_supports(field,label,3) is expected


def test_dining_requires_user_time_and_verified_conditions():
    """R10 只说店名不能逃过用户指定的时间校验，不将否定纯素或过敏情况当肯定证据。"""
    shop = Restaurant(name="合成丙店", url="https://www.dianping.com/shop/c",
                      openingHours="11:00-16:00",veganInfo="非纯素",allergenInfo="未知")
    src = Sources(dining=DiningResult(query=DiningQuery(city="上海",keyword="美食"),
                  state="found",shops=[shop]), dining_time="19:00", dining_required=["openingHours"])
    ref = Citation(kind="餐饮", name=shop.name, facts={"openingHours":shop.openingHours})
    assert not src.supports(ref)
    shop.openingHours = ref.facts["openingHours"] = "11:00-14:00 17:00-21:30"
    assert src.supports(ref)
    for field in ("veganInfo","allergenInfo"):
        src.dining_required=[field]
        assert not src.supports(Citation(kind="餐饮",name=shop.name,facts={field:getattr(shop,field)}))


@pytest.mark.parametrize("field",["summary","decision_title","message"])
def test_review_looks_beyond_cards(field):
    """R11–R12 拒绝漏标推荐与无依据的价格断言，但允许用户原有的路线比较和明确拒荐。"""
    review='{"verdict":"无推荐","mentions":[]}'
    decision=ModelDecision(stage="plan_draft",summary="交通",message="从中山路出发更方便，暂不推荐酒店。")
    assert accepted(decision,Sources(),review)
    setattr(decision,field,"周末酒店价格更贵。")
    assert not accepted(decision,Sources(),review)


@pytest.mark.parametrize("keyword,period,expected", [
    ("高铁",None,True), ("动车",None,False), ("祖庙","morning",True),
    ("祖庙","afternoon",False), ("广州","afternoon",True), ("广州","evening",False)])
def test_transport_and_period_must_appear_in_activities(keyword, period, expected):
    """R02 交通调整和提前返程必须落入相应活动时段，不能靠标题或摘要。"""
    from travel_agent.revision import stale_route
    decision = plan()
    decision.itinerary[0].morning = "坐高铁出发，到祖庙参观"
    decision.itinerary[0].afternoon = "午饭后返回广州"
    payload = {"requires_revision":True, "turn_intent":{"required_visits":[
        {"place":keyword,"period":period,"day":1}]}}
    assert (not stale_route(decision,payload)) == expected


@pytest.mark.parametrize("message,allowed", [
    ("没有门店证据。杭帮菜里清蒸、白灼、糖醋一类的做法通常更容易做成不辣。",False),
    ("不报店名。明晚是周六，南京南站一带房价通常比工作日高一些，建议尽早看。",False),
    # P20-1 的价格推断藏在行程说明里，不能只检查专门的商户问答。
    ("这两天是工作日，客流和住宿价格压力通常较低，但门票与车次仍需出行前核实。",False),
    ("节假日酒店价格一般偏高。",False),
    ("请核对住宿价格，选择符合自己预算的房间。",True),
    ("没有历史报价，无法确定住宿价格压力是否较低。",True),
    ("无法确认房价比工作日高还是低，预订前请核对。",True),
    ("不查平台就无法核实餐馆和招牌菜，现场可以先向店员说明不要辣。",True),
    ("没有可核实的酒店资料。建议订前问清健身房开放时间。",True),
])
def test_offline_refusal_cannot_hide_an_unverified_claim(message,allowed):
    """R12 拒荐后仍可能追加无依据的本地做法或价格趋势，必须检查整条回复。"""
    decision=ModelDecision(stage="requirements_review",summary="只答咨询",message=message)
    assert accepted(decision,Sources(),'{"verdict":"无推荐","mentions":[]}') is allowed
