"""复核结构化草案，不从用户自然语言猜测约束，也不修改用户选择。"""
from __future__ import annotations

from travel_agent import review_questions as review
from travel_agent.agent_models import ModelDecision


def draft_issues(decision: ModelDecision) -> list[review.ReviewIssue]:
    """把可定位的矛盾交回已有规划循环。增量响应没有给出日程时不强迫重建。"""
    days = decision.itinerary
    numbers = [day.day for day in days]
    signatures = [(day.title, day.morning, day.afternoon, day.evening) for day in days]
    weather = decision.weather_context
    options = [item.id for item in decision.candidate_plans]
    evaluation = decision.plan_evaluation
    request = decision.extracted_request
    issues: list[review.ReviewIssue] = []
    # 整日没有活动时让模型给出下一步修正，仍受原有重试上限约束。
    if any(not any(v.strip() for v in (d.morning,d.afternoon,d.evening)) for d in days):
        issues.append(review.EMPTY_DAY)
    # 餐饮落在行程之外时让模型给出下一步修正，仍受原有重试上限约束。
    if days and any(meal.day not in numbers for meal in decision.meal_recommendations):
        issues.append(review.MEAL)
    # 多日路线倒序时让模型给出下一步修正，仍受原有重试上限约束。
    if numbers != sorted(numbers):
        issues.append(review.ORDER)
    # 两天标题与三段活动完全重复时让模型给出下一步修正，仍受原有重试上限约束。
    if len(set(signatures)) < len(days):
        issues.append(review.DUPLICATE)
    # 最低温超过最高温时让模型给出下一步修正，仍受原有重试上限约束。
    if (weather and weather.temperature_low_c is not None and weather.temperature_high_c is not None
            and weather.temperature_low_c > weather.temperature_high_c):
        issues.append(review.TEMPERATURE)
    # 推荐指向不存在的方案时让模型给出下一步修正，仍受原有重试上限约束。
    if options and evaluation and evaluation.recommended_plan_id and evaluation.recommended_plan_id not in options:
        issues.append(review.RECOMMENDATION)
    # 候选方案出现负总价时让模型给出下一步修正，仍受原有重试上限约束。
    if any(item.estimated_total_cny < 0 for item in decision.candidate_plans):
        issues.append(review.COST)
    # 多套方案共用一个标识时让模型给出下一步修正，仍受原有重试上限约束。
    if len(set(options)) < len(options):
        issues.append(review.IDENTITY)
    # 拍摄建议没有地点时让模型给出下一步修正，仍受原有重试上限约束。
    if any(not photo.spot_name.strip() for photo in decision.photo_spots):
        issues.append(review.PHOTO)
    # 出发地或目的地为空白时让模型给出下一步修正，仍受原有重试上限约束。
    if request and (not request.origin.strip() or not request.destination.strip()):
        issues.append(review.ROUTE)
    # 最终卡未解释要确认的内容时让模型给出下一步修正，仍受原有重试上限约束。
    if decision.stage == "final_confirmation" and not decision.summary.strip():
        issues.append(review.SUMMARY)
    return issues
