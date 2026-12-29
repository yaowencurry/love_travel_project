import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "路标 累计公里 海拔米 时间 饮水毫升 路面";
function parseRows(text: string, { grid, minutes }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 6 ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[1]) ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[2]) ||
      !/^\d{1,7}$/.test(cells[4])
    )
      return;
    rows.push({
      name: cells[0],
      km: +cells[1],
      h: +cells[2],
      t: minutes(cells[3]),
      water: +cells[4],
      surface: cells[5],
    });
  }
  return rows;
}

/** 徒步节奏。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "轨迹倒退校验",
    goal: "检查累计距离和时间是否能组成同日轨迹",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 检查累计距离和时间是否能组成同日轨迹。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const bad = rows.slice(1).filter((x, i) => x.km < rows[i].km || x.t <= rows[i].t);
      return bad.length
        ? "需核对 " + bad.map((x) => x.name).join("、") + " 的累计里程或时间。"
        : "里程与时间均递增或同地停留，可按同日轨迹复核。";
    },
  },
  {
    title: "下撤落差",
    goal: "累计下坡高度和最大连续单段下降，帮助准备护膝休息",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 累计下坡高度和最大连续单段下降，帮助准备护膝休息。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const drops = rows
        .slice(1)
        .map((x, i) => ({ name: x.name, h: Math.max(0, rows[i].h - x.h) }))
        .sort((a, b) => b.h - a.h);
      if (drops[0]?.h)
        return (
          "累计下降 " +
          round(sum(drops.map((x) => x.h))) +
          " 米，最大单段下行到" +
          drops[0].name +
          "，落差 " +
          round(drops[0].h) +
          " 米。"
        );
    },
  },
  {
    title: "到顶进度",
    goal: "根据实测最高路标统计到顶累计时长及其后剩余路程",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 根据实测最高路标统计到顶累计时长及其后剩余路程。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const top = rows.reduce((a, b) => (b.h > a.h ? b : a));
      return (
        "记录中到" +
        top.name +
        "用时 " +
        (top.t - rows[0].t) +
        " 分钟，随后仍有 " +
        round(rows[rows.length - 1].km - top.km) +
        " 公里。"
      );
    },
  },
  {
    title: "分路面里程",
    goal: "按到站路面归集木道、碎石等路面长度供选鞋参考",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 按到站路面归集木道、碎石等路面长度供选鞋参考。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round, uniq } = tools;
      return (
        "按终点标注的路面计算上一段：" +
        uniq(rows.slice(1).map((x) => x.surface))
          .map(
            (k) =>
              k +
              " " +
              round(sum(rows.slice(1).map((x, i) => (x.surface === k ? x.km - rows[i].km : 0)))) +
              " 公里",
          )
          .join("、")
      );
    },
  },
  {
    title: "垂直上升速度",
    goal: "在爬坡段按耗时估算垂直爬升速度，比较不同路段",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 在爬坡段按耗时估算垂直爬升速度，比较不同路段。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const speeds = rows
        .slice(1)
        .flatMap((x, i) =>
          x.h > rows[i].h && x.t > rows[i].t
            ? [{ name: x.name, v: ((x.h - rows[i].h) * 60) / (x.t - rows[i].t) }]
            : [],
        );
      if (speeds.length)
        return "上坡段爬升速率：" + speeds.map((x) => "到" + x.name + " " + round(x.v) + " 米/小时").join("、");
    },
  },
  {
    title: "沿途耗水峰值",
    goal: "比较各段实际饮水记录对应的每小时消耗量",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 比较各段实际饮水记录对应的每小时消耗量。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const best = rows
        .slice(1)
        .flatMap((x, i) => (x.t > rows[i].t ? [{ name: x.name, v: (x.water * 60) / (x.t - rows[i].t) }] : []))
        .sort((a, b) => b.v - a.v)[0];
      if (best) return "最高实际记录为到" + best.name + "这一段 " + round(best.v) + " 毫升/小时，仅作本次记录。";
    },
  },
  {
    title: "坡段节奏变化",
    goal: "比较末段和首段每公里耗时，估算体力变化对排程的影响",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 比较末段和首段每公里耗时，估算体力变化对排程的影响。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const pace = rows
        .slice(1)
        .flatMap((x, i) => (x.km > rows[i].km ? [(x.t - rows[i].t) / (x.km - rows[i].km)] : []));
      if (pace.length > 1) {
        const d = pace[pace.length - 1] - pace[0];
        return (
          "末段相对首段每公里" + (d >= 0 ? "多用 " : "少用 ") + round(Math.abs(d)) + " 分钟，坡度也会影响配速。"
        );
      }
    },
  },
  {
    title: "停留耗时剥离",
    goal: "区分同里程停留和前进耗时，给出净移动均速",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 区分同里程停留和前进耗时，给出净移动均速。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const total = rows[rows.length - 1].t - rows[0].t,
        stops = sum(rows.slice(1).map((x, i) => (x.km === rows[i].km ? x.t - rows[i].t : 0)));
      if (total > stops)
        return (
          "同里程停留 " +
          stops +
          " 分钟，净移动 " +
          (total - stops) +
          " 分钟，约 " +
          round(((rows[rows.length - 1].km - rows[0].km) * 60) / (total - stops)) +
          " 公里/小时。"
        );
    },
  },
  {
    title: "半程计时插值",
    goal: "假定每个路段内均速，推算经过里程中点的时间",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 假定每个路段内均速，推算经过里程中点的时间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock, round } = tools;
      const half = (rows[0].km + rows[rows.length - 1].km) / 2;
      const i = rows.findIndex((x) => x.km >= half);
      if (i > 0) {
        const a = rows[i - 1],
          b = rows[i];
        return (
          "按段内均速，约 " +
          clock(Math.round(a.t + ((b.t - a.t) * (half - a.km)) / (b.km - a.km))) +
          " 走到 " +
          round(half) +
          " 公里处。"
        );
      }
    },
  },
  {
    title: "轨迹爬升折算",
    goal: "将上升段每百米折为一公里作为比较路线的自定义指标",
    sample:
      "路标 累计公里 海拔米 时间 饮水毫升 路面\n起点 0 300 08:00 0 碎石\n亭 3 650 09:30 350 碎石\n湖 7 510 10:30 300 木道\n峰 9 960 12:00 400 岩石",
    // 将上升段每百米折为一公里作为比较路线的自定义指标。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const ascent = sum(rows.slice(1).map((x, i) => Math.max(0, x.h - rows[i].h)));
      return (
        "按每爬升百米加一公里折算 " +
        round(rows[rows.length - 1].km - rows[0].km + ascent / 100) +
        " 公里，仅用于路线间比较。"
      );
    },
  },
];
