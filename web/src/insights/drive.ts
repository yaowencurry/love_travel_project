import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "路段 公里 分钟 路费 油耗 油价 司机 休息分钟";
function parseRows(text: string, { grid }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 8 ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[1]) ||
      +cells[1] <= 0 ||
      !/^\d{1,7}$/.test(cells[2]) ||
      +cells[2] <= 0 ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[3]) ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[4]) ||
      +cells[4] <= 0 ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[5]) ||
      +cells[5] <= 0 ||
      !/^\d{1,7}$/.test(cells[7])
    )
      return;
    rows.push({
      name: cells[0],
      km: +cells[1],
      time: +cells[2],
      fee: +cells[3],
      rate: +cells[4],
      price: +cells[5],
      driver: cells[6],
      rest: +cells[7],
    });
  }
  return rows;
}

/** 自驾路线。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "分段油费账单",
    goal: "按每段百公里油耗和当地单价分开核算总油费",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 按每段百公里油耗和当地单价分开核算总油费。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const parts = rows.map((x) => (x.rate * x.km * x.price) / 100);
      return (
        "按各段油价，油费合计 " +
        round(sum(parts)) +
        " 元，" +
        rows.map((x, i) => x.name + " " + round(parts[i]) + " 元").join("、")
      );
    },
  },
  {
    title: "驾驶时间再平衡",
    goal: "对比司机累计时长并估计从最长者向最短者转交多少分钟",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 对比司机累计时长并估计从最长者向最短者转交多少分钟。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round, uniq } = tools;
      const people = uniq(rows.map((x) => x.driver))
        .map((name) => ({ name, t: sum(rows.filter((x) => x.driver === name).map((x) => x.time)) }))
        .sort((a, b) => b.t - a.t);
      const first = people[0],
        last = people[people.length - 1];
      if (first.t > last.t)
        return (
          first.name +
          "可转交约 " +
          round((first.t - last.t) / 2) +
          " 分钟给" +
          last.name +
          "以平衡时间，仅在安全停车点换人。"
        );
    },
  },
  {
    title: "低速瓶颈",
    goal: "用预计时长和里程定位平均速度最低的一段",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 用预计时长和里程定位平均速度最低的一段。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const x = rows.sort((a, b) => a.km / a.time - b.km / b.time)[0];
      return "最低估算均速：" + x.name + "约 " + round((x.km * 60) / x.time) + " 公里/小时，出发前核路况。";
    },
  },
  {
    title: "过路费集中度",
    goal: "找出过路费占全程最多的路段和费用比例",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 找出过路费占全程最多的路段和费用比例。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const total = sum(rows.map((x) => x.fee)),
        max = rows.sort((a, b) => b.fee - a.fee)[0];
      if (total) return max.name + "占过路费 " + round((max.fee * 100) / total) + "%，可优先比较绕行成本。";
    },
  },
  {
    title: "长段休息缺口",
    goal: "按个人设定的连续两小时提醒点列出需要中途停靠的路段",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 按个人设定的连续两小时提醒点列出需要中途停靠的路段。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const parts = rows.filter((x) => x.time > 120);
      if (parts.length)
        return (
          "按每两小时休息的计划：" +
          parts.map((x) => x.name + "中途至少停 " + (Math.ceil(x.time / 120) - 1) + " 次").join("、") +
          "，实际安全需求优先。"
        );
    },
  },
  {
    title: "全程半路位置",
    goal: "按累计里程找到行车距离中点所在路段及离该段起点的距离",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 按累计里程找到行车距离中点所在路段及离该段起点的距离。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      let left = sum(rows.map((x) => x.km)) / 2;
      for (const x of rows) {
        if (left <= x.km) return "里程中点在" + x.name + "内 " + round(left) + " 公里，可在附近查找服务区。";
        left -= x.km;
      }
    },
  },
  {
    title: "车队发车错峰",
    goal: "计算每个停车点相对出发的抵达与再次发车时间，便于同伴接应",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 计算每个停车点相对出发的抵达与再次发车时间，便于同伴接应。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      let cursor = 0;
      return rows
        .map((x) => {
          cursor += x.time;
          const arrive = cursor;
          cursor += x.rest;
          return x.name + "到达 +" + arrive + " 分钟，结束停留 +" + cursor + " 分钟";
        })
        .join("；");
    },
  },
  {
    title: "百公里加权油耗",
    goal: "用全程耗油量和总里程计算实用平均油耗，避免直接平均",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 用全程耗油量和总里程计算实用平均油耗，避免直接平均。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const km = sum(rows.map((x) => x.km));
      return "按里程加权，平均 " + round(sum(rows.map((x) => x.rate * x.km)) / km) + " 升/百公里。";
    },
  },
  {
    title: "油价上浮预案",
    goal: "估计沿途油价每升多一元的全程现金余量",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 估计沿途油价每升多一元的全程现金余量。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      return (
        "若各站油价每升增加 1 元，全程多留 " +
        round(sum(rows.map((x) => (x.km * x.rate) / 100))) +
        " 元，不含怠速。"
      );
    },
  },
  {
    title: "司机垫付清单",
    goal: "按路段驾驶人预分配加油和路桥垫付款",
    sample:
      "路段 公里 分钟 路费 油耗 油价 司机 休息分钟\n山路 80 100 0 9 8 青 10\n高速 240 150 120 6 8 青 30\n海边 60 90 15 8 7 林 0",
    // 按路段驾驶人预分配加油和路桥垫付款。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round, uniq } = tools;
      return (
        "假设各司机垫付所驾路段燃油和过路费：" +
        uniq(rows.map((x) => x.driver))
          .map(
            (name) =>
              name +
              " " +
              round(
                sum(rows.filter((x) => x.driver === name).map((x) => (x.km * x.rate * x.price) / 100 + x.fee)),
              ) +
              " 元",
          )
          .join("、")
      );
    },
  },
];
