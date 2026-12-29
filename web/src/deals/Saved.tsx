import type { Results } from "./types";

/** 仅在当前抽屉内保存，同一次查询只保留最近一次用户主动保存的版本。 */
export function signature(data: Results) {
  return JSON.stringify(data.query);
}
export function Saved({
  rows,
  data,
  update,
  restore,
}: {
  rows: Results[];
  data?: Results;
  update: (v: Results[]) => void;
  restore: (v: Results) => void;
}) {
  const previous = rows.find((d) => data && signature(d) === signature(data));
  const full = rows.length >= 4 && !previous;
  return (
    <div className="deal-saved">
      {data && (
        <button
          disabled={full || previous === data}
          onClick={() => update([...rows.filter((d) => d !== previous), data])}
        >
          {previous === data
            ? "已保留"
            : previous
              ? "替换已保留报价"
              : full
                ? "已保留四组，请先移除"
                : "保留这组报价"}
        </button>
      )}
      {!!rows.length && (
        <>
          <small>本次比价 · 回看时不重新查价</small>
          <ul>
            {rows.map((d) => {
              const q = d.query;
              return (
                <li key={signature(d)}>
                  <button onClick={() => restore(d)} aria-pressed={data === d}>
                    {q.kind === "hotel"
                      ? "住宿"
                      : q.kind === "train"
                        ? "列车"
                        : "航班"}{" "}
                    {q.origin && q.origin + " → "}
                    {q.destination} · {q.start}
                    {q.end && " 至 " + q.end} · {q.adults} 成人
                    {q.ages?.length ? " · " + q.ages.length + " 儿童" : ""}
                  </button>
                  <button
                    aria-label={"移除 " + q.destination + " " + q.start}
                    onClick={() => update(rows.filter((row) => row !== d))}
                  >
                    移除
                  </button>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
