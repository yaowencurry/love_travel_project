import { personalize } from "./preferences";
import { usePersonalization } from "./usePersonalization";
import { Commute, type Journey } from "./Commute";
import { useEffect, useState, useRef } from "react";
import { quoteSummary } from "./summary";
import { post, trusted, yuan, type Kind, type Results } from "./types";

type Spec = {
  key: string;
  title: string;
  group: string;
  hint: string;
  example: string;
  kinds: Kind[];
};
type Step = { key: string; value: string };
type View = {
  lines: { id: string; notes: string[] }[];
  summary: string[];
  draft: string;
};

/** 所有查询结果保持来源顺序，勾选、叠加和撤销只改变视图，不修改上游数据。 */
export function Compare({
  data: source,
  related,
  sessionId,
  onDraft,
}: {
  data: Results;
  related: Results[];
  sessionId: string;
  onDraft?: (fact: string) => void;
}) {
  // 档案切换、地图重算和卸载都要丢弃旧条件请求，避免晚到结果覆盖新选择。
  const pending = useRef<AbortController | undefined>(undefined);
  function reset() {
    pending.current?.abort();
    wait(false);
    pick([]);
    route([]);
    setSteps([]);
    render(undefined);
    select(undefined);
    fail("");
  }
  useEffect(() => () => pending.current?.abort(), []);
  const transfer = useRef<HTMLDivElement>(null);
  const [specs, setSpecs] = useState<Spec[]>([]),
    [query, search] = useState(""),
    [area, filter] = useState("");
  const [current, select] = useState<Spec>(),
    [value, edit] = useState("");
  const [steps, setSteps] = useState<Step[]>([]),
    [view, render] = useState<View>();
  const [error, fail] = useState(""),
    [busy, wait] = useState(false),
    [chosen, pick] = useState<string[]>([]);
  const [journeys, route] = useState<Journey[]>([]);
  const { match, activate } = usePersonalization(
    source,
    sessionId,
    reset,
    fail,
  );
  const data = personalize(source, match);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const job = new AbortController();
    fetch("/api/planning/deals", { signal: job.signal })
      .then(async (r) => {
        if (!r.ok) throw Error();
        const list: Spec[] = await r.json();
        setSpecs(list.filter((s) => s.kinds.includes(data.query.kind)));
      })
      .catch(() => {
        if (!job.signal.aborted) fail("筛选条件加载失败，仍可查看报价。");
      });
    return () => job.abort();
  }, [source, attempt]);
  async function apply(next: Step[], ids = chosen) {
    if (busy) return;
    const job = new AbortController();
    pending.current?.abort();
    pending.current = job;
    const changed = ids !== chosen;
    wait(true);
    fail("");
    try {
      const result = next.length
        ? await post<View>(
            "deals/review",
            {
              source: data,
              ...match,
              related,
              steps: next,
              chosen: ids,
              journeys: changed ? [] : journeys,
            },
            job.signal,
          )
        : undefined;
      if (job.signal.aborted) return;
      if (changed) route([]);
      setSteps(next);
      pick(ids);
      render(result);
      select(undefined);
      edit("");
      search("");
    } catch (e) {
      if (!job.signal.aborted)
        fail(e instanceof Error ? e.message : "条件未生效，原结果已保留。");
    } finally {
      if (pending.current === job) wait(false);
    }
  }
  const active =
    view?.lines ??
    data.offers.map((o) => ({ id: o.id, notes: [] as string[] }));
  const picked = data.offers.filter(
    (o) => chosen.includes(o.id) && active.some((line) => line.id === o.id),
  );
  const shown = specs.filter((x) =>
    query
      ? (x.title + x.hint).includes(query)
      : area
        ? x.group === area
        : false,
  );
  return (
    <>
      <div className="deal-profile">
        <button disabled={busy} onClick={activate}>
          {match ? "停用本机偏好" : "用本机偏好筛选"}
        </button>
        {match && (
          <small role="status">
            偏好优先 · 已排除 {match.rejected.length} 项。切换会重置当前筛选。
          </small>
        )}
      </div>
      {data.query.kind === "hotel" && (
        <Commute
          hotels={data.offers.filter((o) => chosen.includes(o.id))}
          journeys={journeys}
          update={(v) => {
            pending.current?.abort();
            wait(false);
            route(v);
            setSteps([]);
            render(undefined);
            fail("");
          }}
        />
      )}
      <div className="deal-controls" aria-busy={busy}>
        {!current ? (
          <>
            <input
              type="search"
              aria-label="查找比价条件"
              placeholder="搜索筛选和对比条件"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
            {!query && (
              <select
                aria-label="比价分类"
                value={area}
                onChange={(e) => filter(e.target.value)}
              >
                <option value="">按需求筛选与对比</option>
                {Array.from(new Set(specs.map((x) => x.group))).map((g) => (
                  <option key={g}>{g}</option>
                ))}
              </select>
            )}
            <div className="deal-choices">
              {shown.map((x) => (
                <button
                  disabled={busy}
                  key={x.key}
                  onClick={() => {
                    select(x);
                    edit("");
                    fail("");
                  }}
                >
                  {x.title}
                </button>
              ))}
            </div>
            {query && !shown.length && <small>未找到条件</small>}
          </>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void apply([
                ...steps.filter((x) => x.key !== current.key),
                { key: current.key, value },
              ]);
            }}
          >
            <b>{current.title}</b>
            <small>{current.hint}</small>
            {current.example && (
              <input
                autoFocus
                required
                aria-label="条件值"
                value={value}
                placeholder={"例如 " + current.example}
                onChange={(e) => edit(e.target.value)}
              />
            )}
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                select(undefined);
                fail("");
              }}
            >
              返回
            </button>
            <button
              className="deal-main"
              disabled={busy || (!!current.example && !value.trim())}
            >
              {busy ? "正在核对…" : "应用条件"}
            </button>
          </form>
        )}
        {error && (
          <p role="alert">
            {error}
            {!specs.length && (
              <button
                onClick={() => {
                  fail("");
                  retry((n) => n + 1);
                }}
              >
                重新加载
              </button>
            )}
          </p>
        )}
        {!!steps.length && (
          <div className="deal-choices">
            {steps.map((s) => (
              <button
                disabled={busy}
                key={s.key}
                onClick={() => apply(steps.filter((x) => x.key !== s.key))}
              >
                {specs.find((x) => x.key === s.key)?.title} {s.value} ×
              </button>
            ))}
            <button disabled={busy} onClick={() => apply([])}>
              清除条件
            </button>
          </div>
        )}
      </div>
      {onDraft && picked.length > 0 && (
        <div ref={transfer} tabIndex={-1} className="deal-transfer">
          <div>{picked.map((o) => o.title).join("、")}</div>
          <small>
            已选 {picked.length} 项 · 仅把可见候选追加到草稿，不自动发送
          </small>
          <button
            disabled={busy || picked.length > 4}
            onClick={() => onDraft(quoteSummary(data, picked))}
          >
            {picked.length > 4 ? "最多带入四项" : "带入规划草稿"}
          </button>
        </div>
      )}
      <section aria-label="比价结果">
        <p role="status">
          {data.source ?? "Trip.com"} · {active.length} / {data.offers.length} 项 ·{" "}
          {new Date(data.checked).toLocaleString("zh-CN")}{" "}
          {data.cached ? " · 缓存" : ""}
        </p>
        {data.notices.map((n) => (
          <p key={n}>{n}</p>
        ))}
        {view?.draft && onDraft && (
          <div className="deal-summary">
            <div>{view.draft}</div>
            <button
              className="deal-main"
              onClick={() => onDraft(view.draft)}
              disabled={busy}
            >
              把建议带回对话
            </button>
          </div>
        )}
        {view?.summary.map((s, i) => (
          <p key={i} className="deal-summary">
            {s}
          </p>
        ))}
        {!active.length && !!steps.length && (
          <p>本页没有符合条件的项目，可移除上方条件。</p>
        )}
        {active.map(({ id, notes }) => {
          const o = data.offers.find((item) => item.id === id);
          if (!o) return null;
          return (
            <article key={o.id}>
              <label>
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={chosen.includes(id)}
                  onChange={() =>
                    apply(
                      journeys.length ? [] : steps,
                      chosen.includes(id)
                        ? chosen.filter((k) => k !== id)
                        : [...chosen, id],
                    )
                  }
                />
                <b>{o.title}</b>
              </label>
              <div>
                {o.score != null ? o.score + " / 5 · " : ""}
                {o.address}
              </div>
              {o.departure && (
                <div>
                  {o.departure} → {o.arrival}
                  <br />
                  {o.leave?.slice(0, 16)} 至 {o.reach?.slice(0, 16)}
                  {o.mismatch && <p role="note">与指定站点不一致，请核对</p>}
                </div>
              )}
              <strong>{yuan(o.total)}</strong> <small>{o.basis}</small>
              {data.source === "12306" && <div>{o.labels.join(" · ")}</div>}
              {notes.map((n, i) => (
                <div key={i} className="deal-note">
                  {n}
                </div>
              ))}
              {trusted(o.link) && (
                <a href={o.link} target="_blank" rel="noopener noreferrer">
                  去 {data.source ?? "Trip.com"} 核实 ↗
                </a>
              )}
            </article>
          );
        })}
      </section>
      {chosen.length > 0 && (
        <aside className="deal-tray" aria-label="已选报价">
          <button
            disabled={!picked.length || busy}
            onClick={() => {
              transfer.current?.focus({ preventScroll: true });
              transfer.current?.scrollIntoView({
                block: "center",
                behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
                  ? "instant"
                  : "smooth",
              });
            }}
          >
            {picked.length
              ? "查看已选 " + picked.length + " 项"
              : "所选项已隐藏"}
          </button>
          <button disabled={busy} onClick={() => apply([], [])}>
            清空勾选
          </button>
        </aside>
      )}
    </>
  );
}
