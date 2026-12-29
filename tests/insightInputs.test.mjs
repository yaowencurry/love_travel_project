// 检查输入边界、跨表隔离、有效草稿不被覆盖，以及影响行程顺序的关键决策。
import test from "node:test";
import assert from "node:assert/strict";
import { inspectDraft, inspectReport, noteLine } from "../web/src/insights/core.ts";
import { sampleGrid, invalidField, rowText, matchesQuery } from "../web/src/insights/worksheet.ts";
import { items as dates } from "../web/src/insights/dates.ts";
import { items as agenda } from "../web/src/insights/agenda.ts";
import { items as stays } from "../web/src/insights/stay.ts";
import { items as tickets } from "../web/src/insights/fare.ts";
import { items as routes } from "../web/src/insights/transfer.ts";
import { items as hiking } from "../web/src/insights/walk.ts";
const schedule = "项目 开始 结束 到此分钟 类型";
test("输入一半不触发发送或崩溃，闰年不用人工干预", () => {
  assert.deepEqual(inspectDraft("2028-02-29", dates), []);
  assert.ok(inspectDraft("2027-02-29", dates).some((h) => h.title === "无效公历日期"));
  for (let n = 0; n < agenda[0].sample.length; n++)
    assert.doesNotThrow(() => inspectDraft(agenda[0].sample.slice(0, n), agenda));
});
test("电子表格制表符和全角逗号可以识别，空字段不允许推测", () => {
  const source = agenda[0].sample;
  const expected = inspectDraft(source, agenda);
  assert.deepEqual(inspectDraft(source.replaceAll(" ", "\t"), agenda), expected);
  assert.deepEqual(inspectDraft(source.replaceAll(" ", "，"), agenda), expected);
  assert.deepEqual(inspectDraft(source.replace("展览", ""), agenda), []);
  assert.equal(inspectReport(source + "\n\n" + source, agenda).issues.length, 1);
});
test("倒序、跨夜或负住宿晚数只报一次，其他段落仍可核对", () => {
  for (const [items, invalid] of [
    [agenda, agenda[0].sample.replace("09:00", "21:00")],
    [stays, stays[0].sample.replace("2027-06-01", "2027-07-01")],
    [hiking, hiking[0].sample.replace("08:00", "10:50")],
    [routes, routes[0].sample.replace("08:00", "23:50")],
  ]) {
    const result = inspectReport(invalid + "\n\n2027-02-29", items.concat(dates));
    assert.equal(result.issues.length, 1);
    assert.deepEqual(
      result.hints.map((h) => h.title),
      ["无效公历日期"],
    );
  }
});
test("采用的核对行不参与下一次计算，同分者都在", () => {
  const input = agenda[5].sample;
  const before = inspectDraft(input, agenda);
  assert.match(before.find((x) => x.title === "户外避晒").note, /散步、游船/);
  assert.deepEqual(inspectDraft(input + "\n" + before.map(noteLine).join("\n"), agenda), before);
});
test("可编辑样表往返转换不丢列，关键词支持分类和字段组合", () => {
  const input = agenda[0].sample;
  const { header, data } = sampleGrid(input);
  assert.equal(rowText(header, data), input);
  assert.equal(invalidField(header, data), "");
  assert.match(invalidField(header, [["", "", "", "", ""]]), /项目/);
  assert.equal(sampleGrid("今天去杭州。"), undefined);
  assert.ok(matchesQuery("日程 项目", ["日程推演", schedule]));
});
test("去掉一段行程可以解除两个冲突，相邻时刻不当作重叠", () => {
  const same = schedule + "\n茶园 09:00 10:00 0 室外\n古桥 10:00 10:30 0 室外";
  assert.ok(!inspectDraft(same, agenda).some((x) => x.title === "日程重叠定位"));
  const middle = same + "\n散步 09:20 10:10 0 户外";
  assert.match(inspectDraft(middle, [agenda[8]])[0].note, /最多保留 2 项/);
});
test("联票组合允许两个小套票优于大套票", () => {
  const header = tickets[0].sample.split("\n")[0];
  const input = header + "\n大 115 甲、乙、丙 1 否 3\n甲乙 65 甲、乙 1 否 2\n丙 30 丙 1 是 1";
  assert.match(inspectDraft(input, [tickets[0]])[0].note, /95 元/);
});
test("满足换乘余量才能上车，恰好够用也可衔接", () => {
  const header = routes[0].sample.split("\n")[0];
  const t = header + "\n首段 甲 乙 08:00 09:00 30 20\n早班 乙 丙 09:19 10:20 40 0\n晚班 乙 丙 09:20 10:50 60 0";
  const [early] = inspectDraft(t, routes);
  assert.match(early.note, /首段→晚班/);
});

// 对资源冲突和停止条件使用反例。与示例分离，防止实现只在预设数据上通过。
import { items as ledger } from "../web/src/insights/ledger.ts";
import { items as adapt } from "../web/src/insights/adapt.ts";
import { items as brief } from "../web/src/insights/brief.ts";
function evaluateRows(rules, rows) {
  return inspectReport([rules[0].sample.split("\n")[0], ...rows].join("\n"), rules);
}
test("多人共同消费到分守恒，报销大于原价时阻止计算", () => {
  const { hints } = evaluateRows(ledger, ["水 甲 10.00 甲、乙、丙 饮品 0"]);
  assert.equal(hints[0].note, "甲承担 3.34 元；乙承担 3.33 元；丙承担 3.33 元");
  const invalid = evaluateRows(ledger, ["水 甲 10 甲、乙 饮品 12"]);
  assert.equal(invalid.issues.length, 1);
  assert.equal(invalid.hints.length, 0);
});
test("必去项不能被可选高分项目替代，无解时明确告知", () => {
  const { hints } = evaluateRows(adapt, ["玩 09:00 60 0 10:00 否 99", "车 09:15 30 0 09:45 是 1"]);
  assert.match(hints[0].note, /保留 车，合计 1 分/);
  const hard = evaluateRows(adapt, ["车 09:15 30 1 09:45 是 1"]);
  assert.match(hard.hints[0].note, /无法全部按时/);
});
test("依赖成环或负责人受阻，不能把下游事项当作已解锁", () => {
  const { hints } = evaluateRows(brief, [
    "甲 青 10 乙 待办 0",
    "乙 林 5 甲 待办 0",
    "丙 林 6 无 受阻 20",
    "丁 青 9 丙 待办 0",
  ]);
  assert.match(hints[0].note, /没有可直接启动/);
  assert.match(hints.find((h) => h.title === "阻塞传播排查").note, /影响 丁/);
  assert.match(hints.find((h) => h.title === "并行执行波次").note, /暂缓 甲、乙、丙、丁/);
});
test("交接只沿最长前置路径计时，不重复累计并行时间", () => {
  const { hints } = evaluateRows(brief, ["乙 林 8 无 待办 0", "甲 青 11 无 待办 0", "丙 海 20 甲、乙 待办 0"]);
  assert.match(hints.find((h) => h.title === "前置耗时关键路径").note, /甲→丙 31 分钟/);
});
