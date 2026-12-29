import type { Lens } from "./core";

/** 识别含表头的整段数据。遇到错列或无效值整表停止，避免用残缺资料得出结论。 */
const heading = "任务 负责人 耗时分钟 前置 状态 预算元";
function parseRows(text: string, { grid }: Parameters<Lens["inspect"]>[1]) {
  const data = grid(text, heading);
  if (!data) return;
  const rows = [];
  for (const cells of data) {
    if (
      cells.length !== 6 ||
      !/^\d{1,7}$/.test(cells[2]) ||
      +cells[2] <= 0 ||
      !["待办", "已完成", "受阻"].includes(cells[4]) ||
      !/^\d{1,7}(?:\.\d{1,4})?$/.test(cells[5])
    )
      return;
    rows.push({
      name: cells[0],
      owner: cells[1],
      t: +cells[2],
      deps: cells[3].split("、"),
      state: cells[4],
      cost: +cells[5],
    });
  }
  return rows;
}

/** 规划交接。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "下一步自主拆解",
    goal: "按已完成依赖挑出现在可启动的工作并给出负责人",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 按已完成依赖挑出现在可启动的工作并给出负责人。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const done = rows.filter((x) => x.state === "已完成").map((x) => x.name);
      const ready = rows.filter((x) => x.state === "待办" && x.deps.every((k) => k === "无" || done.includes(k)));
      return ready.length
        ? ready.map((x) => x.owner + "先" + x.name + "（" + x.t + " 分钟）").join("，")
        : "没有可直接启动的待办，先核依赖或受阻状态。";
    },
  },
  {
    title: "交接断点清单",
    goal: "检查遗漏前置项、重复任务和自依赖",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 检查遗漏前置项、重复任务和自依赖。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const names = rows.map((x) => x.name);
      const bad = rows.filter(
        (x) =>
          names.indexOf(x.name) !== names.lastIndexOf(x.name) ||
          x.deps.some((d) => d === x.name || (d !== "无" && !names.includes(d))),
      );
      return bad.length
        ? "请核对依赖与重名：" + bad.map((x) => x.name).join("、")
        : "任务名无重复且前置名称完整，仍需检查循环依赖。";
    },
  },
  {
    title: "并行执行波次",
    goal: "每轮只启动前置已完成的任务，区分可并行、受阻和循环未解锁项",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 每轮只启动前置已完成的任务，区分可并行、受阻和循环未解锁项。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const done = new Set(["无", ...rows.filter((x) => x.state === "已完成").map((x) => x.name)]),
        waves: string[] = [];
      let pending = rows.filter((x) => x.state === "待办");
      while (pending.length) {
        const ready = pending.filter((x) => x.deps.every((d) => done.has(d)));
        if (!ready.length) break;
        waves.push("第 " + (waves.length + 1) + " 批 " + ready.map((x) => x.name).join("、"));
        ready.forEach((x) => done.add(x.name));
        pending = pending.filter((x) => !ready.includes(x));
      }
      const blocked = rows.filter((x) => !done.has(x.name));
      return (
        "假设人员可并行：" +
        waves.join("；") +
        (blocked.length ? "，暂缓 " + blocked.map((x) => x.name).join("、") : "")
      );
    },
  },
  {
    title: "前置耗时关键路径",
    goal: "忽略人力冲突，计算可推进部分的依赖最长路径和理论最短工期",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 忽略人力冲突，计算可推进部分的依赖最长路径和理论最短工期。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const ends = new Map<string, { t: number; names: string[] }>();
      ends.set("无", { t: 0, names: [] });
      for (const x of rows.filter((x) => x.state === "已完成")) ends.set(x.name, { t: 0, names: [] });
      for (let i = 0; i < rows.length; i++) {
        const next = rows.find((x) => x.state === "待办" && !ends.has(x.name) && x.deps.every((k) => ends.has(k)));
        if (!next) break;
        const latest = next.deps.map((k) => ends.get(k)!).sort((a, b) => b.t - a.t)[0];
        ends.set(next.name, { t: latest.t + next.t, names: [...latest.names, next.name] });
      }
      const best = [...ends.values()].sort((a, b) => b.t - a.t)[0];
      if (best.t)
        return "人力充足时，可解锁部分关键路径 " + best.names.join("→") + " " + best.t + " 分钟，未含受阻任务。";
    },
  },
  {
    title: "跨人交接通知",
    goal: "梳理每项跨成员依赖，生成给负责人的转交通知草稿",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 梳理每项跨成员依赖，生成给负责人的转交通知草稿。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const notes = rows
        .filter((x) => x.state !== "已完成")
        .flatMap((x) =>
          rows
            .filter((y) => x.deps.includes(y.name) && x.owner !== y.owner && y.state !== "已完成")
            .map((y) => y.owner + "完成" + y.name + "后通知" + x.owner + "处理" + x.name),
        );
      if (notes.length) return "待转告，尚未发送：" + notes.join("；");
    },
  },
  {
    title: "阻塞传播排查",
    goal: "由显式受阻项递推受影响的下游任务，避免无效催办",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 由显式受阻项递推受影响的下游任务，避免无效催办。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const stops = rows.filter((x) => x.state === "受阻").map((x) => x.name),
        held = new Set(stops);
      if (!stops.length) return;
      for (let i = 0; i < rows.length; i++) {
        const before = held.size;
        for (const x of rows) if (x.state === "待办" && x.deps.some((d) => held.has(d))) held.add(x.name);
        if (before === held.size) break;
      }
      return (
        "受阻源 " +
        stops.join("、") +
        "，连带影响 " +
        ([...held].filter((k) => !stops.includes(k)).join("、") || "暂无") +
        "。"
      );
    },
  },
  {
    title: "负责人时间冲突",
    goal: "把每人待办任务按串行所需分钟排序，找出总工时最长的成员",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 把每人待办任务按串行所需分钟排序，找出总工时最长的成员。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, uniq } = tools;
      const assignments = uniq(rows.map((x) => x.owner))
        .map((k) => ({ k, t: sum(rows.filter((x) => x.owner === k && x.state === "待办").map((x) => x.t)) }))
        .sort((a, b) => b.t - a.t);
      return "按每人串行，未含受阻项：" + assignments.map((x) => x.k + "待办合计 " + x.t + " 分钟").join("，");
    },
  },
  {
    title: "按状态预留预算",
    goal: "将待执行与被阻塞的预算隔离，避免提前承诺开销",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 将待执行与被阻塞的预算隔离，避免提前承诺开销。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const { sum, round } = tools;
      const funds = (state: string) => round(sum(rows.filter((x) => x.state === state).map((x) => x.cost)));
      return (
        "预算分开预留：待办 " + funds("待办") + " 元，受阻 " + funds("受阻") + " 元。未经确认不产生实际付款。"
      );
    },
  },
  {
    title: "优先解锁任务",
    goal: "按可推动的直接下游任务数排序，找出最有价值的前置节点",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 按可推动的直接下游任务数排序，找出最有价值的前置节点。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const pending = rows.filter((x) => x.state !== "已完成");
      const score = pending
        .map((x) => ({ x, count: pending.filter((y) => y.deps.includes(x.name)).length }))
        .sort((a, b) => b.count - a.count);
      if (score[0]?.count)
        return score[0].x.name + "关联 " + score[0].count + " 项后续工作，优先确认进度或排除障碍。";
    },
  },
  {
    title: "断点续聊交接",
    goal: "把已完成、待执行和受阻三种状态编成下一次规划可使用的要求",
    sample:
      "任务 负责人 耗时分钟 前置 状态 预算元\n定日期 青 15 无 已完成 0\n查车次 青 20 定日期 待办 0\n选住处 林 40 定日期 待办 800\n约接送 林 10 查车次、选住处 待办 60\n拿票 青 5 查车次 受阻 200",
    // 把已完成、待执行和受阻三种状态编成下一次规划可使用的要求。
    inspect(text, tools) {
      const rows = parseRows(text, tools);
      if (!rows) return;
      const names = (state: string) =>
        rows
          .filter((x) => x.state === state)
          .map((x) => x.name)
          .join("、") || "无";
      return (
        "已完成" +
        names("已完成") +
        "，请沿用结果。接下来协助" +
        names("待办") +
        "。受阻项目为" +
        names("受阻") +
        "，先列缺口，不代为下单。"
      );
    },
  },
];
