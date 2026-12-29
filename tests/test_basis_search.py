"""校验实际发给检索器的词，不依赖小红书账号。"""

from travel_agent.models import TripRequest
from travel_agent.note_queries import search_terms

trip = TripRequest(origin="上海", destination="杭州", days=2)


def test_focus():
    assert search_terms(trip, ["想查美食", "重点搜：龙井村茶园"]) == "杭州 龙井村茶园"


def test_omit():
    assert search_terms(trip, ["停车和美食，不再查停车"]) == "杭州 美食"


def test_season():
    assert search_terms(trip, ["3月去赏花"]) == "杭州 3月 赏花"


def test_area_focus():
    assert search_terms(trip, ["找美食，范围限定：湖滨商圈"]) == "杭州 湖滨商圈 美食"


def test_access():
    assert search_terms(trip, ["同行要坐轮椅"]) == "杭州 无障碍入口 电梯"


def test_last_mile():
    assert search_terms(trip, ["看完演唱会怎么回去"]) == "杭州 散场 末班车"


def test_rain():
    assert search_terms(trip, ["亲子游，找雨天备选"]) == "杭州 亲子 雨天 室内"


def test_aliases():
    assert search_terms(trip, ["遛娃和出片"]) == "杭州 亲子 拍照"


def test_reset():
    assert search_terms(trip, ["停车", "重置检索主题"]) == "杭州 旅行攻略"


def test_privacy():
    assert search_terms(trip, ["联系人13900000000，想查停车"]) == "杭州 停车"


def test_topic_after_reset():
    assert search_terms(trip, ["停车", "重置检索主题", "我要搜美食"]) == "杭州 美食"
