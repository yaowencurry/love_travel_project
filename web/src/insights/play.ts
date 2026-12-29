import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "关卡 地点 主题 分数 完成人";
function parseRows(text: string, { grid }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (cells.length !== 5 || !/^\d{1,7}$/.test(cells[3]) || +cells[3] <= 0) return;
    rows.push({ name: cells[0], place: cells[1], topic: cells[2], points: +cells[3], team: cells[4].split("、") });
  }
  return rows;
}

/** 旅途玩法。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "合作积分赛",
    goal: "把多人完成的关卡积分平分，独立关卡全额累计再排名",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 把多人完成的关卡积分平分，独立关卡全额累计再排名。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round, uniq } = tools;
      const players = uniq(rows.flatMap((x) => x.team)).filter((k) => k !== "待挑战");
      if (players.length)
        return (
          "合作分平分：" +
          players
            .map((k) => ({
              k,
              p: sum(rows.filter((x) => x.team.includes(k)).map((x) => x.points / uniq(x.team).length)),
            }))
            .sort((a, b) => b.p - a.p)
            .map((x) => x.k + " " + round(x.p) + " 分")
            .join("、")
        );
    },
  },
  {
    title: "区域通关印章",
    goal: "收集全部关卡完成的区域印章并标记还差几项",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 收集全部关卡完成的区域印章并标记还差几项。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      return uniq(rows.map((x) => x.place))
        .map((k) => {
          const todo = rows.filter((x) => x.place === k && x.team.includes("待挑战"));
          return k + (todo.length ? "还差 " + todo.length + " 项" : "已集齐");
        })
        .join("、");
    },
  },
  {
    title: "玩家图鉴缺页",
    goal: "按主题给每位玩家生成尚未涉足的图鉴页",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 按主题给每位玩家生成尚未涉足的图鉴页。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const topics = uniq(rows.map((x) => x.topic));
      return (
        uniq(rows.flatMap((x) => x.team))
          .filter((p) => p !== "待挑战")
          .map(
            (p) =>
              p +
              "还差" +
              (topics.filter((t) => !rows.some((x) => x.team.includes(p) && x.topic === t)).join("、") || "无"),
          )
          .join("；") || undefined
      );
    },
  },
  {
    title: "旅行闯关接力",
    goal: "待挑战任务优先交给已参与次数少且未体验过该主题的人",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 待挑战任务优先交给已参与次数少且未体验过该主题的人。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const players = uniq(rows.flatMap((x) => x.team))
        .filter((k) => k !== "待挑战")
        .map((k) => ({ k, n: rows.filter((x) => x.team.includes(k)).length }));
      if (!players.length) return;
      return (
        rows
          .filter((x) => x.team.includes("待挑战"))
          .map((x) => {
            const score = (p: (typeof players)[number]) =>
              p.n + Number(rows.some((y) => y.team.includes(p.k) && x.topic === y.topic)) * 100;
            const best = players.sort((a, b) => score(a) - score(b))[0];
            best.n++;
            return x.name + "交给" + best.k;
          })
          .join("，") || undefined
      );
    },
  },
  {
    title: "最佳组队默契",
    goal: "统计两人共同完成不同任务的次数，列出所有同分搭档",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 统计两人共同完成不同任务的次数，列出所有同分搭档。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const players = uniq(rows.flatMap((x) => x.team)).filter((k) => k !== "待挑战");
      const pairs = players.flatMap((p, i) =>
        players
          .slice(i + 1)
          .map((q) => ({ p, q, n: rows.filter((x) => x.team.includes(p) && x.team.includes(q)).length })),
      );
      const high = Math.max(...pairs.map((x) => x.n));
      if (high > 0)
        return pairs
          .filter((x) => x.n === high)
          .map((x) => x.p + "和" + x.q + "一起完成 " + x.n + " 关")
          .slice(0, 8)
          .join("，");
    },
  },
  {
    title: "连胜回放",
    goal: "按关卡顺序计算个人最长连续参与纪录，未完成关打断连胜",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 按关卡顺序计算个人最长连续参与纪录，未完成关打断连胜。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      return (
        uniq(rows.flatMap((x) => x.team))
          .filter((k) => k !== "待挑战")
          .map((k) => {
            let best = 0,
              streak = 0;
            for (const x of rows) {
              streak = x.team.includes(k) ? streak + 1 : 0;
              best = Math.max(best, streak);
            }
            return k + "连胜 " + best + " 关";
          })
          .join("、") || undefined
      );
    },
  },
  {
    title: "旅行彩蛋线索",
    goal: "从未解锁任务生成地点首字和主题提示，保留谜底",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 从未解锁任务生成地点首字和主题提示，保留谜底。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const pending = rows.filter((x) => x.team.includes("待挑战"));
      if (pending.length)
        return (
          "下一轮先猜地点：" +
          pending.map((x) => Array.from(x.place)[0] + "… · " + x.topic + " · " + x.points + " 分").join("；")
        );
    },
  },
  {
    title: "全员共创相册",
    goal: "按已完成任务生成地点、参与人和建议相册小标题",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 按已完成任务生成地点、参与人和建议相册小标题。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      return (
        rows
          .filter((x) => !x.team.includes("待挑战"))
          .map((x) => x.place + "｜" + x.name + " · " + x.team.join("与"))
          .join("；") || undefined
      );
    },
  },
  {
    title: "下一站冲分",
    goal: "找出未完成关卡总分最高的区域和最有价值的一关",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 找出未完成关卡总分最高的区域和最有价值的一关。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, uniq } = tools;
      const remaining = rows.filter((x) => x.team.includes("待挑战"));
      const best = uniq(remaining.map((x) => x.place))
        .map((k) => ({ k, total: sum(remaining.filter((x) => x.place === k).map((x) => x.points)) }))
        .sort((a, b) => b.total - a.total)[0];
      if (best)
        return (
          best.k +
          "还可拿 " +
          best.total +
          " 分，优先挑战" +
          remaining.filter((x) => x.place === best.k).sort((a, b) => b.points - a.points)[0].name +
          "。"
        );
    },
  },
  {
    title: "个人独家成就",
    goal: "找出只有一人完成的挑战并授予对应主题称号",
    sample:
      "关卡 地点 主题 分数 完成人\n找桥 西湖 建筑 5 青、林\n听雨 西湖 声音 7 林\n寻猫 老街 动物 4 青\n拍窗 老街 建筑 8 待挑战\n寻钟 城楼 声音 3 待挑战",
    // 找出只有一人完成的挑战并授予对应主题称号。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      return (
        rows
          .filter((x) => x.team.length === 1 && x.team[0] !== "待挑战")
          .map((x) => x.team[0] + "独家完成" + x.name + "，获得「" + x.topic + "发现者」")
          .join("；") || undefined
      );
    },
  },
];
