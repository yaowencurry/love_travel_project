import type { Lens } from "./core";

/** 交通核对。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "接驳站名不一致",
    goal: "从票面文字找出到达和下一程出发不是同一车站的换站风险",
    sample: "到达站：上海虹桥，接续站：上海南",
    // 从票面文字找出到达和下一程出发不是同一车站的换站风险。
    inspect(text, {}) {
      const m = text.match(/到达站:\s*([^\s,。]+)[,\s]+接续站:\s*([^\s,。]+)/);
      if (m && m[1] !== m[2]) return m[1] + " 到 " + m[2] + " 可能需要换站，请预留跨站交通和安检时间。";
    },
  },
  {
    title: "线路断点核查",
    goal: "从分段路线中发现上一段终点和下一段起点不衔接",
    sample: "上海→杭州\n绍兴→宁波",
    // 从分段路线中发现上一段终点和下一段起点不衔接。
    inspect(text, { all }) {
      const legs = all(text, /^([^→\n]{1,20})→([^→\n]{1,20})$/gm);
      const gaps = legs
        .slice(1)
        .flatMap(([a], i) =>
          legs[i][1].trim() === a.trim() ? [] : [legs[i][1].trim() + "到" + a.trim() + "缺一段"],
        );
      if (gaps.length) return gaps.join("，") + "，请补上衔接方式。";
    },
  },
  {
    title: "识别重复折返",
    goal: "找出途经点序列中连续走回上一站的路段",
    sample: "途经：车站 老城 车站 海边",
    // 找出途经点序列中连续走回上一站的路段。
    inspect(text, { words }) {
      const row = text.match(/途经:([^\n。]+)/)?.[1];
      if (row) {
        const chain = words(row),
          back = chain.flatMap((v, i) =>
            i > 1 && v === chain[i - 2] && v !== chain[i - 1] ? [chain.slice(i - 2, i + 1).join("→")] : [],
          );
        if (back.length) return "发现原路折返 " + back.join("，") + "，如非取行李可尝试合并同区行程。";
      }
    },
  },
  {
    title: "末段步行余量",
    goal: "扣除车站步行和检票提前量，计算下车后可用的缓冲",
    sample: "下车09:00，步行18分钟，发车09:25，提前10分钟停检",
    // 扣除车站步行和检票提前量，计算下车后可用的缓冲。
    inspect(text, { minutes }) {
      const m = text.match(/下车(\d{1,2}:\d\d),步行(\d+)分钟,发车(\d{1,2}:\d\d),提前(\d+)分钟停检/);
      if (m) {
        const left = minutes(m[3]) - minutes(m[1]) - +m[2] - +m[4];
        return (
          "按同日停检时间，" +
          (left <= 0 ? "还缺 " + -left + " 分钟，建议改晚班车。" : "步行后剩 " + left + " 分钟办理检票。")
        );
      }
    },
  },
  {
    title: "航站楼往返",
    goal: "识别转机航站楼变化，按接驳间隔估计最坏等待后的余量",
    sample: "抵达T1，转机T3，转机90分钟，摆渡每20分钟，车程25分钟",
    // 识别转机航站楼变化，按接驳间隔估计最坏等待后的余量。
    inspect(text, {}) {
      const m = text.match(/抵达(T\d+),转机(T\d+),转机(\d+)分钟,摆渡每(\d+)分钟,车程(\d+)分钟/);
      if (m && m[1] !== m[2]) {
        const gap = +m[3] - +m[4] - +m[5];
        return (
          "跨航站楼按等一班车估算，" +
          (gap > 0 ? "仅余 " + gap + " 分钟" : "时间不足") +
          "，尚未计入行李、安检和登机截止。"
        );
      }
    },
  },
  {
    title: "跨夜卧铺核算",
    goal: "识别夜间发车次晨到达的时长并提示核实首晚住宿",
    sample: "夜车22:45开，次日06:15到",
    // 识别夜间发车次晨到达的时长并提示核实首晚住宿。
    inspect(text, { minutes }) {
      const m = text.match(/夜车(\d{1,2}:\d\d)开,次日(\d{1,2}:\d\d)到/);
      if (m) {
        const t = 1440 + minutes(m[2]) - minutes(m[1]);
        return (
          "按同一时区在途 " + Math.floor(t / 60) + " 小时 " + (t % 60) + " 分钟，核实是否仍需订出发当晚住宿。"
        );
      }
    },
  },
  {
    title: "返程出发倒计时",
    goal: "从返程车次、行李寄存和路程倒推最后离开景点的时间",
    sample: "返程15:40，取行李20分钟，去车站35分钟，进站30分钟",
    // 从返程车次、行李寄存和路程倒推最后离开景点的时间。
    inspect(text, { minutes, clock, sum }) {
      const m = text.match(/返程(\d{1,2}:\d\d),取行李(\d+)分钟,去车站(\d+)分钟,进站(\d+)分钟/);
      if (m) return "建议最迟 " + clock(minutes(m[1]) - sum(m.slice(2).map(Number))) + " 离开景点，另留堵车余量。";
    },
  },
  {
    title: "联票与单票",
    goal: "比较点对点分段购票和联程票，公开节省额及衔接取舍",
    sample: "分段票价 135 65 80，联票260元",
    // 比较点对点分段购票和联程票，公开节省额及衔接取舍。
    inspect(text, { sum, words }) {
      const row = text.match(/分段票价\s*([\d ]+),联票(\d+)元/);
      if (row) {
        const d = sum(words(row[1]).map(Number)) - +row[2];
        return (
          (d === 0 ? "同价" : (d > 0 ? "联票" : "分段票") + "便宜 " + Math.abs(d) + " 元") +
          "，请另核退改和误车保护。"
        );
      }
    },
  },
  {
    title: "多人拼车临界价",
    goal: "结合车型容量和人均公共交通费用反推每车可接受的最高价格",
    sample: "7人同行，每车坐4人，地铁每人35元",
    // 结合车型容量和人均公共交通费用反推每车可接受的最高价格。
    inspect(text, {}) {
      const m = text.match(/(\d+)人同行,每车坐(\d+)人,地铁每人(\d+)元/);
      if (m && +m[2] && +m[1]) {
        const count = Math.ceil(+m[1] / +m[2]);
        return (
          "需 " +
          count +
          " 辆车，每车不高于 " +
          Math.floor((+m[1] * +m[3] * 100) / count) / 100 +
          " 元才不贵于地铁，另核行李空间。"
        );
      }
    },
  },
  {
    title: "车票区间覆盖",
    goal: "核对通票可用区段与实际停靠点并列出额外购票段",
    sample: "通票沿线：上海 嘉兴 杭州\n乘车路线：嘉兴 杭州 绍兴",
    // 核对通票可用区段与实际停靠点并列出额外购票段。
    inspect(text, { words }) {
      const p = text.match(/通票沿线:([^\n。]+)/)?.[1],
        r = text.match(/乘车路线:([^\n。]+)/)?.[1];
      if (p && r) {
        const line = words(p),
          stops = words(r),
          out = stops
            .slice(1)
            .flatMap((v, i) => (line.includes(v) && line.includes(stops[i]) ? [] : [stops[i] + "→" + v]));
        if (out.length) return "以下路段含通票外站点，请另核车票：" + out.join("、");
      }
    },
  },
];
