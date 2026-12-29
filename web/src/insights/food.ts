import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词";
function parseRows(text: string, { grid }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 7 ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[1]) ||
      !/^\d{1,7}$/.test(cells[2]) ||
      +cells[2] <= 0 ||
      !/^\d{1,7}$/.test(cells[3]) ||
      !/^\d{1,7}$/.test(cells[4])
    )
      return;
    rows.push({
      name: cells[0],
      price: +cells[1],
      serves: +cells[2],
      qty: +cells[3],
      delay: +cells[4],
      flavor: cells[5],
      risks: cells[6].split("、"),
    });
  }
  return rows;
}

/** 餐饮安排。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "同桌出菜协调",
    goal: "根据各菜上菜耗时倒推下单顺序让菜尽量同时到",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 根据各菜上菜耗时倒推下单顺序让菜尽量同时到。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const dishes = rows.filter((x) => x.qty).sort((a, b) => b.delay - a.delay);
      if (dishes.length)
        return (
          "若后厨允许分批点单：" +
          dishes
            .map(
              (x) =>
                x.name + (x.delay === dishes[0].delay ? "先点" : "晚 " + (dishes[0].delay - x.delay) + " 分钟点"),
            )
            .join("，")
        );
    },
  },
  {
    title: "试吃最小份",
    goal: "在每种风味至少试一道的条件下挑一份价格最低的菜",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 在每种风味至少试一道的条件下挑一份价格最低的菜。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round, uniq } = tools;
      const mix = uniq(rows.map((x) => x.flavor)).map(
        (k) => rows.filter((x) => x.flavor === k).sort((a, b) => a.price - b.price)[0],
      );
      return (
        "每种风味各点一份：" +
        mix.map((x) => x.name).join("、") +
        "，共 " +
        round(sum(mix.map((x) => x.price))) +
        " 元。"
      );
    },
  },
  {
    title: "已点菜品忌口索引",
    goal: "将每个需注意的配料反查到已下单的菜品",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 将每个需注意的配料反查到已下单的菜品。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const ordered = rows.filter((x) => x.qty);
      const tags = uniq(ordered.flatMap((x) => x.risks)).filter((x) => x !== "无");
      if (tags.length)
        return (
          tags
            .map(
              (k) =>
                k +
                "涉及" +
                ordered
                  .filter((x) => x.risks.includes(k))
                  .map((x) => x.name)
                  .join("、"),
            )
            .join("；") + "，配料以餐厅确认为准。"
        );
    },
  },
  {
    title: "按人份价格对比",
    goal: "将菜品份价换算成单个人份，识别小份和大份的真实差异",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 将菜品份价换算成单个人份，识别小份和大份的真实差异。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      return (
        "按标注份量升序比价：" +
        rows
          .sort((a, b) => a.price / a.serves - b.price / b.serves)
          .map((x) => x.name + " " + round(x.price / x.serves) + " 元/人份")
          .join("、")
      );
    },
  },
  {
    title: "主食缺口",
    goal: "用最充足的已点菜品可分人数为参考核查主食是否够分",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 用最充足的已点菜品可分人数为参考核查主食是否够分。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum } = tools;
      const mains = rows.filter((x) => x.flavor === "主食"),
        max = Math.max(...rows.map((x) => x.serves * x.qty));
      const d = max - sum(mains.map((x) => x.serves * x.qty));
      if (mains.length && d > 0)
        return "按最多可分 " + max + " 人的菜比较，主食少 " + d + " 人份，按实际食量确认。";
    },
  },
  {
    title: "口味重复换菜",
    goal: "识别同风味已点菜过多时，按预算找未尝试的新风味",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 识别同风味已点菜过多时，按预算找未尝试的新风味。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const ordered = rows.filter((x) => x.qty),
        alternatives = rows.filter((x) => !ordered.some((y) => y.flavor === x.flavor));
      const replace = ordered
        .filter((x) => ordered.some((y) => x !== y && x.flavor === y.flavor))
        .sort((a, b) => a.price - b.price);
      for (const x of replace) {
        const other = alternatives.find((y) => y.price <= x.price);
        if (other)
          return (
            "若忌口允许，可用" +
            other.name +
            "换" +
            x.name +
            "一份，增加" +
            other.flavor +
            "风味，少 " +
            round(x.price - other.price) +
            " 元。"
          );
      }
    },
  },
  {
    title: "多人拼盘公约数",
    goal: "估算现有各菜按整数人份可均分成多少套",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 估算现有各菜按整数人份可均分成多少套。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const portions = rows.filter((x) => x.qty).map((x) => x.serves * x.qty);
      if (portions.length) {
        const gcd = (a: number, b: number): number => (b ? gcd(b, a % b) : a);
        return "不拆单个人份，每套包含同量同款，最多均分 " + portions.reduce(gcd) + " 套。";
      }
    },
  },
  {
    title: "到齐前先吃",
    goal: "挑出最慢一道菜上桌前至少十分钟可先上的已点菜",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 挑出最慢一道菜上桌前至少十分钟可先上的已点菜。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const ordered = rows.filter((x) => x.qty),
        limit = Math.max(...ordered.map((x) => x.delay)) - 10;
      const ready = ordered.filter((x) => x.delay <= limit);
      if (ready.length)
        return "预计能提前至少十分钟先上 " + ready.map((x) => x.name).join("、") + "，可先与店家商量。";
    },
  },
  {
    title: "快餐覆盖",
    goal: "限制十五分钟上菜，找每个风味中能最快拿到的单品并列出缺口",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 限制十五分钟上菜，找每个风味中能最快拿到的单品并列出缺口。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      return (
        "限 15 分钟出菜：" +
        uniq(rows.map((x) => x.flavor))
          .map((k) => {
            const best = rows.filter((x) => x.flavor === k && x.delay <= 15).sort((a, b) => a.delay - b.delay)[0];
            return k + (best ? "选" + best.name : "暂无快选");
          })
          .join("，")
      );
    },
  },
  {
    title: "点单复述",
    goal: "把实际已点份数整理成给服务员核对的短句并算小计",
    sample:
      "菜名 份价 每份人数 已点份数 上菜分钟 风味 忌口词\n凉面 28 2 2 5 清淡 花生\n米饭 4 1 3 2 主食 无\n蒸鱼 68 4 1 25 清淡 鱼\n烤串 18 1 0 15 辣 芝麻",
    // 把实际已点份数整理成给服务员核对的短句并算小计。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const order = rows.filter((x) => x.qty);
      if (order.length)
        return (
          "麻烦核对一下：" +
          order.map((x) => x.name + " " + x.qty + " 份").join("、") +
          "，合计 " +
          round(sum(order.map((x) => x.qty * x.price))) +
          " 元，对吗？"
        );
    },
  },
];
