import type { Lens } from "./core";

/** 同行需求。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "同行人数对账",
    goal: "把成人和孩子合计与报名总人数比较",
    sample: "报名共5人，2大2小",
    // 把成人和孩子合计与报名总人数比较。
    inspect(text, { read }) {
      const count = read(text, /共(\d+)人/),
        pair = text.match(/(\d+)大(\d+)小/);
      if (count && pair) {
        const gap = count - +pair[1] - +pair[2];
        if (gap) return "按年龄分组" + (gap > 0 ? "还缺 " : "多出 ") + Math.abs(gap) + " 人，请先核实票数。";
      }
    },
  },
  {
    title: "同行名单去重",
    goal: "统计报名名单净人数并点出重名者，避免误删同名同伴",
    sample: "报名名单：海 青 海 林",
    // 统计报名名单净人数并点出重名者，避免误删同名同伴。
    inspect(text, { words }) {
      const s = text.match(/报名名单:\s*([^\n。]+)/)?.[1];
      if (s) {
        const names = words(s),
          counts = new Map<string, number>();
        for (const name of names) counts.set(name, (counts.get(name) ?? 0) + 1);
        const repeats = [...counts].filter((x) => x[1] > 1);
        if (repeats.length)
          return (
            repeats.map(([x, n]) => x + "出现 " + n + " 次").join("，") +
            "，共 " +
            counts.size +
            " 个不同名字，请确认是否同名。"
          );
      }
    },
  },
  {
    title: "分批离队餐位",
    goal: "从初始人数和中途进出记录汇总各餐订位人数",
    sample: "起始6人，午餐前离队2人，晚餐前加入1人",
    // 从初始人数和中途进出记录汇总各餐订位人数。
    inspect(text, { read, all }) {
      let n = read(text, /起始(\d+)人/);
      const changes = all(text, /(早餐|午餐|晚餐)前(离队|加入)(\d+)人/g);
      if (n && changes.length) {
        const out: string[] = [];
        for (const meal of ["早餐", "午餐", "晚餐"]) {
          for (const [, op, count] of changes.filter((x) => x[0] === meal)) n += op === "加入" ? +count : -count;
          if (n < 0) return meal + "人数变为负数，请核对离队记录。";
          out.push(meal + " " + n + " 位");
        }
        return "按当天人数订位：" + out.join("、");
      }
    },
  },
  {
    title: "餐食禁忌冲突",
    goal: "对照全组明确的忌口词检查备选餐食，提示人工确认原料",
    sample: "忌口：花生、牛奶\n备选餐食：花生面、白饭、牛奶吐司",
    // 对照全组明确的忌口词检查备选餐食，提示人工确认原料。
    inspect(text, { words }) {
      const avoid = text.match(/忌口:([^\n。]+)/)?.[1],
        choices = text.match(/备选餐食:([^\n。]+)/)?.[1];
      if (avoid && choices) {
        const bad = words(choices).filter((x) => words(avoid).some((y) => x.includes(y)));
        if (bad.length) return "菜名含忌口词：" + bad.join("、") + "。请逐项向餐厅核实原料和交叉接触。";
      }
    },
  },
  {
    title: "儿童身高门槛",
    goal: "按输入的游乐项目高度线提示哪些孩子需另排活动",
    sample: "最低身高120厘米，小雨身高112厘米，小禾身高135厘米",
    // 按输入的游乐项目高度线提示哪些孩子需另排活动。
    inspect(text, { read, all }) {
      const min = read(text, /最低身高(\d+)厘米/);
      if (min) {
        const short = all(text, /(?:^|[,\n])\s*([一-龥]{1,6})身高(\d+)厘米/g).filter(
          ([name, h]) => name !== "最低" && +h < min,
        );
        if (short.length)
          return (
            short.map(([name, h]) => name + "还差 " + (min - +h) + " 厘米").join("，") + "，建议安排替代体验。"
          );
      }
    },
  },
  {
    title: "婴儿车通行宽度",
    goal: "比较推车展开宽度与途中最窄门宽并提示是否需要折叠",
    sample: "推车宽65厘米，最窄门宽60厘米",
    // 比较推车展开宽度与途中最窄门宽并提示是否需要折叠。
    inspect(text, { read }) {
      const w = read(text, /推车宽(\d+)厘米/),
        limit = read(text, /最窄门宽(\d+)厘米/);
      if (w && limit)
        return w > limit
          ? "展开超过门宽 " + (w - limit) + " 厘米，请找无障碍入口或核实折叠通行条件。"
          : "静态余量 " + (limit - w) + " 厘米，还需核实转弯和台阶。";
    },
  },
  {
    title: "分组漏派与重派",
    goal: "对照成员名单和分队记录找出落单或同时分到多队的人",
    sample: "全员：甲 乙 丙\n红队成员：甲 乙\n蓝队成员：乙",
    // 对照成员名单和分队记录找出落单或同时分到多队的人。
    inspect(text, { uniq, words, all }) {
      const names = text.match(/全员:([^\n。]+)/)?.[1],
        teams = all(text, /队成员:([^\n。]+)/g)
          .flat()
          .flatMap(words);
      if (names && teams.length) {
        const absent = words(names).filter((x) => !teams.includes(x)),
          more = uniq(teams.filter((x, i) => teams.indexOf(x) !== i)),
          unknown = uniq(teams.filter((x) => !words(names).includes(x)));
        return [
          "漏派 " + (absent.join("、") || "无"),
          "重复 " + (more.join("、") || "无"),
          "名单外 " + (unknown.join("、") || "无"),
        ].join("，");
      }
    },
  },
  {
    title: "集合迟到负担",
    goal: "根据各人预计到达时间累计全队等待，建议最早齐聚时刻",
    sample: "小青到达09:10，林到达09:30，金到达09:20",
    // 根据各人预计到达时间累计全队等待，建议最早齐聚时刻。
    inspect(text, { minutes, clock, sum, all }) {
      const arrivals = all(text, /到达\s*(\d{1,2}:\d\d)/g)
        .flat()
        .map(minutes);
      if (arrivals.length > 1) {
        const end = Math.max(...arrivals);
        return (
          "按同一天抵达，最早 " + clock(end) + " 齐聚，合计等待 " + sum(arrivals.map((t) => end - t)) + " 人分钟。"
        );
      }
    },
  },
  {
    title: "多人步速协调",
    goal: "按成员步速下限调整同路段共同行走时间",
    sample: "步行3公里，甲步速5公里每小时，乙步速3公里每小时",
    // 按成员步速下限调整同路段共同行走时间。
    inspect(text, { read, all }) {
      const dist = read(text, /步行(\d+(?:\.\d+)?)公里/),
        speeds = all(text, /步速(\d+(?:\.\d+)?)公里每小时/g)
          .flat()
          .map(Number);
      if (dist && speeds.length > 1 && Math.min(...speeds) > 0)
        return "按最慢成员，一起走至少 " + Math.ceil((dist / Math.min(...speeds)) * 60) + " 分钟，未计休息。";
    },
  },
  {
    title: "意见交集与分歧",
    goal: "从每人想去的清单中找出全员共同项和可拆队选项",
    sample: "小青想去：古桥 茶园\n林想去：茶园 博物馆",
    // 从每人想去的清单中找出全员共同项和可拆队选项。
    inspect(text, { uniq, words, all }) {
      const lists = all(text, /想去:([^\n。]+)/g)
        .flat()
        .map(words);
      if (lists.length > 1) {
        const places = uniq(lists.flat()),
          shared = places.filter((x) => lists.every((row) => row.includes(x)));
        return (
          "全员都想去 " +
          (shared.join("、") || "暂无") +
          "，可分组游览 " +
          (places.filter((x) => !shared.includes(x)).join("、") || "无") +
          "。"
        );
      }
    },
  },
];
