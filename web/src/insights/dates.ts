import type { Lens } from "./core";

/** 日期核对。只在明确命中对应信息时给出建议。 */
export const items: Lens[] = [
  {
    title: "核对旅行天数",
    goal: "从起止日期核对含首尾的天数，识别口述天数偏差",
    sample: "杭州 2027-05-01 至 2027-05-04，共3天",
    // 从起止日期核对含首尾的天数，识别口述天数偏差。
    inspect(text, { read, range }) {
      const span = range(text),
        count = read(text, /共\s*(\d{1,3})\s*天/);
      if (span && count && span.length !== count)
        return "首尾都算实际 " + span.length + " 天，与写的 " + count + " 天不符。请先确认是改日期还是改天数。";
    },
  },
  {
    title: "倒置日期提醒",
    goal: "出发晚于返程时提示交换日期或确认跨年",
    sample: "出行 2027-12-30 至 2027-01-02",
    // 出发晚于返程时提示交换日期或确认跨年。
    inspect(text, { ordinal }) {
      const m = text.match(/(20\d\d-\d\d-\d\d)\s*(?:至|到|→)\s*(20\d\d-\d\d-\d\d)/);
      if (m && ordinal(m[1]) > ordinal(m[2])) return "返程早于出发，请核对顺序或把跨年返程的年份加一。";
    },
  },
  {
    title: "无效公历日期",
    goal: "从多段文字里指出不存在的日期，避免非闰年误订",
    sample: "2027-02-29 去上海",
    // 从多段文字里指出不存在的日期，避免非闰年误订。
    inspect(text, { ordinal, uniq }) {
      const bad = uniq(text.match(/20\d\d-\d\d-\d\d/g) ?? []).filter((s) => {
        try {
          ordinal(s);
          return false;
        } catch {
          return true;
        }
      });
      if (bad.length) return bad.join("、") + " 不存在，请检查月份和闰日。";
    },
  },
  {
    title: "日期与星期",
    goal: "核对行程中写明的日期与星期是否对应",
    sample: "2027-05-01 周一去西湖",
    // 核对行程中写明的日期与星期是否对应。
    inspect(text, { ordinal, all }) {
      const week = "日一二三四五六";
      const errors = all(text, /(20\d\d-\d\d-\d\d)\s*[(]?(?:周|星期)([日天一二三四五六])/g).flatMap(([s, w]) => {
        const day = week[(ordinal(s) + 4) % 7];
        return day !== w.replace("天", "日") ? [s + " 实际周" + day] : [];
      });
      if (errors.length) return errors.join("，") + "，请以确认后的日期订票。";
    },
  },
  {
    title: "工作日请假估算",
    goal: "按指定起止日期列出周一至周五及预计请假天数",
    sample: "请假 2027-05-01 至 2027-05-04",
    // 按指定起止日期列出周一至周五及预计请假天数。
    inspect(text, { iso, range }) {
      const r = range(text);
      if (!r || r.length > 90 || !text.includes("请假")) return;
      const work = Array.from({ length: r.length }, (_, i) => i + r.start).filter((n) => (n + 3) % 7 < 5);
      return (
        "按周一至周五预计请假 " + work.length + " 天 " + work.map(iso).join("、") + "，未计法定节假日和调休。"
      );
    },
  },
  {
    title: "跨年出发补全",
    goal: "推算省略返程年份的跨年行程并核对天数",
    sample: "2027-12-31 到 1月3日",
    // 推算省略返程年份的跨年行程并核对天数。
    inspect(text, { ordinal }) {
      const m = text.match(/(20\d\d-\d\d-\d\d)\s*(?:至|到)\s*(\d{1,2})月(\d{1,2})日/);
      if (!m) return;
      const md = m[2].padStart(2, "0") + "-" + m[3].padStart(2, "0");
      const end = +m[1].slice(0, 4) + (md < m[1].slice(5) ? 1 : 0) + "-" + md;
      return (
        "按最近一次匹配日期，返程为 " + end + "，共 " + (ordinal(end) - ordinal(m[1]) + 1) + " 天，请确认年份。"
      );
    },
  },
  {
    title: "日序越界",
    goal: "检查按第几天安排的项目是否超出旅行天数",
    sample: "共3天，第4天返程",
    // 检查按第几天安排的项目是否超出旅行天数。
    inspect(text, { read, range, uniq, all }) {
      const r = range(text)?.length ?? read(text, /共\s*(\d{1,3})\s*天/);
      if (!r) return;
      const days = uniq(
        all(text, /第\s*(\d+)\s*天/g)
          .flat()
          .filter((v) => +v > r || +v === 0),
      );
      if (days.length) return "第 " + days.join("、") + " 天超出 " + r + " 天的行程，请移动相关项目。";
    },
  },
  {
    title: "提前购票日期",
    goal: "按已知开售提前量倒推出发日对应的开售日",
    sample: "2027-05-01 出发，提前15天开售",
    // 按已知开售提前量倒推出发日对应的开售日。
    inspect(text, { read, ordinal, iso }) {
      const s = text.match(/(20\d\d-\d\d-\d\d)\s*(?:出发|入园|乘车)/)?.[1],
        n = read(text, /提前\s*(\d{1,3})\s*天(?:开售|放票)/);
      if (s && n !== undefined)
        return "按填写的规则，" + iso(ordinal(s) - n) + " 关注放票。请另核平台开售时刻和计日规则。";
    },
  },
  {
    title: "证件有效期余量",
    goal: "用明确的到期日和返程日计算余量，不推断入境许可",
    sample: "返程2027-07-01，护照到期2027-08-01",
    // 用明确的到期日和返程日计算余量，不推断入境许可。
    inspect(text, { ordinal }) {
      const expiry = text.match(/(?:护照|证件)(?:到期|有效期至)\s*(20\d\d-\d\d-\d\d)/)?.[1],
        back = text.match(/返程\s*(20\d\d-\d\d-\d\d)/)?.[1];
      if (expiry && back) {
        const d = ordinal(expiry) - ordinal(back);
        return (
          (d < 0 ? "返程前 " + -d + " 天已到期" : "返程后剩余 " + d + " 天") + "，请向官方核实入境和过境要求。"
        );
      }
    },
  },
  {
    title: "假期交集",
    goal: "从多位同伴可用的日期区间中找出共同出游窗口",
    sample: "小雨可出行2027-05-01至2027-05-05\n青可出行2027-05-03至2027-05-06",
    // 从多位同伴可用的日期区间中找出共同出游窗口。
    inspect(text, { ordinal, iso, all }) {
      const spans = all(text, /可出行\s*(20\d\d-\d\d-\d\d)\s*(?:到|至)\s*(20\d\d-\d\d-\d\d)/g);
      if (spans.length < 2 || spans.some(([a, b]) => ordinal(a) > ordinal(b))) return;
      const start = Math.max(...spans.map((x) => ordinal(x[0]))),
        end = Math.min(...spans.map((x) => ordinal(x[1])));
      return start > end
        ? "同行人没有共同日期，建议分批加入。"
        : "共同可用 " + (end - start + 1) + " 天，" + iso(start) + " 至 " + iso(end) + "。";
    },
  },
];
