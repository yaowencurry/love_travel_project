import { useEffect, useState, useRef } from "react";
import { Button, Input, Spin } from "antd";
import { changed, prepare, readShelf, type Guide } from "./store";

import "./coach.css";

/** 不把输入框里的半成品当成记忆。示例只回填到当前编辑器，要明确确认才写入本机。 */
export function Coach({ sessionId }: { sessionId?: string }) {
  const id = sessionId || "draft";
  const [busy, wait] = useState(false);
  const [catalog, list] = useState<Guide[]>([]),
    [selected, choose] = useState<Guide>();
  const [query, search] = useState(""),
    [area, filter] = useState(""),
    [value, edit] = useState("");
  const [notice, say] = useState(""),
    [error, fail] = useState("");
  const [, update] = useState(0);
  const working = useRef(false);
  const drawer = useRef<HTMLDivElement>(null);
  // 从长列表进入编辑、失败重试和返回结果时，都能看到当前状态。
  useEffect(() => {
    if (selected || notice || error)
      drawer.current?.closest(".settings-body")?.scrollTo({ top: 0 });
  }, [selected, notice, error]);
  function begin(key: string, text: string) {
    const item = catalog.find((x) => x.key === key);
    if (!item || busy) return;
    choose(item);
    edit(text);
    say("");
    fail("");
  }
  let state: ReturnType<typeof readShelf> | undefined;
  try {
    state = readShelf();
  } catch {
    /* 隐私模式或本机存储损坏时禁用写入，仍可正常规划。 */
  }
  const profile = state?.current?.profile,
    trip = state?.current?.trips[id];
  useEffect(() => {
    function refresh() {
      update((n) => n + 1);
      say("");
      fail("");
      choose(undefined);
      edit("");
    }
    function sync(e: StorageEvent) {
      if (!e.key || e.key === "travel:coach:v1" || e.key==="travel:active-profile:v1") refresh();
    }
    window.addEventListener(changed, refresh);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(changed, refresh);
      window.removeEventListener("storage", sync);
    };
  }, []);
  useEffect(()=>{void load();},[]);
  async function load() {

    wait(true);
    fail("");
    say("");
    search("");
    filter("");
    choose(undefined);
    try {
      const res = await fetch("/api/planning/guide", { cache: "no-store" });
      if (!res.ok) throw Error();
      const items: Guide[] = await res.json();
      if (!Array.isArray(items)) throw Error();
      list(items);
    } catch {
      fail("暂时无法打开，请重试。");
    } finally {
      wait(false);
    }
  }
  async function apply() {
    if (!selected || working.current) return;
    working.current = true;
    wait(true);
    fail("");
    say("");
    try {
      const { outcome, commit } = await prepare(selected.key, value, id);
      commit();
      say(outcome.message);
      choose(undefined);
      search("");
      edit("");
    } catch (e) {
      fail(e instanceof Error ? e.message : "保存未成功，输入已保留。");
    } finally {
      working.current = false;
      wait(false);
    }
  }
  // 首页只放当前可用的高频动作，其余按任务分类和搜索进入。
  const shortcuts = profile
    ? [
        "remember",
        "spending",
        "review_pending",
        "report",
        "reflect",
        "preview",
        "activate",
        "logout",
      ]
    : ["create", "activate"];
  const matches = catalog.filter((x) =>
    query.trim()
      ? (x.title + x.goal + x.sample)
          .toLowerCase()
          .includes(query.trim().toLowerCase())
      : !area || area === x.area,
  );
  const visible =
    query.trim() || area
      ? matches
      : shortcuts.flatMap((key) => catalog.filter((x) => x.key === key));
  return (
        <section className="coach" ref={drawer} aria-busy={busy}>
          <strong className="coach-current">
            {profile?.name || "未启用本机档案"}
          </strong>
          <p>
            本机档案按浏览器保存，同一设备可切换查看。操作时仅处理当前档案，线上新行程仅当前浏览器可见，旧共享行程仍可见。请勿输入敏感信息。
          </p>
          {!selected && profile && (
            <div className="coach-quick">
              <Button
                size="small"
                onClick={() =>
                  begin("learning", profile.learn ? "关闭" : "开启")
                }
              >
                自动学习 · {profile.learn ? "已开" : "已关"}
              </Button>
              <Button
                size="small"
                onClick={() =>
                  begin("incognito", trip?.ignore ? "使用" : "跳过")
                }
              >
                {trip?.ignore ? "本次恢复记忆" : "本次跳过记忆"}
              </Button>
            </div>
          )}
          {!selected && profile && (
            <details className="coach-saved">
              <summary>
                {profile.enabled && !trip?.ignore ? "偏好可用" : "已暂停"} ·{" "}
                {profile.entries.length} 条记忆 · {trip?.picks.length || 0}{" "}
                个推荐
              </summary>
              {profile.entries.map((m, i) => (
                <p key={i}>
                  <b>{m.key}</b>　{m.text}
                  <br />
                  {m.scope} · {m.confirmed ? "已确认" : "待确认"} ·{" "}
                  {m.enabled ? "可用" : "停用"} · {m.source} {m.reason}
                  <span className="coach-quick">
                    {!m.confirmed && (
                      <Button
                        size="small"
                        onClick={() => begin("confirm", m.scope + "/" + m.key)}
                      >
                        确认记住
                      </Button>
                    )}
                    <Button
                      size="small"
                      onClick={() =>
                        begin(
                          m.enabled ? "disable" : "enable",
                          m.scope + "/" + m.key,
                        )
                      }
                    >
                      {m.enabled ? "停用" : "恢复"}
                    </Button>
                    <Button
                      size="small"
                      onClick={() => begin("forget", m.scope + "/" + m.key)}
                    >
                      忘记
                    </Button>
                  </span>
                </p>
              ))}
              {trip?.picks.map((p) => (
                <p key={p.id}>
                  {p.task} · {p.name} · {p.verdict} {p.reason}
                </p>
              ))}
              {trip?.tickets.map((t, i) => (
                <p key={i}>
                  {t.place} {t.day} {t.slot} · {t.state} · {t.source}
                </p>
              ))}
              {trip?.strategies.map((s, i) => (
                <p key={i}>{s}</p>
              ))}
            </details>
          )}
          {!selected && state?.names.some((n) => n !== profile?.name) && (
            <div className="coach-quick">
              <small>切换至</small>
              {state.names
                .filter((n) => n !== profile?.name)
                .map((n) => (
                  <Button
                    key={n}
                    size="small"
                    onClick={() => begin("activate", n)}
                  >
                    {n}
                  </Button>
                ))}
            </div>
          )}
          {!state && (
            <p role="alert">当前浏览器无法读取档案。仍可直接发起旅行规划。</p>
          )}
          {!selected &&
            profile &&
            !!profile.entries.filter((m) => !m.confirmed).length && (
              <small>有待确认的偏好，展开记忆后可逐条确认或忘记。</small>
            )}
          {notice && (
            <div role="status" className="coach-notice">
              {notice}
            </div>
          )}
          {error && (
            <div role="alert">
              {error} {!selected && <Button onClick={load}>重新加载</Button>}
            </div>
          )}
          {busy && (
            <div role="status">
              <Spin size="small" /> 正在处理…
            </div>
          )}
          {selected ? (
            <section className="coach-form">
              <Button
                type="text"
                disabled={busy}
                onClick={() => {
                  choose(undefined);
                  fail("");
                }}
              >
                ‹ 返回操作
              </Button>
              <h3>{selected.title}</h3>
              <p>{selected.goal}</p>
              <Input.TextArea
                aria-label="填写内容"
                autoFocus
                autoSize={{ minRows: 2, maxRows: 7 }}
                value={value}
                disabled={busy}
                onChange={(e) => edit(e.target.value)}
              />
              <button
                className="coach-sample"
                type="button"
                disabled={busy}
                onClick={() => edit(selected.sample)}
              >
                使用示例　{selected.sample}
              </button>
              <Button
                type="primary"
                disabled={!value.trim() || !state}
                loading={busy}
                onClick={apply}
              >
                确认操作
              </Button>
            </section>
          ) : (
            <>
              <Input
                allowClear
                aria-label="查找旅行工具"
                placeholder="搜索记忆、拒绝、售罄…"
                value={query}
                onChange={(e) => {
                  search(e.target.value);
                  say("");
                }}
              />
              {!query && (
                <select
                  aria-label="功能分类"
                  value={area}
                  onChange={(e) => filter(e.target.value)}
                >
                  <option value="">常用操作 · 按分类查看更多</option>
                  {Array.from(new Set(catalog.map((x) => x.area))).map((a) => (
                    <option key={a}>{a}</option>
                  ))}
                </select>
              )}
              <div className="coach-list">
                {visible.map((x) => (
                  <button
                    key={x.key}
                    type="button"
                    aria-label={x.title}
                    onClick={() => {
                      choose(x);
                      edit("");
                      say("");
                      fail("");
                    }}
                  >
                    <b>{x.title}</b>
                    <small>{x.goal}</small>
                  </button>
                ))}
                {!busy && !visible.length && (
                  <p>没有匹配的操作，请换一个词。</p>
                )}
              </div>
            </>
          )}
        </section>

  );
}
