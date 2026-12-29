import type { Lens } from "./core";

/** 费用约束。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "预算口径冲突",
    goal: "核对人数、人均上限和团体总额能否同时满足",
    sample: "4人，总预算3000元，人均预算900元",
    // 核对人数、人均上限和团体总额能否同时满足。
    inspect(text, { read }) {
      const n = read(text, /(\d{1,3})人(?!均)/),
        total = read(text, /总预算\s*(\d+)元/),
        each = read(text, /人均预算\s*(\d+)元/);
      if (n && total && each && n * each !== total)
        return (
          "按人均合计 " +
          n * each +
          " 元，与总预算相差 " +
          Math.abs(total - n * each) +
          " 元，请明确采用哪个上限。"
        );
    },
  },
  {
    title: "预算上下限纠错",
    goal: "识别同行人要求的最低开销高于预算封顶",
    sample: "最低花费2000元，预算上限1500元",
    // 识别同行人要求的最低开销高于预算封顶。
    inspect(text, { read }) {
      const low = read(text, /最低花费(\d+)元/),
        high = read(text, /预算上限(\d+)元/);
      if (low && high !== undefined && low > high)
        return "最低花费已超过上限，至少还差 " + (low - high) + " 元，先调整必需开销。";
    },
  },
  {
    title: "固定支出后日均",
    goal: "先扣除不可变支出，分配每天自由消费额度",
    sample: "共4天，总预算3200元，固定支出1200元",
    // 先扣除不可变支出，分配每天自由消费额度。
    inspect(text, { read }) {
      const days = read(text, /共(\d+)天/),
        cash = read(text, /总预算(\d+)元/),
        fixed = read(text, /固定支出(\d+)元/);
      if (days && cash && fixed !== undefined)
        return fixed > cash
          ? "固定项目已超支 " + (fixed - cash) + " 元。"
          : "按整数均分每天可用 " +
              Math.floor((cash - fixed) / days) +
              " 元，余 " +
              ((cash - fixed) % days) +
              " 元留作机动。";
    },
  },
  {
    title: "核对分项占比",
    goal: "合并分配比例检查预算是否完整分配",
    sample: "预算分配 交通30% 住宿40% 吃饭35%",
    // 合并分配比例检查预算是否完整分配。
    inspect(text, { sum, round, all }) {
      const row = text.match(/预算分配[ :]*([^\n。]+)/)?.[1];
      if (row) {
        const parts = all(row, /(\d+(?:\.\d+)?)%/g)
            .flat()
            .map(Number),
          v = round(sum(parts));
        if (parts.length > 1 && v !== 100)
          return (
            "比例共 " +
            v +
            "%，" +
            (v > 100 ? "超分 " : "还可分配 ") +
            round(Math.abs(100 - v)) +
            "%，请调整分项。"
          );
      }
    },
  },
  {
    title: "预付款尾款",
    goal: "核对定金和合同总价，计算待付金额",
    sample: "订单总价820元，已付定金300元",
    // 核对定金和合同总价，计算待付金额。
    inspect(text, { read }) {
      const cost = read(text, /订单总价(\d+)元/),
        paid = read(text, /已付定金(\d+)元/);
      if (cost && paid !== undefined)
        return paid > cost ? "定金高于总价，请核实抵扣规则。" : "按定金全额抵扣，尾款 " + (cost - paid) + " 元。";
    },
  },
  {
    title: "税后餐饮价",
    goal: "按同一税前基数考虑服务费和税费，检查餐标",
    sample: "税前餐费300元，服务费10%，税率5%，餐标330元",
    // 按同一税前基数考虑服务费和税费，检查餐标。
    inspect(text, { round }) {
      const m = text.match(/税前餐费(\d+)元,\s*服务费(\d+)%,\s*税率(\d+)%,\s*餐标(\d+)元/);
      if (m) {
        const [, base, fee, tax, cap] = m.map(Number),
          actual = round((base * (100 + fee + tax)) / 100);
        return (
          "按税前价分别计费，共 " +
          actual +
          " 元，" +
          (actual > cap ? "超餐标 " : "餐标剩余 ") +
          round(Math.abs(actual - cap)) +
          " 元。"
        );
      }
    },
  },
  {
    title: "成人儿童混合票",
    goal: "按明确人数和儿童单价核算全队门票总额",
    sample: "2大1小，成人票120元，儿童票60元",
    // 按明确人数和儿童单价核算全队门票总额。
    inspect(text, { read }) {
      const m = text.match(/(\d+)大(\d+)小/),
        a = read(text, /成人票(\d+)元/),
        c = read(text, /儿童票(\d+)元/);
      if (m && a !== undefined && c !== undefined)
        return "按填写的票价，全队门票 " + (+m[1] * a + +m[2] * c) + " 元，另核儿童适用条件。";
    },
  },
  {
    title: "手续费后的退票",
    goal: "比较退票重买与原票支出，避免只看票面差价",
    sample: "原票500元，新票390元，退票费率25%",
    // 比较退票重买与原票支出，避免只看票面差价。
    inspect(text, { round }) {
      const m = text.match(/原票(\d+)元,\s*新票(\d+)元,\s*退票费率(\d+)%/);
      if (m && +m[3] <= 100) {
        const delta = round(+m[2] - +m[1] * (1 - +m[3] / 100));
        return "按原票扣退票费，重买" + (delta > 0 ? "反而多花 " : "可省 ") + Math.abs(delta) + " 元，未核库存。";
      }
    },
  },
  {
    title: "信用卡临时占款",
    goal: "叠加未释放预授权检查当日可用额度",
    sample: "可用额度3000元，预授权1800元，预授权900元，今日刷卡500元",
    // 叠加未释放预授权检查当日可用额度。
    inspect(text, { read, sum, all }) {
      const available = read(text, /可用额度(\d+)元/),
        spend = read(text, /今日刷卡(\d+)元/),
        holds = all(text, /预授权(\d+)元/g);
      if (available && spend && holds.length) {
        const left = available - spend - sum(holds.flat().map(Number));
        return "假设全部预授权未释放，" + (left < 0 ? "额度缺口 " : "额度剩余 ") + Math.abs(left) + " 元。";
      }
    },
  },
  {
    title: "应急金够几天",
    goal: "从应急金和必要日支出推算可完整覆盖的天数",
    sample: "应急金550元，每日必需160元",
    // 从应急金和必要日支出推算可完整覆盖的天数。
    inspect(text, { read }) {
      const reserve = read(text, /应急金(\d+)元/),
        daily = read(text, /每日必需(\d+)元/);
      if (reserve !== undefined && daily)
        return "应急金可覆盖 " + Math.floor(reserve / daily) + " 个完整日，另余 " + (reserve % daily) + " 元。";
    },
  },
];
