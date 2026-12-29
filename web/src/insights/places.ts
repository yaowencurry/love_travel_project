import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "站点 东米 北米 停留分钟 片区";
function parseRows(text: string, { grid }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 5 ||
      !/^\d{1,7}$/.test(cells[1]) ||
      !/^\d{1,7}$/.test(cells[2]) ||
      !/^\d{1,7}$/.test(cells[3]) ||
      +cells[3] <= 0
    )
      return;
    rows.push({ name: cells[0], x: +cells[1], y: +cells[2], stay: +cells[3], zone: cells[4] });
  }
  return rows;
}

/** 地点决策。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "步行折线长度",
    goal: "以共同原点的平面坐标估算顺序经过各点的直线下限",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 以共同原点的平面坐标估算顺序经过各点的直线下限。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const d = sum(rows.slice(1).map((x, i) => Math.hypot(x.x - rows[i].x, x.y - rows[i].y)));
      return "相邻站直线距离合计 " + round(d) + " 米，仅作下限，未计道路绕行。";
    },
  },
  {
    title: "最小往返中心",
    goal: "寻找以某站为基地往返所有其他地点时总距离最短的站",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 寻找以某站为基地往返所有其他地点时总距离最短的站。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const best = rows
        .map((x) => ({ x, d: sum(rows.map((y) => Math.hypot(x.x - y.x, x.y - y.y))) }))
        .sort((a, b) => a.d - b.d)[0];
      return "按直线星形往返，" + best.x.name + "作为基地约 " + round(best.d * 2) + " 米。";
    },
  },
  {
    title: "不改变首尾优化顺序",
    goal: "固定首末站，用两边交换消除可减少距离的中间绕路",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 固定首末站，用两边交换消除可减少距离的中间绕路。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const d = (i: number, j: number) => Math.hypot(rows[i].x - rows[j].x, rows[i].y - rows[j].y);
      let saved = 0,
        order = rows;
      for (let i = 1; i < rows.length - 2; i++)
        for (let j = i + 1; j < rows.length - 1; j++) {
          const gain = d(i - 1, i) + d(j, j + 1) - d(i - 1, j) - d(i, j + 1);
          if (gain > saved) {
            saved = gain;
            order = [...rows.slice(0, i), ...rows.slice(i, j + 1).reverse(), ...rows.slice(j + 1)];
          }
        }
      if (saved > 0.01)
        return order.map((x) => x.name).join("→") + "，一次调序直线少走约 " + round(saved) + " 米。";
    },
  },
  {
    title: "步行圈聚类",
    goal: "把直线五百米内可逐站相连的地点组成步行小圈",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 把直线五百米内可逐站相连的地点组成步行小圈。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const pool = new Set(rows);
      const clusters: string[] = [];
      for (const start of rows) {
        if (!pool.delete(start)) continue;
        const group = [start];
        for (const x of group)
          for (const y of pool)
            if (Math.hypot(x.x - y.x, x.y - y.y) <= 500) {
              pool.delete(y);
              group.push(y);
            }
        clusters.push(
          rows
            .filter((x) => group.includes(x))
            .map((x) => x.name)
            .join("、"),
        );
      }
      return "按每段直线不超过 500 米分组：" + clusters.join(" / ");
    },
  },
  {
    title: "寻找最远两站",
    goal: "给出所有地点的最大直线跨度供跨区交通判断",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 给出所有地点的最大直线跨度供跨区交通判断。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const best = rows
        .flatMap((x, i) => rows.slice(i + 1).map((y) => ({ x, y, d: Math.hypot(x.x - y.x, x.y - y.y) })))
        .sort((a, b) => b.d - a.d)[0];
      if (best)
        return "最远两站 " + best.x.name + "和" + best.y.name + "相距 " + round(best.d) + " 米，按平面直线估算。";
    },
  },
  {
    title: "地图取景框",
    goal: "从共同原点计算全部站点覆盖范围和地图中心",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 从共同原点计算全部站点覆盖范围和地图中心。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const xs = rows.map((x) => x.x),
        ys = rows.map((x) => x.y),
        l = Math.min(...xs),
        r = Math.max(...xs),
        top = Math.max(...ys),
        bottom = Math.min(...ys);
      return (
        "覆盖 " +
        (r - l) +
        " × " +
        (top - bottom) +
        " 米，中心东 " +
        (r + l) / 2 +
        " 米、北 " +
        (top + bottom) / 2 +
        " 米。"
      );
    },
  },
  {
    title: "片区时间权重",
    goal: "根据各处实际停留时长确定值得优先安排交通的片区",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 根据各处实际停留时长确定值得优先安排交通的片区。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, uniq } = tools;
      const zones = uniq(rows.map((x) => x.zone))
        .map((k) => ({ k, t: sum(rows.filter((x) => x.zone === k).map((x) => x.stay)) }))
        .sort((a, b) => b.t - a.t);
      return zones.map((x) => x.k.replace(/区$/, "") + "区停留 " + x.t + " 分钟").join("、");
    },
  },
  {
    title: "最省路的删站选择",
    goal: "逐个模拟删除中间点，找到省距最大的一站和代价",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 逐个模拟删除中间点，找到省距最大的一站和代价。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const d = (a: (typeof rows)[number], b: (typeof rows)[number]) => Math.hypot(a.x - b.x, a.y - b.y);
      const best = rows
        .slice(1, -1)
        .map((x, i) => ({ x, gap: d(rows[i], x) + d(x, rows[i + 2]) - d(rows[i], rows[i + 2]) }))
        .sort((a, b) => b.gap - a.gap)[0];
      if (best && best.gap > 0.01)
        return (
          "略过" + best.x.name + "可减少直线约 " + round(best.gap) + " 米，代价是少玩 " + best.x.stay + " 分钟。"
        );
    },
  },
  {
    title: "方位口述路线",
    goal: "将连续站点的相对方位转换成八方向描述",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 将连续站点的相对方位转换成八方向描述。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const dir = ["东", "东北", "北", "西北", "西", "西南", "南", "东南"];
      if (rows.length > 1)
        return (
          "仅作相对位置参考：" +
          rows
            .slice(1)
            .map((x, i) => {
              const dx = x.x - rows[i].x,
                dy = x.y - rows[i].y;
              return (
                "前往" +
                x.name +
                (dx || dy ? "大致" + dir[(Math.round((Math.atan2(dy, dx) * 4) / Math.PI) + 8) % 8] : "同一坐标")
              );
            })
            .join("，")
        );
    },
  },
  {
    title: "回到起点成本",
    goal: "估计开放路线末站回到第一站额外的直线距离",
    sample:
      "站点 东米 北米 停留分钟 片区\n地铁 0 0 5 西\n古桥 600 800 30 北\n书店 300 400 40 西\n夜市 900 400 55 东",
    // 估计开放路线末站回到第一站额外的直线距离。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const a = rows[0],
        b = rows[rows.length - 1];
      if (rows.length > 1)
        return (
          "从" +
          b.name +
          "回起点还需约 " +
          round(Math.hypot(a.x - b.x, a.y - b.y)) +
          " 米直线距离，实际步行请核地图。"
        );
    },
  },
];
