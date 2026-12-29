import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "项目 开始 结束 到此分钟 类型";
function parseRows(text: string, { grid, minutes }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (cells.length !== 5 || !/^\d{1,7}$/.test(cells[3])) return;
    rows.push({
      name: cells[0],
      start: minutes(cells[1]),
      end: minutes(cells[2]),
      move: +cells[3],
      kind: cells[4],
    });
  }
  return rows;
}

/** 日程推演。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "日程重叠定位",
    goal: "找出任意两段活动的重叠区间，包括长活动嵌套",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 找出任意两段活动的重叠区间，包括长活动嵌套。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const hits = rows.flatMap((x, i) =>
        rows.slice(i + 1).flatMap((y) => {
          const overlap = Math.min(x.end, y.end) - Math.max(x.start, y.start);
          return overlap > 0 ? [x.name + "与" + y.name + "重叠 " + overlap + " 分钟"] : [];
        }),
      );
      if (hits.length) return hits.slice(0, 8).join("；");
    },
  },
  {
    title: "转场挤占",
    goal: "对照前一站结束和下一站开场，找出非重叠但不够赶路的时段",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 对照前一站结束和下一站开场，找出非重叠但不够赶路的时段。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const gaps = rows.slice(1).flatMap((x, i) => {
        const t = x.start - rows[i].end;
        return t >= 0 && x.move > t ? [x.name + "还缺 " + (x.move - t) + " 分钟"] : [];
      });
      if (gaps.length) return gaps.join("；");
    },
  },
  {
    title: "顺延消冲突",
    goal: "固定各段时长和次序，顺延冲突场次并展示调整后的时间",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 固定各段时长和次序，顺延冲突场次并展示调整后的时间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      let cursor = rows[0].start;
      const plan = rows.map((x, i) => {
        const start = Math.max(x.start, cursor + (i ? x.move : 0));
        cursor = start + x.end - x.start;
        return x.name + " " + clock(start) + "–" + clock(cursor);
      });
      if (rows.every((x) => x.end > x.start)) return "若均可顺延：" + plan.join("、");
    },
  },
  {
    title: "按时结束压缩",
    goal: "保持固定开场，倒算前一项需缩短多少才能赶往下一站",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 保持固定开场，倒算前一项需缩短多少才能赶往下一站。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const cut = rows.slice(1).flatMap((x, i) => {
        const p = rows[i],
          d = p.end + x.move - x.start;
        return d > 0 ? [d >= p.end - p.start ? p.name + "需换时段" : p.name + "缩短 " + d + " 分钟"] : [];
      });
      if (cut.length) return "保留开场时间：" + cut.join("、");
    },
  },
  {
    title: "午休净空",
    goal: "扣除转场后在午间两小时内找真正可以休息的时段",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 扣除转场后在午间两小时内找真正可以休息的时段。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const slots = rows
        .slice(1)
        .map((x, i) => [Math.max(660, ...rows.slice(0, i + 1).map((y) => y.end)), Math.min(840, x.start - x.move)])
        .filter(([a, b]) => b > a);
      return "11–14 点站间空档：" + (slots.map(([a, b]) => clock(a) + "–" + clock(b)).join("、") || "未留空档");
    },
  },
  {
    title: "户外避晒",
    goal: "计算正午露天活动暴露时长，优先调整重合最长的项目",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 计算正午露天活动暴露时长，优先调整重合最长的项目。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const hits = rows
        .filter((x) => x.kind === "户外")
        .map((x) => ({ name: x.name, t: Math.min(900, x.end) - Math.max(660, x.start) }))
        .sort((a, b) => b.t - a.t);
      if (hits[0]?.t > 0)
        return (
          "11–15 点优先调整 " +
          hits
            .filter((x) => x.t === hits[0].t)
            .map((x) => x.name)
            .join("、") +
          "，重合 " +
          hits[0].t +
          " 分钟。"
        );
    },
  },
  {
    title: "有效游览占比",
    goal: "合并重叠区间，计算全天非餐饮活动实际覆盖时间",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 合并重叠区间，计算全天非餐饮活动实际覆盖时间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      let end = 0,
        total = 0;
      for (const x of rows.filter((x) => x.kind !== "吃饭").sort((a, b) => a.start - b.start)) {
        total += Math.max(0, x.end - Math.max(end, x.start));
        end = Math.max(end, x.end);
      }
      const span = Math.max(...rows.map((x) => x.end)) - Math.min(...rows.map((x) => x.start));
      if (span > 0)
        return "去重后非餐饮活动覆盖 " + total + " 分钟，占日程跨度 " + round((100 * total) / span) + "%。";
    },
  },
  {
    title: "转场性价比",
    goal: "识别路程与体验时长比例最高的项目，帮助精简路线",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 识别路程与体验时长比例最高的项目，帮助精简路线。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const best = rows
        .filter((x) => x.end > x.start)
        .sort((a, b) => b.move / (b.end - b.start) - a.move / (a.end - a.start))[0];
      if (best?.move)
        return (
          best.name +
          "每玩 60 分钟约需转场 " +
          round((best.move * 60) / (best.end - best.start)) +
          " 分钟，精简时优先复查。"
        );
    },
  },
  {
    title: "可保留最多场次",
    goal: "固定各站开场，按到站通勤分钟用动态规划选最多互不冲突的活动",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 固定各站开场，按到站通勤分钟用动态规划选最多互不冲突的活动。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const sorted = rows.filter((x) => x.end > x.start).sort((a, b) => a.end - b.end);
      const plans: string[][] = [];
      for (const x of sorted) {
        const prev =
          plans.filter((_, i) => sorted[i].end + x.move <= x.start).sort((a, b) => b.length - a.length)[0] ?? [];
        plans.push([...prev, x.name]);
      }
      const best = plans.sort((a, b) => b.length - a.length)[0];
      if (best) return "假设各站到达耗时固定，最多保留 " + best.length + " 项：" + best.join("、");
    },
  },
  {
    title: "同日碰头简表",
    goal: "按时间顺序提取伙伴可直接使用的到达时间和下一站",
    sample:
      "项目 开始 结束 到此分钟 类型\n展览 09:00 10:30 0 室内\n散步 10:40 11:40 20 户外\n午餐 12:20 13:00 10 吃饭\n游船 12:50 13:30 15 户外",
    // 按时间顺序提取伙伴可直接使用的到达时间和下一站。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      return (
        "当日碰头顺序：" +
        rows
          .sort((a, b) => a.start - b.start)
          .map((x) => clock(x.start) + " " + x.name)
          .join(" → ")
      );
    },
  },
];
