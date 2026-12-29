import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "记录日 地名 同游 心情分 画面 感受";
function parseRows(text: string, { grid, ordinal }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (cells.length !== 6 || !/^\d{1,7}$/.test(cells[3]) || +cells[3] <= 0) return;
    rows.push({
      day: ordinal(cells[0]),
      place: cells[1],
      friends: cells[2].split("、"),
      score: +cells[3],
      scene: cells[4],
      note: cells[5],
    });
  }
  return rows;
}

/** 旅行记录。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "每天一幕",
    goal: "按日选出心情分最高的画面，串成手记目录",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 按日选出心情分最高的画面，串成手记目录。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { iso } = tools;
      const days = [...new Set(rows.map((x) => x.day))].sort((a, b) => a - b);
      return days
        .map((d) => {
          const x = rows.filter((y) => y.day === d).sort((a, b) => b.score - a.score)[0];
          return iso(d) + " " + x.scene + " · " + x.note;
        })
        .join("；");
    },
  },
  {
    title: "重逢地点今昔",
    goal: "比较同一地点首次和最后一次记录的感受与时间距离",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 比较同一地点首次和最后一次记录的感受与时间距离。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      return (
        uniq(rows.map((x) => x.place))
          .flatMap((k) => {
            const visits = rows.filter((x) => x.place === k).sort((a, b) => a.day - b.day);
            const a = visits[0],
              b = visits[visits.length - 1];
            return a.day < b.day ? [k + "相隔 " + (b.day - a.day) + " 天，从" + a.note + "到" + b.note] : [];
          })
          .join("；") || undefined
      );
    },
  },
  {
    title: "同游纪念册",
    goal: "为每位同伴提取其参加过的地点和共同画面",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 为每位同伴提取其参加过的地点和共同画面。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      return uniq(rows.flatMap((x) => x.friends))
        .map(
          (k) =>
            k +
            "的片段：" +
            rows
              .filter((x) => x.friends.includes(k))
              .map((x) => x.scene)
              .join("、"),
        )
        .join("；");
    },
  },
  {
    title: "心情转折点",
    goal: "按日期和录入顺序找出心情回升最大的一次转场",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 按日期和录入顺序找出心情回升最大的一次转场。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      rows.sort((a, b) => a.day - b.day);
      const peak = rows
        .slice(1)
        .map((x, i) => ({ from: rows[i].place, to: x.place, gain: x.score - rows[i].score }))
        .sort((a, b) => b.gain - a.gain)[0];
      if (peak?.gain > 0)
        return "从" + peak.from + "到" + peak.to + "上升 " + peak.gain + " 分，可以补写变化原因。";
    },
  },
  {
    title: "旅途首尾对照",
    goal: "把最早和最晚的画面写成回忆开头与收尾",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 把最早和最晚的画面写成回忆开头与收尾。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      rows.sort((a, b) => a.day - b.day);
      const a = rows[0],
        b = rows[rows.length - 1];
      if (rows.length > 1)
        return (
          "从" +
          a.place +
          "的" +
          a.scene +
          "，到" +
          b.place +
          "的" +
          b.scene +
          "，这一路由" +
          a.note +
          "走到了" +
          b.note +
          "。"
        );
    },
  },
  {
    title: "共同出镜日",
    goal: "找出全员都参与的场景供合辑封面挑选",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 找出全员都参与的场景供合辑封面挑选。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const group = uniq(rows.flatMap((x) => x.friends));
      const shared = rows.filter((x) => group.every((name) => x.friends.includes(name)));
      return shared.length
        ? "共同回忆：" + shared.map((x) => x.scene).join("、")
        : "未找到所有同伴一起参与的片段。";
    },
  },
  {
    title: "手记叙事三幕",
    goal: "按时间顺序挑选开头、情绪峰值和结局，避免三个位置重用同一条",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 按时间顺序挑选开头、情绪峰值和结局，避免三个位置重用同一条。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      rows.sort((a, b) => a.day - b.day);
      if (rows.length >= 3)
        return [rows[0], rows.slice(1, -1).sort((a, b) => b.score - a.score)[0], rows[rows.length - 1]]
          .map((x) => x.scene)
          .join(" → ");
    },
  },
  {
    title: "同伴回忆问答",
    goal: "从独特画面生成各一题地点回想题，排除多个地点都出现的画面",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 从独特画面生成各一题地点回想题，排除多个地点都出现的画面。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const scenes = uniq(rows.map((x) => x.scene)).filter(
        (k) => uniq(rows.filter((x) => x.scene === k).map((x) => x.place)).length === 1,
      );
      if (scenes.length)
        return (
          scenes.map((k, i) => i + 1 + ". 在哪里见到" + k + "？").join(" ") +
          " 答案依次是 " +
          scenes.map((k) => rows.find((x) => x.scene === k)?.place).join("、")
        );
    },
  },
  {
    title: "公开版旅途摘录",
    goal: "只摘录场景与感受，省略结构化日期、地点、评分和同伴字段",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 只摘录场景与感受，省略结构化日期、地点、评分和同伴字段。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      return (
        rows.map((x) => x.scene + " · " + x.note).join(" / ") + "。已略去独立身份与地点列，公开前请复查自由文字。"
      );
    },
  },
  {
    title: "低分回访清单",
    goal: "按低于个人本次平均分的片段生成具体复盘问题",
    sample:
      "记录日 地名 同游 心情分 画面 感受\n2027-04-10 湖畔 青、林 8 风吹水面 松弛\n2027-04-10 老街 林 6 石板路 热闹\n2027-04-11 湖畔 青 9 雨后晚霞 惊喜\n2027-04-13 车站 青、林 7 末班车 不舍",
    // 按低于个人本次平均分的片段生成具体复盘问题。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum } = tools;
      const avg = sum(rows.map((x) => x.score)) / rows.length;
      const low = rows.filter((x) => x.score < avg);
      if (low.length)
        return low.map((x) => x.place + "的" + x.scene + "让你觉得" + x.note + "，下次想改变什么？").join(" ");
    },
  },
];
