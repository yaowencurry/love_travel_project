import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "票种 单价 可用项目 有效天数 需预约 使用次数";
function parseRows(text: string, { grid }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 6 ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[1]) ||
      !/^\d{1,7}$/.test(cells[3]) ||
      +cells[3] <= 0 ||
      !["是", "否"].includes(cells[4]) ||
      !/^\d{1,7}$/.test(cells[5]) ||
      +cells[5] <= 0
    )
      return;
    rows.push({
      name: cells[0],
      price: +cells[1],
      sites: cells[2].split("、"),
      days: +cells[3],
      book: cells[4],
      uses: +cells[5],
    });
  }
  return rows;
}

/** 票务与权益。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "覆盖全景点最低组合",
    goal: "每个景点只玩一次，在有效期相容前提下按覆盖集合求最低票费",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 每个景点只玩一次，在有效期相容前提下按覆盖集合求最低票费。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round, uniq } = tools;
      const targets = uniq(rows.flatMap((x) => x.sites));
      if (targets.length > 12) return;
      const dp = new Map<number, { cost: number; names: string[] }>([[0, { cost: 0, names: [] }]]);
      for (const x of rows.filter((x) => x.uses >= uniq(x.sites).length)) {
        const mask = x.sites.reduce((a, s) => a | (1 << targets.indexOf(s)), 0);
        for (const [s, p] of [...dp])
          if ((dp.get(s | mask)?.cost ?? Infinity) > p.cost + x.price)
            dp.set(s | mask, { cost: p.cost + x.price, names: [...p.names, x.name] });
      }
      const best = dp.get((1 << targets.length) - 1);
      if (best) return "按同日全用、忽略次数不足的票，最低 " + round(best.cost) + " 元：" + best.names.join("、");
    },
  },
  {
    title: "票面权益重复",
    goal: "找出不同套票同时包含的项目以避免重复购买",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 找出不同套票同时包含的项目以避免重复购买。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const packs = rows.filter((x) => x.sites.length > 1);
      const duplicates = packs.flatMap((x, i) =>
        packs.slice(i + 1).flatMap((y) => {
          const common = x.sites.filter((s) => y.sites.includes(s));
          return common.length ? [x.name + "和" + y.name + "重复 " + common.join("、")] : [];
        }),
      );
      if (duplicates.length) return duplicates.slice(0, 8).join("；");
    },
  },
  {
    title: "单景最低入口",
    goal: "针对只打卡一个景点的游客找包含它的最低价票种",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 针对只打卡一个景点的游客找包含它的最低价票种。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      return (
        "若只选一处：" +
        uniq(rows.flatMap((x) => x.sites))
          .map((k) => {
            const best = rows.filter((x) => x.sites.includes(k)).sort((a, b) => a.price - b.price)[0];
            return k + "用" + best.name + " " + best.price + " 元";
          })
          .join("，")
      );
    },
  },
  {
    title: "免预约替代路径",
    goal: "找出没有免预约途径的项目和可临时决定的替代去处",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 找出没有免预约途径的项目和可临时决定的替代去处。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const free = uniq(rows.filter((x) => x.book === "否").flatMap((x) => x.sites)),
        required = uniq(rows.flatMap((x) => x.sites)).filter((k) => !free.includes(k));
      return (
        "按已填票种，必须核预约 " +
        (required.join("、") || "无") +
        "，可临时考虑 " +
        (free.join("、") || "无") +
        "。"
      );
    },
  },
  {
    title: "通票每日强度",
    goal: "计算每种通票用尽次数需要的最小每日峰值",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 计算每种通票用尽次数需要的最小每日峰值。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const multi = rows.filter((x) => x.uses > 1);
      if (multi.length)
        return (
          "如需用完：" + multi.map((x) => x.name + "至少一天用 " + Math.ceil(x.uses / x.days) + " 次").join("，")
        );
    },
  },
  {
    title: "跳过一站的票价损失",
    goal: "模拟放弃一个项目后单买其余门票是否低于套票",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 模拟放弃一个项目后单买其余门票是否低于套票。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const pack = rows.find((x) => x.sites.length >= 3);
      if (!pack) return;
      const singles = pack.sites.map((k) =>
        Math.min(...rows.filter((x) => x.sites.length === 1 && x.sites[0] === k).map((x) => x.price)),
      );
      if (singles.every(Number.isFinite)) {
        const savings = pack.sites
          .map((k, i) => ({ k, v: pack.price - sum(singles) + singles[i] }))
          .sort((a, b) => b.v - a.v);
        if (savings[0].v > 0)
          return (
            "相比" + pack.name + "，单买其余票，跳过" + savings[0].k + "可少花 " + round(savings[0].v) + " 元。"
          );
      }
    },
  },
  {
    title: "长线游失效风险",
    goal: "按每天一处的慢游节奏检查能否遍历所有项目",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 按每天一处的慢游节奏检查能否遍历所有项目。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const short = rows.filter((x) => uniq(x.sites).length > x.days);
      if (short.length)
        return (
          "每天只去一处：" +
          short.map((x) => x.name + "少 " + (uniq(x.sites).length - x.days) + " 天").join("，") +
          "，需合并站点或改票。"
        );
    },
  },
  {
    title: "使用次数与项目数",
    goal: "找出可二次入场的潜在余量或不能全部打卡的票种",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 找出可二次入场的潜在余量或不能全部打卡的票种。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const diff = rows.filter((x) => uniq(x.sites).length !== x.uses);
      return diff.length
        ? diff
            .map((x) => x.name + (x.uses > x.sites.length ? "次数有余，请核重复入场规则" : "次数不够，需取舍"))
            .join("；")
        : "按每处一次，各票可覆盖全部项目一次。";
    },
  },
  {
    title: "低频使用成本",
    goal: "假设每种多次票只用两次比较单次摊销",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 假设每种多次票只用两次比较单次摊销。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const candidates = rows.filter((x) => x.uses >= 2 && x.sites.length >= 2).sort((a, b) => a.price - b.price);
      if (candidates.length)
        return (
          "只用两次，未考虑项目差异：" +
          candidates.map((x) => x.name + "每次 " + round(x.price / 2) + " 元").join("、")
        );
    },
  },
  {
    title: "联票升级差额",
    goal: "找出从小套票升级到覆盖更多地点的套票需要多付多少",
    sample:
      "票种 单价 可用项目 有效天数 需预约 使用次数\n联票 170 塔、湖、园 2 是 3\n塔票 60 塔 1 否 1\n湖票 50 湖 1 是 1\n园票 90 园 1 否 1\n双景 95 塔、湖 1 是 2",
    // 找出从小套票升级到覆盖更多地点的套票需要多付多少。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const paths = rows
        .filter((x) => x.sites.length > 1)
        .flatMap((x) =>
          rows
            .filter(
              (y) =>
                y.price >= x.price && y.sites.length > x.sites.length && x.sites.every((k) => y.sites.includes(k)),
            )
            .map(
              (y) =>
                x.name +
                "升级" +
                y.name +
                "多 " +
                round(y.price - x.price) +
                " 元，增加 " +
                y.sites.filter((k) => !x.sites.includes(k)).join("、"),
            ),
        );
      if (paths.length) return "按标价比较，非实际补票承诺：" + paths.slice(0, 6).join("；");
    },
  },
];
