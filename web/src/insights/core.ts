/** 草稿规则只读用户当前文本。缺少依据或格式不明时安静跳过，不能阻断输入和发送。 */
export type Lens = {
  title: string;
  goal: string;
  sample: string;
  inspect: (text: string, tools: typeof toolsForDraft) => string | undefined;
};
export type Section = { label: string; items: Lens[] };
export type Hint = { title: string; note: string };

/** 日期使用 UTC 日序，避免本机时区和夏令时改变相隔天数。仅接受能往返核对的日期。 */
export function ordinal(s: string) {
  const day = Date.parse(s + "T00:00:00Z");
  if (!Number.isFinite(day) || new Date(day).toISOString().slice(0, 10) !== s) throw new Error("无效日期");
  return day / 86400000;
}
export function iso(n: number) {
  return new Date(n * 86400000).toISOString().slice(0, 10);
}
function range(s: string) {
  const m = s.match(/(20\d\d-\d\d-\d\d)\s*(?:到|至|~|—|→)\s*(20\d\d-\d\d-\d\d)/);
  if (!m) return;
  const start = ordinal(m[1]),
    end = ordinal(m[2]);
  if (end >= start) return { start, end, length: end - start + 1 };
}
function read(s: string, pattern: RegExp) {
  const value = s.match(pattern)?.[1];
  return value === undefined ? undefined : Number(value);
}
/** 钟表时间不隐式猜测跨天，同一条规则按使用情境处理。 */
function minutes(value: string) {
  if (!/^(?:[01]?\d|2[0-3]):[0-5]\d$/.test(value)) throw new Error("无效时间");
  const [h, m] = value.split(":").map(Number);
  return h * 60 + m;
}
function clock(value: number) {
  const day = Math.floor(value / 1440),
    n = value - day * 1440;
  const offset = day > 0 ? "后 " + day + " 天 " : day < 0 ? "前 " + -day + " 天 " : "";
  return offset + String(Math.floor(n / 60)).padStart(2, "0") + ":" + String(Math.floor(n % 60)).padStart(2, "0");
}
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
const round = (v: number) => Math.round(v * 100) / 100;
const uniq = (xs: string[]) => [...new Set(xs)];
const words = (s: string) => s.split(/[\s、,，]+/).filter(Boolean);
const all = (s: string, re: RegExp) => Array.from(s.matchAll(re), (m) => m.slice(1));
/** 无法用于同一模型的数据只阻断该表，不妨碍其他段落中的日期或费用核对。 */
class InvalidSheet extends Error {}
function checkRows(heading: string, rows: string[][]) {
  const columns = heading.split(" ");
  let previousDistance = -1,
    previousTime = -1;
  for (const [index, row] of rows.entries()) {
    const cell = (name: string) => row[columns.indexOf(name)];
    const invalid = (why: string) => new InvalidSheet(columns[0] + "表第 " + (index + 1) + " 行：" + why);
    if (row.length !== columns.length || row.some((v) => !v.trim()))
      throw invalid("需要 " + columns.length + " 列，列间用空格或制表符。");
    try {
      if (cell("入住") && cell("离店") && ordinal(cell("入住")) >= ordinal(cell("离店")))
        throw invalid("离店日期必须晚于入住。");
      for (const [from, to] of [
        ["开始", "结束"],
        ["发车", "到达"],
        ["可到", "离开"],
      ]) {
        if (cell(from) && cell(to) && minutes(cell(from)) >= minutes(cell(to)))
          throw invalid("仅支持同日数据，" + to + "时间须晚于" + from + "，跨夜请分段。");
      }
      if (cell("累计公里") && cell("时间")) {
        const t = minutes(cell("时间")),
          d = Number(cell("累计公里"));
        if (d < previousDistance || t <= previousTime) throw invalid("请检查累计里程与记录时间是否按顺序增加。");
        previousDistance = d;
        previousTime = t;
      }
      if (cell("报销元") && cell("金额元") && Number(cell("报销元")) > Number(cell("金额元")))
        throw invalid("报销元不能超过该笔金额，请核实。");
      if (
        cell("入点秒") &&
        cell("出点秒") &&
        cell("素材秒") &&
        (+cell("入点秒") >= +cell("出点秒") || +cell("出点秒") > +cell("素材秒"))
      )
        throw invalid("请核对入点、出点和素材总时长，避免倒序或越界。");
      for (const field of ["受益人", "前置", "想去", "可用项目", "同游", "完成人"]) {
        if (
          cell(field) &&
          cell(field)
            .split("、")
            .some((v) => !v.trim())
        )
          throw invalid(field + "包含空项。");
      }
    } catch (error) {
      if (error instanceof InvalidSheet) throw error;
      throw invalid("请按示例填写有效的日历日期和钟表时间。");
    }
  }
}

/** 从备忘录或电子表格复制时，支持空格、制表符和中英文逗号。
 * 表头是唯一入口，空行结束一张表。拒绝重名表格，禁止拼接不同来源的列。
 */
function grid(text: string, heading: string) {
  if (!text.includes(heading.split(" ")[0])) return;
  const lines = text.trim().split(/\r?\n/);
  const split = (s: string) => s.trim().split(/[,\t ]+/);
  const headers = lines.flatMap((line, i) => (split(line).join(" ") === heading ? [i] : []));
  if (!headers.length) return;
  if (headers.length > 1) throw new InvalidSheet("同类表格重复，请合并到一张表再核对。");
  const body = lines.slice(headers[0] + 1);
  const stop = body.findIndex((line) => !line.trim());
  const entries = stop < 0 ? body : body.slice(0, stop);
  if (!entries.length || entries.length > 80) throw new InvalidSheet("表头下方请填写 1 至 80 行。");
  const rows = entries.map(split);
  checkRows(heading, rows);
  return rows;
}
export const toolsForDraft = { grid, range, ordinal, iso, read, minutes, clock, sum, round, uniq, words, all };

/** 本地结论独占一行，不用先前的建议递归触发更多建议。 */
export function noteLine(hint: Hint) {
  return "【草稿核对·" + hint.title + "】" + hint.note;
}
export function inspectDraft(text: string, items: Lens[]): Hint[] {
  return inspectReport(text, items).hints;
}
export function inspectReport(text: string, items: Lens[]) {
  const issues = new Set<string>();
  const input = text
    .split("\n")
    .filter((line) => !line.startsWith("【草稿核对·"))
    .join("\n")
    .normalize("NFKC");
  if (!input.trim() || input.length > 12000) return { hints: [] as Hint[], issues: [] as string[] };
  const output: Hint[] = [];
  for (const lens of items) {
    try {
      const note = lens.inspect(input, toolsForDraft);
      if (note && !/NaN|Infinity|undefined/.test(note))
        output.push({ title: lens.title, note: note.replace(/\s*\n\s*/g, "；") });
    } catch (error) {
      if (error instanceof InvalidSheet) {
        issues.add(error.message);
        continue;
      }
      // 编辑到一半的日期、时间暂时不参与核算，其他规则继续工作。
      if (!(error instanceof Error && ["无效日期", "无效时间"].includes(error.message))) throw error;
    }
  }
  return { hints: output, issues: [...issues] };
}
