import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "活动 原定 时长 延误 最迟结束 必去 优先分";
function parseRows(text: string, { grid, minutes }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 7 ||
      !/^\d{1,7}$/.test(cells[2]) ||
      +cells[2] <= 0 ||
      !/^\d{1,7}$/.test(cells[3]) ||
      !["是", "否"].includes(cells[5]) ||
      !/^\d{1,7}$/.test(cells[6]) ||
      +cells[6] <= 0
    )
      return;
    rows.push({
      name: cells[0],
      start: minutes(cells[1]),
      duration: +cells[2],
      delay: +cells[3],
      deadline: minutes(cells[4]),
      required: cells[5],
      score: +cells[6],
    });
  }
  return rows;
}

/** 变更与恢复。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "延误后自动取舍",
    goal: "在固定顺序和每站最迟结束限制下，保留必去项并动态规划最大偏好分",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 在固定顺序和每站最迟结束限制下，保留必去项并动态规划最大偏好分。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      let states = [{ at: 0, score: 0, names: [] as string[] }];
      for (const x of rows) {
        const next = states
          .map((p) => ({
            at: Math.max(p.at, x.start + x.delay) + x.duration,
            score: p.score + x.score,
            names: [...p.names, x.name],
          }))
          .filter((p) => p.at <= x.deadline);
        const pool = (x.required === "是" ? next : next.concat(states)).sort(
          (a, b) => a.at - b.at || b.score - a.score,
        );
        let high = -1;
        states = pool.filter((p) => {
          if (p.score <= high) return false;
          high = p.score;
          return true;
        });
      }
      const best = states.sort((a, b) => b.score - a.score)[0];
      return best
        ? "按延误后的最早开场，保留 " + best.names.join("、") + "，合计 " + best.score + " 分。"
        : "必去项也无法全部按时完成，先改约。";
    },
  },
  {
    title: "必去项安全余量",
    goal: "只保留不能取消的活动，逆推各自的最晚可开场时刻",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 只保留不能取消的活动，逆推各自的最晚可开场时刻。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      let latest = 1440;
      const result: string[] = [];
      for (const x of rows.filter((x) => x.required === "是").reverse()) {
        latest = Math.min(x.deadline, latest) - x.duration;
        result.unshift(x.name + "最迟 " + clock(latest) + (x.start + x.delay > latest ? "，已不可行" : ""));
      }
      return result.join("；") || undefined;
    },
  },
  {
    title: "单项取消解围",
    goal: "试算每个可选项单独取消能否让剩余所有活动守时",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 试算每个可选项单独取消能否让剩余所有活动守时。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const drops = rows
        .filter((x) => x.required === "否" && x.delay >= 0)
        .filter((remove) => {
          let t = 0;
          return rows
            .filter((x) => x !== remove)
            .every((x) => {
              t = Math.max(t, x.start + x.delay) + x.duration;
              return t <= x.deadline;
            });
        });
      if (drops.length)
        return "若需少排一项，可取消 " + drops.map((x) => x.name).join(" 或 ") + "，其余均可守时。";
    },
  },
  {
    title: "恢复顺序建议",
    goal: "每次在已开放活动中优先处理最早截止项，标出仍需改约的项目",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 每次在已开放活动中优先处理最早截止项，标出仍需改约的项目。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const pool = rows.slice(),
        plan: string[] = [];
      let t = 0;
      while (pool.length) {
        t = Math.max(t, Math.min(...pool.map((x) => x.start + x.delay)));
        const x = pool.filter((x) => x.start + x.delay <= t).sort((a, b) => a.deadline - b.deadline)[0];
        plan.push(clock(t) + " " + x.name + (t + x.duration > x.deadline ? "需改约" : ""));
        t += x.duration;
        pool.splice(pool.indexOf(x), 1);
      }
      return "先到期先处理：" + plan.join("，");
    },
  },
  {
    title: "可挪用空档",
    goal: "计算上一站延误被下一站空档吸收了多少分钟",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 计算上一站延误被下一站空档吸收了多少分钟。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      let t = 0,
        planned = 0;
      const absorbed: string[] = [];
      for (const x of rows) {
        const a = Math.min(Math.max(0, t - planned), Math.max(0, x.start - planned));
        if (a > 0) absorbed.push(x.name + "前吸收 " + a + " 分钟");
        t = Math.max(t, x.start + x.delay) + x.duration;
        planned = Math.max(planned, x.start) + x.duration;
      }
      return absorbed.join("；") || undefined;
    },
  },
  {
    title: "最少压缩分钟",
    goal: "在不改变开场下限的前提下，给出首个无法按时结束的活动需压缩的分钟数",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 在不改变开场下限的前提下，给出首个无法按时结束的活动需压缩的分钟数。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      let t = 0;
      for (const x of rows) {
        t = Math.max(t, x.start + x.delay) + x.duration;
        if (t > x.deadline)
          return t - x.duration >= x.deadline
            ? x.name + "需另改时段"
            : x.name + "至少压缩 " + (t - x.deadline) + " 分钟才能赶上截止。";
      }
    },
  },
  {
    title: "无延误基线",
    goal: "对比有无延误时的最终离开时间，区分原排程问题和现场变化",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 对比有无延误时的最终离开时间，区分原排程问题和现场变化。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const end = (delayed: boolean) =>
        rows.reduce((t, x) => Math.max(t, x.start + (delayed ? x.delay : 0)) + x.duration, 0);
      return (
        "全保留且暂不考虑截止，收尾推迟 " +
        (end(true) - end(false)) +
        " 分钟，从 " +
        clock(end(false)) +
        " 变为 " +
        clock(end(true)) +
        "。"
      );
    },
  },
  {
    title: "改约联络顺序",
    goal: "筛选需要联系的逾期项目并优先排必去且最先到期的项目",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 筛选需要联系的逾期项目并优先排必去且最先到期的项目。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      let cursor = 0;
      const missed = rows
        .filter((x) => {
          cursor = Math.max(cursor, x.start + x.delay) + x.duration;
          return cursor > x.deadline;
        })
        .sort((a, b) => Number(b.required === "是") - Number(a.required === "是") || a.deadline - b.deadline);
      if (missed.length)
        return (
          "先联系 " +
          missed.map((x) => x.name + "（原截止 " + clock(x.deadline) + "）").join(" → ") +
          "，请自行确认改约。"
        );
    },
  },
  {
    title: "按时长寻找替换对",
    goal: "在同一列表里找能放进原可选时段的更高优先级项目",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 在同一列表里找能放进原可选时段的更高优先级项目。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const swap = rows
        .filter((x) => x.required === "否")
        .flatMap((x) =>
          rows
            .filter(
              (y) =>
                y !== x &&
                y.required === "否" &&
                y.score > x.score &&
                Math.max(x.start, y.start + y.delay) + y.duration <= Math.min(y.deadline, x.start + x.duration),
            )
            .map((y) => x.name + "时段可换" + y.name),
        );
      return swap.length ? swap.slice(0, 6).join("、") : "按各自最早可用时间，暂无可直接替换的高分可选项。";
    },
  },
  {
    title: "锁定项目间隙",
    goal: "只安排必去项后标注两站之间可支配的真实时间",
    sample:
      "活动 原定 时长 延误 最迟结束 必去 优先分\n登塔 09:00 60 35 11:00 否 3\n剧场 10:10 60 0 11:20 是 9\n花园 11:20 40 0 12:30 否 5\n午餐 12:00 50 10 13:00 是 8",
    // 只安排必去项后标注两站之间可支配的真实时间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      let end = 0;
      const gaps: string[] = [];
      for (const x of rows.filter((x) => x.required === "是")) {
        const start = Math.max(end, x.start + x.delay);
        if (end && start > end) gaps.push(clock(end) + "–" + clock(start) + " 可安排 " + (start - end) + " 分钟");
        end = start + x.duration;
        if (end > x.deadline) return "必去项存在冲突，请先改约。";
      }
      return gaps.join("；") || undefined;
    },
  },
];
