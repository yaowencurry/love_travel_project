import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型";
function parseRows(text: string, { grid }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 7 ||
      !/^\d{1,7}$/.test(cells[1]) ||
      +cells[1] <= 0 ||
      !/^\d{1,7}$/.test(cells[2]) ||
      !/^\d{1,7}$/.test(cells[3]) ||
      +cells[3] <= 0 ||
      !/^\d{1,7}$/.test(cells[4]) ||
      +cells[4] <= 0 ||
      !["横", "竖"].includes(cells[5])
    )
      return;
    rows.push({
      name: cells[0],
      length: +cells[1],
      start: +cells[2],
      end: +cells[3],
      fps: +cells[4],
      orientation: cells[5],
      kind: cells[6],
    });
  }
  return rows;
}

/** 影像制作。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "剪辑入出点核查",
    goal: "检查出点越界、入出点倒置和素材尾部用尽的问题",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 检查出点越界、入出点倒置和素材尾部用尽的问题。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const bad = rows.filter((x) => x.start >= x.end || x.end > x.length);
      return bad.length
        ? "需重设剪辑范围：" + bad.map((x) => x.name).join("、")
        : rows.length + " 段均在素材范围内。";
    },
  },
  {
    title: "粗剪时间轴",
    goal: "由每段入出点累计计算成片各章开始时间",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 由每段入出点累计计算成片各章开始时间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      let t = 0;
      if (rows.every((x) => x.end > x.start && x.end <= x.length))
        return (
          rows
            .map((x) => {
              const start = t;
              t += x.end - x.start;
              return x.name + "从第 " + start + " 秒开始";
            })
            .join("；") +
          "，共 " +
          t +
          " 秒。"
        );
    },
  },
  {
    title: "慢镜头扩时",
    goal: "对高帧率镜头采用三十帧逐帧回放，估算延长的片长",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 对高帧率镜头采用三十帧逐帧回放，估算延长的片长。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const slow = rows.filter((x) => x.fps > 30 && x.end > x.start);
      if (slow.length)
        return (
          slow.map((x) => x.name).join("、") +
          "按 30 帧逐帧回放可延长 " +
          round(sum(slow.map((x) => (x.end - x.start) * (x.fps / 30 - 1)))) +
          " 秒。"
        );
    },
  },
  {
    title: "横竖版选材",
    goal: "统计可直接用于各画幅的片长并给出减少裁切的发布方向",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 统计可直接用于各画幅的片长并给出减少裁切的发布方向。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum } = tools;
      const seconds = (dir: string) => sum(rows.filter((x) => x.orientation === dir).map((x) => x.end - x.start)),
        h = seconds("横"),
        v = seconds("竖");
      return (
        "横版 " +
        h +
        " 秒，竖版 " +
        v +
        " 秒，" +
        (h === v ? "两版等长" : h > v ? "优先做横版" : "优先做竖版") +
        "。"
      );
    },
  },
  {
    title: "转场余帧",
    goal: "按相邻素材出点后的尾料和下一镜头前料计算能做的等长双边叠化",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 按相邻素材出点后的尾料和下一镜头前料计算能做的等长双边叠化。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      if (rows.length > 1 && rows.every((x) => x.end > x.start && x.length >= x.end))
        return rows
          .slice(1)
          .map(
            (x, i) =>
              rows[i].name +
              "接" +
              x.name +
              "每侧最多 " +
              Math.min(rows[i].length - rows[i].end, x.start) +
              " 秒素材余量",
          )
          .join("；");
    },
  },
  {
    title: "素材利用率",
    goal: "比较每段实际采用比例，找到最适合再剪花絮的片段",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 比较每段实际采用比例，找到最适合再剪花絮的片段。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const spare = rows
        .map((x) => ({ name: x.name, t: x.length - x.end + x.start }))
        .sort((a, b) => b.t - a.t)[0];
      if (spare.t > 0)
        return (
          "花絮优先翻看" +
          spare.name +
          "剩 " +
          spare.t +
          " 秒，全片采用率 " +
          round((sum(rows.map((x) => x.end - x.start)) * 100) / sum(rows.map((x) => x.length))) +
          "%。"
        );
    },
  },
  {
    title: "景别比重",
    goal: "统计不同景别累计时长，提示剪辑时最少出现的景别",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 统计不同景别累计时长，提示剪辑时最少出现的景别。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, uniq } = tools;
      const types = uniq(rows.map((x) => x.kind))
        .map((k) => ({ k, n: sum(rows.filter((x) => x.kind === k).map((x) => x.end - x.start)) }))
        .sort((a, b) => a.n - b.n);
      return types[0].k + "仅 " + types[0].n + " 秒，可从剩余素材找同景别补充。";
    },
  },
  {
    title: "节拍对齐",
    goal: "按每两秒一个剪辑点，指出哪些片段应微调出点",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 按每两秒一个剪辑点，指出哪些片段应微调出点。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const off = rows.filter((x) => (x.end - x.start) % 2 === 1 && x.end - x.start > 1);
      if (off.length)
        return "按两秒一拍向前对齐：" + off.map((x) => x.name + "出点改到 " + (x.end - 1) + " 秒").join("、");
    },
  },
  {
    title: "片长上限压缩",
    goal: "按三十秒目标等比压缩每个镜头，用整秒余数分配尾差",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 按三十秒目标等比压缩每个镜头，用整秒余数分配尾差。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum } = tools;
      const total = sum(rows.map((x) => x.end - x.start));
      if (total <= 30 || rows.some((x) => x.end <= x.start)) return;
      let used = 0;
      return (
        "压到 30 秒：" +
        rows
          .map((x) => {
            const before = Math.round((used * 30) / total);
            used += x.end - x.start;
            const length = Math.round((used * 30) / total) - before;
            return x.name + (length ? " " + length + " 秒" : "略过");
          })
          .join("、")
      );
    },
  },
  {
    title: "帧号剪辑单",
    goal: "把秒级入出点换算为剪辑软件使用的零起始帧号区间",
    sample:
      "镜头 素材秒 入点秒 出点秒 帧率 画幅 镜头类型\n晨雾 60 8 15 30 横 远景\n老街 40 5 16 60 竖 中景\n小吃 32 1 6 30 竖 特写\n夜灯 55 4 14 60 横 远景",
    // 把秒级入出点换算为剪辑软件使用的零起始帧号区间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      if (rows.every((x) => x.end > x.start && x.end <= x.length))
        return (
          "按原帧率、首尾帧均含：" +
          rows.map((x) => x.name + " " + x.start * x.fps + "–" + (x.end * x.fps - 1) + " 帧").join("；")
        );
    },
  },
];
