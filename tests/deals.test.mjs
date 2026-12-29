/** 不渲染不可信来源；零价、未知与小数必须区分。 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { trusted, yuan } from "../web/src/deals/types.ts";
import { guests, resizeAges } from "../web/src/deals/guests.ts";
test("亲子查价显示所有入住年龄，增加孩子不猜年龄，减少人数删除对应年龄", () => {
  assert.equal(guests({adults:2, ages:[4]}), "2 位成人，1 位儿童（4 岁）");
  assert.equal(guests({adults:2}), "2 位成人");
  assert.deepEqual(resizeAges([0, 4], 3), [0, 4, -1]);
  assert.deepEqual(resizeAges([0, 4], 1), [0]);
});
test("Trip.com 原始地址", () => {
  assert.equal(trusted("https://hk.trip.com/hotels/detail?hotelid=12"), true);
  for (const raw of [
    "https://trip.com.example.org",
    "https://trip.com@evil.test",
    "javascript:alert(0)",
    "/trip.com",
  ])
    assert.equal(trusted(raw), false);
});
test("金额保留分", () => {
  assert.equal(yuan(0), "¥0");
  assert.equal(yuan(null), "价格待核实");
  assert.equal(yuan(12765), "¥127.65");
});

import { matchProfile, personalize } from "../web/src/deals/preferences.ts";
test("比价只读取已确认、未过期且符合当前城市的标签，拒绝项不能串到其它任务", () => {
  const data = {
    query: { kind: "hotel", destination: "杭州" },
    offers: [
      { id: "x", title: "甲", labels: [] },
      { id: "y", title: "乙", labels: ["NEWOPEN"] },
    ],
  };
  const base = {
    scope: "通用",
    key: "住宿",
    enabled: true,
    confirmed: true,
    text: "免费取消",
  };
  const profile = {
    enabled: true,
    entries: [
      { ...base, until: "2026-04-30" },
      { ...base, scope: "北京" },
      { ...base, confirmed: false },
      { ...base, text: "新开业、不要免费取消" },
    ],
  };
  const trip = {
    ignore: false,
    constraints: [],
    picks: [
      { task: "住宿", name: "甲", verdict: "拒绝" },
      { task: "景点", name: "乙", verdict: "拒绝" },
    ],
  };
  const match = matchProfile(data, profile, trip, "2026-05-01");
  assert.deepEqual(match, { preferences: ["new"], rejected: ["x"] });
  assert.deepEqual(
    personalize(data, match).offers.map((o) => o.id),
    ["y"],
  );
  assert.equal(data.offers.length, 2);
  assert.deepEqual(
    matchProfile(data, profile, { ...trip, ignore: true }, "2026-05-01"),
    { preferences: [], rejected: [] },
  );
});

import { dateError } from "../web/src/deals/dates.ts";
test("入住和离店当天不可相同，最多住 30 晚，跨月按自然日核算", () => {
  const now = new Date(2027, 0, 12, 23);
  const query = { kind: "hotel", start: "2027-01-13", adults: 2, destination: "杭州" };
  const check = (end) => dateError({ ...query, end }, now);
  assert.match(check("2027-01-12"), /离店日期必须晚于入住日期/);
  assert.match(check("2027-01-13"), /至少住 1 晚/);
  assert.match(check(""), /请选择离店日期/);
  assert.equal(check("2027-01-14"), "");
  assert.equal(check("2027-02-12"), "");
  assert.match(check("2027-02-13"), /30 晚/);
  assert.match(dateError({ ...query, start: "2027-01-11" }, now), /入住日期已过/);
});
test("航班最晚出发日为空时查当天，首尾均计入七日，列车不校验离店日期", () => {
  const now = new Date(2027, 0, 12);
  const query = { kind: "flight", start: "2027-01-12", adults: 1, destination: "北京" };
  const check = (end) => dateError({ ...query, end }, now);
  assert.equal(check(null), "");
  assert.equal(check("2027-01-12"), "");
  assert.match(check("2027-01-11"), /不能早于/);
  assert.equal(check("2027-01-18"), "");
  assert.match(check("2027-01-19"), /7 天/);
  assert.equal(dateError({ ...query, kind: "train" }, now), "");
});

test("备用查价来源只开放固定路径，拒绝伪造域名和跳转参数", () => {
  assert.equal(trusted("https://routeanyday.com/go/item-1?ch=python"), true);
  assert.equal(trusted("https://kyfw.12306.cn/otn/leftTicket/init"), true);
  for (const url of [
    "https://routeanyday.com.evil.test/go/item",
    "https://routeanyday.com/go/item?redirect=bad",
    "https://kyfw.12306.cn/other",
  ]) assert.equal(trusted(url), false);
});

import { hotelLinks } from "../web/src/deals/hotelLinks.ts";
test("酒店入口只关联本行门店，校验编号，不把入住条件发送到链接", () => {
  const h = {name:"合成酒店",address:"测试路1号",poi_id:"B012345678",ctrip_id:"12345",meters:230};
  const line = "合成酒店，测试路1号，约 230 米。";
  assert.deepEqual(hotelLinks([h], line).map(l => l.href), [
    "https://www.amap.com/place/B012345678", "https://hotels.ctrip.com/hotels/12345.html",
  ]);
  assert.equal(hotelLinks([h], "合成酒店，测试路2号，约 200 米。").length, 0);
  assert.equal(hotelLinks([{...h,ctrip_id:"12345?guest=4"}], line).length, 1);
  assert.equal(hotelLinks([{...h,poi_id:"../"}], line).length, 0);
  assert.equal(hotelLinks(undefined, line).length, 0);
});

import { hotelEvidenceLink } from "../web/src/deals/hotelLinks.ts";
test("H26 评价入口只使用当前回复的门店链接，不接受对话中的 URL 或无关门店", () => {
  const name = "某地假日酒店";
  const slug = "sample-hotel-detail-56171/holiday-inn";
  const line = name + " · Trip.com 住客评分 9.0/10。";
  assert.equal(hotelEvidenceLink([{name,slug}],line).href, "https://hk.trip.com/hotels/" + slug + "/?locale=zh-HK&curr=CNY");
  assert.equal(hotelEvidenceLink(undefined,line), undefined);
  assert.equal(hotelEvidenceLink([{name,slug}], "分店" + line), undefined);
  assert.equal(hotelEvidenceLink([{name,slug},{name,slug}],line), undefined);
  for (const value of ["https://example.com", "../" + slug, slug + "?a=2", slug + "/#pay", slug + "%2f"]) {
    assert.equal(hotelEvidenceLink([{name,slug:value}],line), undefined);
  }
});
