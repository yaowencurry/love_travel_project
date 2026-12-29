/** 日期题的离线扩展场景，独立于模型百题。年历参照香港天文台公历与农历对照表。
 * https://www.hko.gov.hk/tc/gts/time/calendar/pdf/files/2027.pdf
 * 页面回归入口为“旅行要求 → 日期题”，用合成会话和 2026-12-29 时钟，在 1280、390、320 宽验收。
 * CAL-UI-01 输入下方云南原话。原来打开当月英文日历，现在定位 2027 年 2 月且两端为空。
 *   核对每格农历、除夕/春节/元宵；翻至 2031 年 10 月，1 日同时显示中秋和国庆，七列不截断。
 * CAL-UI-02 手选 2/7–2/11，再点除夕、初一。应依次变成 2/5–2/9、2/6–2/10，确认前不发请求。
 *   点击确认只发送一次并带原决策 ID。若写了“先不定日期，只比较路线”，只提交文字。
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import dayjs from "dayjs";
import { lunarCell, firstOfLunarYear } from "../web/src/selectors/lunarCalendar.ts";
import { festivalHint, festivalOptions, applyFestivalDates } from "../web/src/selectors/springFestival.ts";

const cell = iso => lunarCell(dayjs(iso));
const today = "2026-12-29";
const user = content => ({role: "user", content});
const trip = user("我一个人想过年的时候，去云南玩 5 天。");

test("CAL-01 初一和除夕共用同一本日历，不假设每个腊月都有三十", () => {
  const dates = ["02-17","02-06","01-26","02-13","02-03","01-23","02-11","01-31","02-19","02-08"];
  dates.forEach((suffix, index) => {
    const iso = (2026 + index) + "-" + suffix;
    assert.equal(firstOfLunarYear(2026 + index), iso);
    assert.equal(cell(iso).festivals.join("·"), "春节");
    assert.equal(cell(iso).label, "初一");
    assert.equal(lunarCell(dayjs(iso).subtract(1, "day")).festivals.join("·"), "除夕");
  });
  assert.equal(cell("2027-02-05").label, "廿九");
  assert.equal(cell("2024-02-09").label, "三十");
  assert.equal(cell("2100-02-08").festivals.join("·"), "除夕");
});

test("CAL-02 逐日显示农历，换月、闰月和重叠节日仍可区分", () => {
  assert.equal(cell("2027-02-10").label, "初五");
  assert.equal(cell("2025-07-25").label, "闰六月");
  assert.equal(cell("2023-03-23").festivals.join("·"), ""); // 闰二月初二不重复标龙抬头。
  assert.equal(cell("2027-04-05").festivals.join("·"), "清明");
  assert.equal(cell("2027-06-09").festivals.join("·"), "端午");
  assert.equal(cell("2027-09-15").festivals.join("·"), "中秋");
  assert.equal(cell("2020-10-01").festivals.join("·"), "中秋·国庆");
  assert.equal(cell("2101-01-01"), undefined);
});

test("CAL-03 云南过年五天，除夕与初一出发均含首尾，保留手选时段", () => {
  const hint = festivalHint([trip], today);
  assert.deepEqual(hint, {first:"2027-02-06", days:5});
  const [eve, first] = festivalOptions(hint, today);
  assert.deepEqual([eve.startDate, eve.endDate], ["2027-02-05","2027-02-09"]);
  const value = {startPeriod:"afternoon", endPeriod:"morning"};
  assert.deepEqual(applyFestivalDates(value, first), {...value, startDate:"2027-02-06",endDate:"2027-02-10"});
  assert.equal(festivalHint([trip,user("改成三天")], today).days, 3);
  assert.equal(festivalHint([user("过年去云南5天")], today).days, 5);
});

test("CAL-04 不猜返程，助手示例和已过的出发日不产生候选", () => {
  const hint = festivalHint([user("春节去云南，提前 2 天买票")], today);
  assert.equal(hint.days, undefined);
  const options = festivalOptions(hint, "2027-02-06");
  assert.equal(options.length, 1);
  assert.equal(applyFestivalDates({endDate:"2027-01-01"}, options[0]).endDate, undefined);
  assert.equal(festivalHint([{...trip,role:"assistant"}], today), undefined);
  assert.equal(festivalHint([user("避开春节")], today), undefined);
  assert.equal(festivalHint([user("2026 年春节")], today), undefined);
  assert.equal(festivalHint([user("2028年春节")], today).first, "2028-01-26");
  assert.equal(festivalHint([trip], "2027-02-13").first, "2028-01-26");
});
