"""用户可读的天气文案。来源代码仍用于校验、按日匹配和预报说明。"""

import re

# 旧对话可能有 Markdown 强调、独立署名、半角或全角括号。只在助手和天气字段处理。
_PROVIDER = r"(?:\*\*)?Open[-_ ]?Meteo(?:\*\*)?"
_ATTRIBUTION = re.compile(r"[（(]\s*(?:天气|预报|数据)?(?:来源[：: ]*)?" + _PROVIDER + r"\s*[）)]", re.I)
_FORECAST = re.compile(_PROVIDER + r"[ \t]*(?:的[ \t]*)?(?:天气预报|预报|天气数据|数据)?", re.I)


def forecast_text(text: str) -> str:
    """兼容曾要求主动报来源的历史版本，保留城市、日期、温度和缺报提示。"""
    if "open" not in text.lower():
        return text
    text = _ATTRIBUTION.sub("", text)
    return _FORECAST.sub("天气预报", text).replace("根据 天气预报", "根据天气预报")
