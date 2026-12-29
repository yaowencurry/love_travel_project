import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "班次 起站 终站 发车 到达 票价 换乘预留";
function parseRows(text: string, { grid, minutes }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (cells.length !== 7 || !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[5]) || !/^\d{1,7}$/.test(cells[6])) return;
    rows.push({
      name: cells[0],
      from: cells[1],
      to: cells[2],
      start: minutes(cells[3]),
      end: minutes(cells[4]),
      price: +cells[5],
      buffer: +cells[6],
    });
  }
  return rows;
}

/** 联程安排。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "最早到达联程",
    goal: "首行起点到末行终点，允许多次换乘并遵守每班抵达后预留",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 首行起点到末行终点，允许多次换乘并遵守每班抵达后预留。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const origin = rows[0].from,
        dest = rows[rows.length - 1].to;
      const paths = new Map<string, { at: number; via: string[] }>();
      paths.set(origin, { at: 0, via: [] });
      for (const x of rows.filter((x) => x.end > x.start).sort((a, b) => a.start - b.start)) {
        const prev = paths.get(x.from);
        if (!prev || prev.at > x.start) continue;
        const at = x.end + (x.to === dest ? 0 : x.buffer);
        if ((paths.get(x.to)?.at ?? Infinity) > at) paths.set(x.to, { at, via: [...prev.via, x.name] });
      }
      const path = paths.get(dest);
      return path
        ? "同日最早 " + path.via.join("→") + "，" + clock(path.at) + " 到达。"
        : "按预留时间当天无法联通。";
    },
  },
  {
    title: "误乘陷阱",
    goal: "识别看似接得上但未留足中转时间的具体班次",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 识别看似接得上但未留足中转时间的具体班次。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const traps = rows.flatMap((x) =>
        rows
          .filter((y) => x.to === y.from && y.start >= x.end && y.start < x.end + x.buffer)
          .map((y) => x.name + " 接 " + y.name + " 差 " + (x.end + x.buffer - y.start) + " 分钟"),
      );
      if (traps.length) return traps.slice(0, 6).join("；");
    },
  },
  {
    title: "迟到改签候选",
    goal: "按首段晚点十五分钟筛选中转站仍可衔接的下一班",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 按首段晚点十五分钟筛选中转站仍可衔接的下一班。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const first = rows[0];
      const next = rows
        .filter((x) => x.from === first.to && x.start >= first.end + first.buffer + 15)
        .sort((a, b) => a.start - b.start)[0];
      return (
        first.name +
        " 晚点 15 分钟后" +
        (next ? "可考虑 " + next.name + " 前往" + next.to : "无可衔接班次，请核改签。")
      );
    },
  },
  {
    title: "直达时间溢价",
    goal: "计算一次换乘相对于最快直达多花的票款与提前时间",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 计算一次换乘相对于最快直达多花的票款与提前时间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const from = rows[0].from,
        to = rows[rows.length - 1].to;
      const direct = rows.filter((x) => x.from === from && x.to === to).sort((a, b) => a.end - b.end)[0];
      const via = rows
        .filter((x) => x.from === from)
        .flatMap((x) =>
          rows
            .filter((y) => y.from === x.to && y.to === to && y.start >= x.end + x.buffer)
            .map((y) => ({ time: y.end, cost: x.price + y.price })),
        )
        .sort((a, b) => a.time - b.time)[0];
      if (direct && via && via.time < direct.end)
        return (
          "与最快直达比，中转提前 " +
          (direct.end - via.time) +
          " 分钟，" +
          (via.cost > direct.price ? "多花 " : "节省 ") +
          round(Math.abs(via.cost - direct.price)) +
          " 元。"
        );
    },
  },
  {
    title: "最后可出发班次",
    goal: "反向遍历当天车次，计算各起站仍可到达指定终点的末班选择",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 反向遍历当天车次，计算各起站仍可到达指定终点的末班选择。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const end = rows[rows.length - 1].to;
      const latest = new Map<string, number>([[end, 1440]]);
      for (const x of rows.filter((x) => x.start < x.end).sort((a, b) => b.start - a.start)) {
        if (
          x.end + (x.to === end ? 0 : x.buffer) <= (latest.get(x.to) ?? -1) &&
          x.start > (latest.get(x.from) ?? -1)
        )
          latest.set(x.from, x.start);
      }
      if (latest.size > 1)
        return (
          "前往" +
          end +
          "：" +
          [...latest]
            .slice(1)
            .map(([k, v]) => k + "最晚 " + clock(v))
            .join("、")
        );
    },
  },
  {
    title: "中转站候车表",
    goal: "汇总各站首段抵达后的可选班次及扣除换乘后的净等待",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 汇总各站首段抵达后的可选班次及扣除换乘后的净等待。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const times = rows.flatMap((x) =>
        rows
          .filter((y) => y.from === x.to && y.start >= x.end + x.buffer)
          .map((y) => x.to + " " + x.name + " 转 " + y.name + " 净等 " + (y.start - x.end - x.buffer) + " 分钟"),
      );
      if (times.length) return times.slice(0, 10).join("；");
    },
  },
  {
    title: "断线备用直达",
    goal: "移除全部中间站，仅保留可直接到终点的备用班次",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 移除全部中间站，仅保留可直接到终点的备用班次。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const dest = rows[rows.length - 1].to;
      const backup = rows.filter((x) => x.to === dest && x.from === rows[0].from);
      if (backup.length)
        return "如不走中转站，备用直达 " + backup.map((x) => x.name + " " + clock(x.start) + " 发车").join("、");
    },
  },
  {
    title: "沿途缺返程站点",
    goal: "根据单向班次图检查到站后缺少任何离开班次的地点",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 根据单向班次图检查到站后缺少任何离开班次的地点。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const terminals = uniq(rows.map((x) => x.to)).filter((k) => !rows.some((x) => x.from === k));
      if (terminals.length) return terminals.join("、") + "没有离站班次，如需往返请另补回程。";
    },
  },
  {
    title: "同线班次间隔",
    goal: "检查同一上下车站的最大班次间隔与候车风险",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 检查同一上下车站的最大班次间隔与候车风险。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const pairs = rows
        .sort((a, b) => a.start - b.start)
        .flatMap((x, i) => {
          const prev = rows
            .slice(0, i)
            .reverse()
            .find((y) => y.from === x.from && y.to === x.to);
          return prev ? [{ x, gap: x.start - prev.start }] : [];
        })
        .sort((a, b) => b.gap - a.gap);
      if (pairs.length) {
        const { x, gap } = pairs[0];
        return "已列班次最长空档：" + x.from + "至" + x.to + "间隔 " + gap + " 分钟。";
      }
    },
  },
  {
    title: "长途座位优先级",
    goal: "定位连续在车上时间最长的一段以优先考虑座位升级",
    sample:
      "班次 起站 终站 发车 到达 票价 换乘预留\nG1 上海 杭州 08:00 09:00 80 20\nK2 杭州 宁波 09:10 10:00 45 10\nD3 杭州 宁波 09:30 10:30 60 10\nK4 上海 宁波 07:00 11:00 100 0",
    // 定位连续在车上时间最长的一段以优先考虑座位升级。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const long = rows.filter((x) => x.end > x.start).sort((a, b) => b.end - b.start - (a.end - a.start))[0];
      if (long) return long.name + " 连续乘坐 " + (long.end - long.start) + " 分钟，可优先核座位和餐食。";
    },
  },
];
