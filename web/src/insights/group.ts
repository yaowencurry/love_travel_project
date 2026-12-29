import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "同伴 可到 离开 想去 不去 特长";
function parseRows(text: string, { grid, minutes }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (cells.length !== 6) return;
    rows.push({
      name: cells[0],
      start: minutes(cells[1]),
      end: minutes(cells[2]),
      likes: cells[3].split("、"),
      no: cells[4].split("、"),
      skills: cells[5].split("、"),
    });
  }
  return rows;
}

/** 同行协作。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "全员短会窗口",
    goal: "按最晚抵达和最早离开寻找全员共同空档及卡点成员",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 按最晚抵达和最早离开寻找全员共同空档及卡点成员。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const late = rows.reduce((x, y) => (x.start > y.start ? x : y)),
        early = rows.reduce((x, y) => (x.end < y.end ? x : y));
      return late.start < early.end
        ? "共同空档 " +
            clock(late.start) +
            "–" +
            clock(early.end) +
            "，等" +
            late.name +
            "到齐，" +
            early.name +
            "先走。"
        : "全员无交集，建议分批。";
    },
  },
  {
    title: "分批到场名单",
    goal: "在每个时间边界输出实际在场的成员，支持交接任务",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 在每个时间边界输出实际在场的成员，支持交接任务。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const cuts = [...new Set(rows.flatMap((x) => [x.start, x.end]))].sort((a, b) => a - b);
      return cuts
        .slice(1)
        .map(
          (t, i) =>
            clock(cuts[i]) +
            "–" +
            clock(t) +
            " " +
            (rows
              .filter((x) => x.start <= cuts[i] && x.end >= t)
              .map((x) => x.name)
              .join("、") || "无人"),
        )
        .join("；");
    },
  },
  {
    title: "一票否决地点",
    goal: "找出既有人想去又有人明确拒绝的地点并分开安排",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 找出既有人想去又有人明确拒绝的地点并分开安排。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const blocked = uniq(rows.flatMap((x) => x.no)).filter(
        (k) => k !== "无" && rows.some((x) => x.likes.includes(k)),
      );
      if (blocked.length)
        return blocked
          .map(
            (k) =>
              k +
              "可由" +
              rows
                .filter((x) => x.likes.includes(k) && !x.no.includes(k))
                .map((x) => x.name)
                .join("、") +
              "单独去，" +
              rows
                .filter((x) => x.no.includes(k))
                .map((x) => x.name)
                .join("、") +
              "另选安排",
          )
          .join("；");
    },
  },
  {
    title: "最少站覆盖全员兴趣",
    goal: "从没人否决的地点里选尽量少的站照顾所有人至少一次",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 从没人否决的地点里选尽量少的站照顾所有人至少一次。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { uniq } = tools;
      const places = uniq(rows.flatMap((x) => x.likes)).filter((k) => !rows.some((x) => x.no.includes(k)));
      let remaining = rows.slice();
      const picks: string[] = [];
      while (remaining.length) {
        const score = (k: string) => remaining.filter((x) => x.likes.includes(k)).length;
        const best = places.sort((a, b) => score(b) - score(a))[0];
        if (!best || !score(best)) break;
        picks.push(best);
        remaining = remaining.filter((x) => !x.likes.includes(best));
      }
      return (
        "优先覆盖更多同伴：" +
        picks.join("、") +
        (remaining.length ? "；还需问 " + remaining.map((x) => x.name).join("、") : "，每人都有想去的站。")
      );
    },
  },
  {
    title: "关键特长备份",
    goal: "找出只有一人掌握的能力及其最晚可协助时间",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 找出只有一人掌握的能力及其最晚可协助时间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock, uniq } = tools;
      const skills = uniq(rows.flatMap((x) => x.skills)).filter((k) => k !== "无");
      const lone = skills.flatMap((k) => {
        const ready = rows.filter((x) => x.skills.includes(k));
        return ready.length === 1 ? [k + "仅" + ready[0].name + "可协助，" + clock(ready[0].end) + " 前交接"] : [];
      });
      if (lone.length) return lone.join("；");
    },
  },
  {
    title: "同好搭档游",
    goal: "按共同地点和两人时间交集生成可执行的搭档建议",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 按共同地点和两人时间交集生成可执行的搭档建议。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const pairs = rows.flatMap((x, i) =>
        rows.slice(i + 1).flatMap((y) => {
          const start = Math.max(x.start, y.start),
            end = Math.min(x.end, y.end),
            shared = x.likes.filter((k) => y.likes.includes(k) && !x.no.includes(k) && !y.no.includes(k));
          return shared.length && start < end
            ? [x.name + "与" + y.name + " " + clock(start) + "–" + clock(end) + " 去" + shared.join("、")]
            : [];
        }),
      );
      if (pairs.length) return pairs.slice(0, 10).join("；");
    },
  },
  {
    title: "最适合接力的人",
    goal: "按与其他同伴重叠的总时间寻找公共协调人",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 按与其他同伴重叠的总时间寻找公共协调人。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum } = tools;
      const best = rows
        .map((x) => ({
          x,
          t: sum(
            rows
              .filter((y) => y !== x)
              .map((y) => Math.max(0, Math.min(x.end, y.end) - Math.max(x.start, y.start))),
          ),
        }))
        .sort((a, b) => b.t - a.t)[0];
      if (best.t) return best.x.name + "可协调 " + best.t + " 人分钟，可请其代为交接。";
    },
  },
  {
    title: "独处时段",
    goal: "查出仅有一人留在现场的时间区段并点名提醒",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 查出仅有一人留在现场的时间区段并点名提醒。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock } = tools;
      const cuts = [...new Set(rows.flatMap((x) => [x.start, x.end]))].sort((a, b) => a - b);
      const solo = cuts.slice(1).flatMap((t, i) => {
        const present = rows.filter((x) => x.start <= cuts[i] && x.end >= t);
        return present.length === 1 ? [clock(cuts[i]) + "–" + clock(t) + " 仅" + present[0].name] : [];
      });
      if (solo.length) return "提前约好联络：" + solo.join("；");
    },
  },
  {
    title: "能力接班表",
    goal: "合并同特长成员的时段并找出交接间隙",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 合并同特长成员的时段并找出交接间隙。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { clock, uniq } = tools;
      return (
        uniq(rows.flatMap((x) => x.skills))
          .filter((k) => k !== "无")
          .map((k) => {
            const intervals: number[][] = [];
            for (const x of rows.filter((y) => y.skills.includes(k)).sort((a, b) => a.start - b.start)) {
              const last = intervals[intervals.length - 1];
              if (last && last[1] >= x.start) last[1] = Math.max(last[1], x.end);
              else intervals.push([x.start, x.end]);
            }
            return k + " " + intervals.map(([s, e]) => clock(s) + "–" + clock(e)).join("、");
          })
          .join("；") || undefined
      );
    },
  },
  {
    title: "同伴个人空闲卡",
    goal: "扣除全员活动区间，按人给出可自行安排的前后时间",
    sample:
      "同伴 可到 离开 想去 不去 特长\n青 09:00 15:00 湖、茶园 画廊 拍照、开车\n林 11:00 18:00 茶园、画廊 无 开车、翻译\n海 10:00 13:00 湖、夜市 无 拍照",
    // 扣除全员活动区间，按人给出可自行安排的前后时间。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const start = Math.max(...rows.map((x) => x.start)),
        end = Math.min(...rows.map((x) => x.end));
      if (start < end)
        return rows
          .map((x) => x.name + "提前 " + (start - x.start) + " 分钟，结束后 " + (x.end - end) + " 分钟")
          .join("；");
    },
  },
];
