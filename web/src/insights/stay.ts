import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域";
function parseRows(text: string, { grid, ordinal }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 8 ||
      !/^\d{1,7}$/.test(cells[3]) ||
      +cells[3] <= 0 ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[4]) ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[5])
    )
      return;
    rows.push({
      name: cells[0],
      arr: ordinal(cells[1]),
      dep: ordinal(cells[2]),
      rooms: +cells[3],
      rate: +cells[4],
      hold: +cells[5],
      cancel: ordinal(cells[6]),
      area: cells[7],
    });
  }
  return rows;
}

/** 住宿选择。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "重复订房交集",
    goal: "用半开区间找重叠的住宿日期，退房当天不占夜",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 用半开区间找重叠的住宿日期，退房当天不占夜。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const hits = rows.flatMap((x, i) =>
        rows.slice(i + 1).flatMap((y) => {
          const n = Math.min(x.dep, y.dep) - Math.max(x.arr, y.arr);
          return n > 0 ? [x.name + "和" + y.name + "重叠 " + n + " 晚"] : [];
        }),
      );
      if (hits.length) return hits.slice(0, 10).join("，") + "，请确认是否分队入住。";
    },
  },
  {
    title: "住宿接续空档",
    goal: "合并多笔订单并列出既有住宿之间的空夜日期和区间",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 合并多笔订单并列出既有住宿之间的空夜日期和区间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { iso } = tools;
      let end = 0;
      const gaps: string[] = [];
      for (const x of rows.sort((a, b) => a.arr - b.arr)) {
        if (end && x.arr > end) gaps.push(iso(end) + " 起空 " + (x.arr - end) + " 晚");
        end = Math.max(end, x.dep);
      }
      if (gaps.length) return gaps.join("，") + "，请核实夜车或另订住宿。";
    },
  },
  {
    title: "取消窗口队列",
    goal: "按最晚免费取消日整理决策队列并标记异常期限",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 按最晚免费取消日整理决策队列并标记异常期限。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { iso } = tools;
      return (
        "先核截止最早的订单：" +
        rows
          .sort((a, b) => a.cancel - b.cancel)
          .map((x) => x.name + " " + iso(x.cancel) + (x.cancel > x.arr ? " 日期晚于入住，需复核" : ""))
          .join(" → ") +
        "，以酒店当地截止时刻为准。"
      );
    },
  },
  {
    title: "房晚用量",
    goal: "区分住宿自然晚数和按房间数量计价的房晚数",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 区分住宿自然晚数和按房间数量计价的房晚数。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      if (rows.every((x) => x.dep > x.arr))
        return (
          "共 " +
          sum(rows.map((x) => x.rooms * (x.dep - x.arr))) +
          " 房晚，按每晚每间估算房费 " +
          round(sum(rows.map((x) => x.rate * x.rooms * (x.dep - x.arr)))) +
          " 元，另计税费。"
        );
    },
  },
  {
    title: "并发押金",
    goal: "假设退房当日释放，求抵达各站后冻结的最高押金及所在日期",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 假设退房当日释放，求抵达各站后冻结的最高押金及所在日期。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { iso, sum, round } = tools;
      const peak = rows
        .map((x) => ({
          at: x.arr,
          v: sum(rows.filter((y) => y.arr <= x.arr && x.arr < y.dep).map((y) => y.hold)),
        }))
        .sort((a, b) => b.v - a.v)[0];
      return "按每单押金且退房即退，" + iso(peak.at) + " 最高占用 " + round(peak.v) + " 元，实际释放可能延后。";
    },
  },
  {
    title: "分区住宿占款",
    goal: "按区域归集整段住宿成本，指出优先议价的区域",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 按区域归集整段住宿成本，指出优先议价的区域。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round, uniq } = tools;
      const totals = uniq(rows.map((x) => x.area))
        .map((k) => ({
          k,
          c: sum(rows.filter((x) => x.area === k).map((x) => x.rooms * x.rate * (x.dep - x.arr))),
        }))
        .sort((a, b) => b.c - a.c);
      if (rows.every((x) => x.dep > x.arr))
        return "按房费从高到低复查：" + totals.map((x) => x.k + " " + round(x.c) + " 元").join("、");
    },
  },
  {
    title: "同日办理清单",
    goal: "按日期把入住、退房和同日换房整合成前台办理清单",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 按日期把入住、退房和同日换房整合成前台办理清单。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { iso } = tools;
      return (
        "前台办理：" +
        [...new Set(rows.flatMap((x) => [x.arr, x.dep]))]
          .sort((a, b) => a - b)
          .map(
            (day) =>
              iso(day) +
              " " +
              [
                ...rows.filter((x) => x.dep === day).map((x) => "退" + x.name),
                ...rows.filter((x) => x.arr === day).map((x) => "住" + x.name),
              ].join("、"),
          )
          .join("；")
      );
    },
  },
  {
    title: "频繁换区提醒",
    goal: "识别相邻住区反复跳转并提示行李处理",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 识别相邻住区反复跳转并提示行李处理。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const zones = rows
        .sort((a, b) => a.arr - b.arr)
        .map((x) => x.area)
        .filter((x, i, a) => a[i - 1] !== x);
      if (uniq(zones).length < zones.length)
        return zones.join("→") + " 有重复住区，若同队出行请比较连住寄存与搬行李成本。";
    },
  },
  {
    title: "订单改期依赖",
    goal: "判断某笔住宿开始前下一站是否已过免费取消期",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 判断某笔住宿开始前下一站是否已过免费取消期。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const ordered = rows.sort((a, b) => a.arr - b.arr);
      const early = ordered
        .slice(1)
        .flatMap((x, i) =>
          x.cancel < ordered[i].dep ? [x.name + "需在" + ordered[i].name + "退房前确认是否取消"] : [],
        );
      if (early.length) return early.join("；");
    },
  },
  {
    title: "提前离店节省",
    goal: "按统一减掉末晚估算可省金额并排除只有一晚的房源",
    sample:
      "住宿 入住 离店 房间 每晚每间 押金 免费取消至 区域\n湖畔 2027-06-01 2027-06-04 2 300 500 2027-05-30 西区\n老街 2027-06-03 2027-06-05 1 540 400 2027-06-02 东区\n城南 2027-06-06 2027-06-07 1 600 0 2027-06-04 西区",
    // 按统一减掉末晚估算可省金额并排除只有一晚的房源。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const candidates = rows.filter((x) => x.dep - x.arr > 1).sort((a, b) => b.rooms * b.rate - a.rooms * a.rate);
      if (candidates.length)
        return (
          "假设可免费改短一晚：" +
          candidates.map((x) => x.name + "可少 " + round(x.rooms * x.rate) + " 元").join("、") +
          "，请核退改条件。"
        );
    },
  },
];
