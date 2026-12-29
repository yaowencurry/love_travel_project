import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "消费 支付人 金额元 受益人 类别 报销元";
function parseRows(text: string, { grid }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 6 ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[2]) ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[5])
    )
      return;
    rows.push({
      name: cells[0],
      payer: cells[1],
      amount: +cells[2],
      members: cells[3].split("、"),
      kind: cells[4],
      refund: +cells[5],
    });
  }
  return rows;
}

/** 旅后结算。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "按受益人拆分",
    goal: "报销后逐笔只对实际受益人均摊至分，余分按名单顺序分配",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 报销后逐笔只对实际受益人均摊至分，余分按名单顺序分配。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const totals = new Map<string, number>();
      for (const x of rows) {
        const cents = Math.round(x.amount * 100) - Math.round(x.refund * 100),
          names = uniq(x.members);
        if (cents < 0) return;
        names.forEach((k, i) =>
          totals.set(
            k,
            (totals.get(k) ?? 0) + Math.floor(cents / names.length) + Number(i < cents % names.length),
          ),
        );
      }
      return [...totals].map(([k, c]) => k + "承担 " + (c / 100).toFixed(2) + " 元").join("；");
    },
  },
  {
    title: "个人消费剥离",
    goal: "结算前把仅自己付款自己享用的消费从公账剥离",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 结算前把仅自己付款自己享用的消费从公账剥离。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const personal = rows.filter((x) => x.members.length === 1 && x.members[0] === x.payer);
      if (personal.length)
        return (
          "剥离个人项目 " +
          personal.map((x) => x.name).join("、") +
          "，公账净额 " +
          round(sum(rows.filter((x) => !personal.includes(x)).map((x) => x.amount - x.refund))) +
          " 元。"
        );
    },
  },
  {
    title: "付款人与受益人差异",
    goal: "找出本人完全没参与、只代付的项目及应收金额",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 找出本人完全没参与、只代付的项目及应收金额。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { round } = tools;
      const proxy = rows.filter((x) => !x.members.includes(x.payer));
      return proxy.length
        ? proxy
            .map((x) => x.payer + "替他人垫付" + x.name + "净额 " + round(x.amount - x.refund) + " 元")
            .join("；")
        : "没有纯代付项目，付款人均在受益人中。";
    },
  },
  {
    title: "报销去向",
    goal: "按原支付人整理报销应返还金额并识别报销超原价",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 按原支付人整理报销应返还金额并识别报销超原价。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round, uniq } = tools;
      const bad = rows.filter((x) => x.refund > x.amount);
      if (bad.length) return bad.map((x) => x.name).join("、") + "报销超过原价，请核实。";
      return (
        uniq(rows.filter((x) => x.refund).map((x) => x.payer))
          .map((k) => k + "应收报销 " + round(sum(rows.filter((x) => x.payer === k).map((x) => x.refund))) + " 元")
          .join("；") || undefined
      );
    },
  },
  {
    title: "补齐名单外垫付人",
    goal: "反查只消费从未垫付的人及只垫付未消费的人",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 反查只消费从未垫付的人及只垫付未消费的人。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const paid = uniq(rows.map((x) => x.payer)),
        used = uniq(rows.flatMap((x) => x.members));
      const onlyPay = paid.filter((k) => !used.includes(k)),
        onlyUse = used.filter((k) => !paid.includes(k));
      return onlyPay.length || onlyUse.length
        ? "只垫付 " + (onlyPay.join("、") || "无") + "，只受益 " + (onlyUse.join("、") || "无")
        : "垫付与受益双方名单相同。";
    },
  },
  {
    title: "按同行子组分账",
    goal: "合并参与成员完全相同的项目，分开全员和小组开支",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 合并参与成员完全相同的项目，分开全员和小组开支。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round, uniq } = tools;
      const key = (names: string[]) => uniq(names).sort().join("、");
      return uniq(rows.map((x) => key(x.members)))
        .map(
          (k) =>
            k +
            "共 " +
            round(sum(rows.filter((x) => key(x.members) === k).map((x) => x.amount - x.refund))) +
            " 元",
        )
        .join("；");
    },
  },
  {
    title: "餐饮与游玩比",
    goal: "对比净餐费和净门票金额并给出比例",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 对比净餐费和净门票金额并给出比例。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const cost = (k: string) => sum(rows.filter((x) => x.kind === k).map((x) => x.amount - x.refund));
      if (cost("门票") > 0 && cost("餐饮"))
        return "扣除报销，餐饮约为门票的 " + round(cost("餐饮") / cost("门票")) + " 倍。";
    },
  },
  {
    title: "逐笔找零归属",
    goal: "标出均分时不能整除到分的项目和需多付一分钱的名字",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 标出均分时不能整除到分的项目和需多付一分钱的名字。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const tails = rows.flatMap((x) => {
        const names = uniq(x.members),
          rem = (Math.round(x.amount * 100) - Math.round(x.refund * 100)) % names.length;
        return rem > 0 ? [x.name + "由" + names.slice(0, rem).join("、") + "各多承担一分"] : [];
      });
      return tails.length ? tails.join("；") : "各项可均分到分，无需分摊尾差。";
    },
  },
  {
    title: "两人互垫抵扣",
    goal: "只针对双人共同项目计算双方应偿付的净额，不混入全队费用",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 只针对双人共同项目计算双方应偿付的净额，不混入全队费用。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const pairs = new Map<string, number>();
      for (const x of rows) {
        const names = uniq(x.members);
        if (names.length !== 2 || !names.includes(x.payer)) continue;
        const [a, b] = names.slice().sort(),
          key = a + "、" + b,
          c = Math.round(x.amount * 100) - Math.round(x.refund * 100);
        pairs.set(key, (pairs.get(key) ?? 0) + (x.payer === a ? Math.floor(c / 2) : -Math.ceil(c / 2)));
      }
      return (
        [...pairs]
          .map(([k, v]) => {
            const [a, b] = k.split("、");
            return (v > 0 ? b + "转给" + a : a + "转给" + b) + " " + (Math.abs(v) / 100).toFixed(2) + " 元";
          })
          .join("；") || undefined
      );
    },
  },
  {
    title: "报销前后分类清单",
    goal: "为每个消费类别核算原价、已报销和净额，便于核对发票",
    sample:
      "消费 支付人 金额元 受益人 类别 报销元\n船票 青 120 青、林、海 门票 30\n午茶 林 55 青、林 餐饮 0\n晚餐 海 180 青、林、海 餐饮 0\n画册 青 48 青 购物 0",
    // 为每个消费类别核算原价、已报销和净额，便于核对发票。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round, uniq } = tools;
      return uniq(rows.map((x) => x.kind))
        .map((k) => {
          const part = rows.filter((x) => x.kind === k),
            total = sum(part.map((x) => x.amount)),
            refund = sum(part.map((x) => x.refund));
          return (
            k +
            "原价 " +
            round(total) +
            " 元，实付 " +
            round(total - refund) +
            " 元，已报销 " +
            round(refund) +
            " 元"
          );
        })
        .join("；");
    },
  },
];
