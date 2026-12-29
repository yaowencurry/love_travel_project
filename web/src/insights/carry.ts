import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "物件 所有人 保管人 所在包 克重 最早取用 状态";
function parseRows(text: string, { grid, minutes }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 7 ||
      !/^\d{1,7}$/.test(cells[4]) ||
      +cells[4] <= 0 ||
      !["已装", "待装", "外借"].includes(cells[6])
    )
      return;
    rows.push({
      name: cells[0],
      owner: cells[1],
      keeper: cells[2],
      bag: cells[3],
      g: +cells[4],
      time: minutes(cells[5]),
      state: cells[6],
    });
  }
  return rows;
}

/** 行李与装备。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "物品归还路线",
    goal: "按实际保管人归并跨人交还清单，排除尚未装包的物品",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 按实际保管人归并跨人交还清单，排除尚未装包的物品。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const loans = rows.filter((x) => x.owner !== x.keeper && x.state !== "待装");
      if (loans.length)
        return uniq(loans.map((x) => x.keeper + "交给" + x.owner))
          .map(
            (k) =>
              k +
              "：" +
              loans
                .filter((x) => x.keeper + "交给" + x.owner === k)
                .map((x) => x.name)
                .join("、"),
          )
          .join("；");
    },
  },
  {
    title: "打包截点",
    goal: "根据第一次取用时间定位最早需要处理的待装或外借物品",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 根据第一次取用时间定位最早需要处理的待装或外借物品。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const tasks = rows.filter((x) => x.state !== "已装").sort((a, b) => a.time - b.time);
      if (tasks.length)
        return tasks
          .map((x) => clock(x.time) + " 前" + (x.state === "外借" ? "收回" : "装好") + x.name)
          .join("；");
    },
  },
  {
    title: "反向装包",
    goal: "按取用时间倒排各包的装入次序以减少翻找",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 按取用时间倒排各包的装入次序以减少翻找。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      return uniq(rows.map((x) => x.bag))
        .map(
          (k) =>
            k +
            "从底到顶：" +
            rows
              .filter((x) => x.bag === k)
              .sort((a, b) => b.time - a.time)
              .map((x) => x.name)
              .join("→"),
        )
        .join("；");
    },
  },
  {
    title: "开包顺序",
    goal: "找出各包第一次需要打开的时间与物件",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 找出各包第一次需要打开的时间与物件。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock, uniq } = tools;
      const bags = uniq(rows.map((x) => x.bag)).map(
        (k) => rows.filter((x) => x.bag === k).sort((a, b) => a.time - b.time)[0],
      );
      return (
        "按全部到位估算：" +
        bags
          .sort((a, b) => a.time - b.time)
          .map((x) => x.bag + " " + clock(x.time) + " 取" + x.name)
          .join("，")
      );
    },
  },
  {
    title: "代背净重量",
    goal: "分别统计自己帮别人带和别人替自己带的克重差异",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 分别统计自己帮别人带和别人替自己带的克重差异。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, uniq } = tools;
      const carried = rows.filter((x) => x.state === "已装");
      if (carried.length)
        return uniq(carried.flatMap((x) => [x.owner, x.keeper]))
          .map((k) => {
            const net = sum(carried.map((x) => x.g * (Number(x.keeper === k) - Number(x.owner === k))));
            return k + (net >= 0 ? "净代背 " : "少背 ") + Math.abs(net) + " 克";
          })
          .join("，");
    },
  },
  {
    title: "物主分包风险",
    goal: "发现同一人的物品散落在多包的情况，列出返程需复查的包",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 发现同一人的物品散落在多包的情况，列出返程需复查的包。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const checks = uniq(rows.map((x) => x.owner)).flatMap((k) => {
        const bags = uniq(rows.filter((x) => x.owner === k).map((x) => x.bag));
        return bags.length > 1 ? [k + "需查 " + bags.join("、")] : [];
      });
      if (checks.length) return "返程请交叉核对：" + checks.join("；");
    },
  },
  {
    title: "交叉保管提醒",
    goal: "识别同一只包被分配到不同保管人的矛盾",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 识别同一只包被分配到不同保管人的矛盾。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const conflict = uniq(rows.map((x) => x.bag)).filter(
        (k) => uniq(rows.filter((x) => x.bag === k).map((x) => x.keeper)).length > 1,
      );
      return conflict.length ? conflict.join("、") + " 有多个保管人，请确定交接。" : "每个包的保管安排一致。";
    },
  },
  {
    title: "先取后还冲突",
    goal: "查出已借出但早于其他已打包物品需要用的装备",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 查出已借出但早于其他已打包物品需要用的装备。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const packed = rows.filter((x) => x.state === "已装");
      if (!packed.length) return;
      const earliest = Math.min(...packed.map((x) => x.time));
      const early = rows.filter((x) => x.state === "外借" && x.time < earliest);
      if (early.length)
        return early
          .map((x) => x.name + "比首件已装物品早 " + (earliest - x.time) + " 分钟用，优先催还")
          .join("；");
    },
  },
  {
    title: "按重量核对漏装",
    goal: "用当前与预计出发重量差指导逐包复秤",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 用当前与预计出发重量差指导逐包复秤。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, uniq } = tools;
      return uniq(rows.map((x) => x.bag))
        .map((k) => {
          const left = sum(rows.filter((x) => x.bag === k && x.state !== "已装").map((x) => x.g));
          return k + (left ? "还差 " + left + " 克" : "清单重量已齐");
        })
        .join("；");
    },
  },
  {
    title: "失包联络卡",
    goal: "按包汇总当前已收物品及应通知的所有物主，避免误列外借物品",
    sample:
      "物件 所有人 保管人 所在包 克重 最早取用 状态\n三脚架 青 林 蓝包 900 17:00 已装\n充电线 林 林 蓝包 70 08:00 已装\n雨衣 青 青 红包 240 09:00 待装\n地图 林 青 红包 60 07:30 外借",
    // 按包汇总当前已收物品及应通知的所有物主，避免误列外借物品。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const active = rows.filter((x) => x.state === "已装");
      if (active.length)
        return uniq(active.map((x) => x.bag))
          .map((k) => {
            const bag = active.filter((x) => x.bag === k);
            return (
              k +
              "由" +
              uniq(bag.map((x) => x.keeper)).join("、") +
              "保管，通知" +
              uniq(bag.map((x) => x.owner)).join("、") +
              "，查找" +
              bag.map((x) => x.name).join("、")
            );
          })
          .join("；");
    },
  },
];
