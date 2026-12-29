/** 只解析明确带航班语义的文本。多航段或多日期需手动核对，避免把首段航班和末段时间拼在一起。 */
export function flightConfirmation(text: string) {
  if (!/航班|起飞|出发机场/.test(text)) return null;
  const names = Array.from(text.matchAll(/(?:航班(?:号)?[：:\s]*|\b)([A-Z][A-Z0-9]|\d[A-Z])\s?(\d{1,4})(?![A-Z0-9])/gi),
    match => match[1].toUpperCase() + match[2]);
  const dates = Array.from(text.matchAll(/(\d{4})[-年/.](\d{1,2})[-月/.](\d{1,2})/g),
    match => [match[1],match[2].padStart(2,"0"),match[3].padStart(2,"0")].join("-"));
  const departures = Array.from(text.matchAll(/起飞(?:时间)?[：:\s]*((?:[01]?\d|2[0-3])[:：][0-5]\d)(?!\d)/g),
    match => match[1].replace("：",":").padStart(5,"0"));
  const airports = Array.from(text.matchAll(/(?:出发|起飞)机场[：:\s]+([^，,。；;\s]+)/g), match => match[1]);
  const mixed = [names, dates, departures, airports].some(values => new Set(values).size > 1);
  return {
    kind:"flight" as const,
    name:mixed ? "" : names[0] ?? "",
    date:mixed ? "" : dates[0] ?? "",
    time:mixed ? "" : departures[0] ?? "",
    query:mixed ? "" : airports[0] ?? "",
  };
}
