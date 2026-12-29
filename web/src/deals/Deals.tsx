import { Saved, signature } from "./Saved";
import { Compare } from "./Compare";
import { Button, Drawer, Spin } from "antd";
import { useEffect, useRef, useState } from "react";
import { differences } from "./changes";
import { dateError } from "./dates";
import { guests, resizeAges } from "./guests";
import { post, type FlightAlternative, type Results, type Search } from "./types";
import "./deals.css";

/** 搜索不发送草稿。只有用户点击具体结果后才会打开外部商品页。 */
export function Deals({
  initial,
  sessionId = "draft",
  onDraft,
}: {
  initial?: Results;
  sessionId?: string;
  onDraft?: (fact: string) => void;
}) {
  const [open, show] = useState(false),
    [busy, wait] = useState(false),
    [error, fail] = useState("");
  // 从对话打开时首先展示历史候选，不让一整屏重复输入挡住商品。
  const [editing, setEditing] = useState(!initial);
  const [rows, save] = useState<Results[]>([]);
  const [data, display] = useState<Results | undefined>(initial);
  const [query, edit] = useState<Search>(
    initial?.query ?? {
      kind: "hotel",
      destination: "",
      start: "",
      end: "",
      adults: 2,
    },
  );
  const [changes, note] = useState<string[]>([]);
  const [alternative, setAlternative] = useState<FlightAlternative>();
  const current = useRef<AbortController | undefined>(undefined);
  useEffect(() => () => current.current?.abort(), []);
  function cancel() {
    current.current?.abort();
    current.current = undefined;
    wait(false);
  }
  function change(patch: Partial<Search>) {
    cancel();
    setAlternative(undefined);
    note([]);
    edit((q) => ({ ...q, ...patch }));
    display(undefined);
    fail("");
  }
  async function search(refresh = false) {
    // 同步锁覆盖 React 尚未更新按钮的间隙。日期校验与实际发送使用同一份条件。
    if (busy || current.current) return;
    const request = refresh && data ? data.query : query;
    // 浏览器对禁用占位选项的 required 行为有差异，发送前还要检查实际年龄数组。
    if (request.kind === "hotel" && request.ages?.some((age) => !Number.isInteger(age) || age < 0 || age > 17)) {
      fail("请选择每位儿童入住时的年龄。");
      return;
    }
    const problem = dateError(request);
    if (problem) {
      fail(problem);
      return;
    }
    const job = new AbortController();
    current.current = job;
    wait(true);
    setAlternative(undefined);
    fail("");
    note([]);
    if (!refresh) display(undefined);
    try {
      const result = await post<Results | FlightAlternative>(
        refresh ? "deals?refresh=true" : "deals",
        request,
        job.signal,
      );
      if (current.current === job) {
        // 保留上次已核实报价的时间。外站链接仅供用户主动打开，不触发自动跳转。
        if ("status" in result) {
          setAlternative(result);
          return;
        }
        if (refresh && data) note(differences(data, result));
        display(result);
        if (initial) setEditing(false);
      }
    } catch (e) {
      if (!job.signal.aborted)
        fail(e instanceof Error ? e.message : "查询未完成，输入已保留。");
    } finally {
      if (current.current === job) cancel();
    }
  }
  return (
    <>
      <Button type="text" className="deal-open" onClick={() => show(true)}>
        {initial ? "查看报价与预订链接" : "查酒店与交通"}
      </Button>
      <Drawer
        title="酒店与交通比价"
        width="min(540px,100vw)"
        rootClassName="deal-sheet"
        open={open}
        onClose={() => {
          cancel();
          show(false);
        }}
      >
        <div className="deals">
          {initial && data && !editing ? (
            <div className="deal-origin">
              <div>
                <strong>
                  {data.query.origin && data.query.origin + " → "}
                  {data.query.destination}
                </strong>{" "}
                · {guests(data.query)}
                <br />
                {data.query.start}
                {data.query.end && " 至 " + data.query.end}
              </div>
              <button disabled={busy} onClick={() => setEditing(true)}>
                修改条件
              </button>
              {busy && <button onClick={cancel}>取消查询</button>}
            </div>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void search();
              }}
            >
              <label>
                查询类型
                <select
                  aria-label="查询类型"
                  value={query.kind}
                  onChange={(e) => {
                    const kind =
                      e.target.value === "train"
                        ? "train"
                        : e.target.value === "flight"
                          ? "flight"
                          : "hotel";
                    change({
                      kind,
                      destination: "",
                      origin: "",
                      end: null,
                      center: null,
                      radius_km: null,
                      ages: [],
                      nonstop: false,
                      page: 1,
                    });
                  }}
                >
                  <option value="hotel">酒店</option>
                  <option value="train">列车</option>
                  <option value="flight">航班</option>
                </select>
              </label>
              {query.kind !== "hotel" && (
                <label>
                  出发地
                  <input
                    required
                    value={query.origin || ""}
                    placeholder={
                      query.kind === "flight" ? "城市或三字码" : "如上海虹桥"
                    }
                    onChange={(e) => change({ origin: e.target.value })}
                  />
                </label>
              )}
              <label>
                {query.kind === "hotel" ? "入住城市" : "目的地"}
                <input
                  required
                  value={query.destination}
                  placeholder="如杭州"
                  onChange={(e) => change({ destination: e.target.value, center: null, radius_km: null })}
                />
              </label>
              <label>
                成人数
                <input
                  required
                  type="number"
                  min={1}
                  max={8}
                  value={query.adults || ""}
                  onChange={(e) => change({ adults: Number(e.target.value) })}
                />
              </label>
              {query.kind === "hotel" && (
                <>
                  <label>
                    儿童数
                    <select aria-label="儿童数" value={query.ages?.length ?? 0}
                      onChange={(e) => change({ ages: resizeAges(query.ages ?? [], Number(e.target.value)) })}>
                      {[0, 1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </label>
                  {/* 按入住日周岁查询。新增儿童不预填年龄，必选项阻止错误报价。 */}
                  {query.ages?.map((age, index) => (
                    <label key={index}>
                      儿童 {index + 1} 入住年龄
                      <select required aria-label={`儿童 ${index + 1} 入住年龄`} value={age < 0 ? "" : age}
                        onChange={(e) => change({
                          ages: query.ages?.map((a, i) => i === index ? Number(e.target.value) : a),
                        })}>
                        <option value="" disabled>请选择年龄</option>
                        {Array.from({ length: 18 }, (_, a) => <option key={a} value={a}>{a} 岁</option>)}
                      </select>
                    </label>
                  ))}
                </>
              )}
              <label>
                {query.kind === "hotel" ? "入住日期" : "出发日期"}
                <input
                  required
                  type="date"
                  value={query.start}
                  onChange={(e) => change({ start: e.target.value })}
                />
              </label>
              {query.kind === "hotel" ? (
                <label>
                  离店日期
                  <input
                    required
                    type="date"
                    value={query.end || ""}
                    onChange={(e) => change({ end: e.target.value })}
                  />
                </label>
              ) : (
                <label>
                  中转偏好
                  <select
                    aria-label="中转偏好"
                    value={query.nonstop ? "direct" : "any"}
                    onChange={(e) =>
                      change({ nonstop: e.target.value === "direct" })
                    }
                  >
                    <option value="any">允许中转</option>
                    <option value="direct">仅直达</option>
                  </select>
                </label>
              )}
              {query.kind === "flight" && (
                <>
                  <label>
                    最晚出发日（可选）
                    <input
                      type="date"
                      value={query.end || ""}
                      onChange={(e) => change({ end: e.target.value || null })}
                    />
                  </label>
                  <label>
                    舱位
                    <select
                      aria-label="舱位"
                      value={query.cabin || "Y"}
                      onChange={(e) => change({ cabin: e.target.value })}
                    >
                      <option value="Y">经济舱</option>
                      <option value="W">超级经济舱</option>
                      <option value="C">商务舱</option>
                      <option value="F">头等舱</option>
                    </select>
                  </label>
                </>
              )}
              <small>
                优先查询 Trip.com，未开放时使用{query.kind === "train" ? " 12306" : " RouteAnyDay"}。查询{query.kind === "hotel" ? "一间房" : "单程交通"}
                ，价格及库存以商品页为准。不会代订。
              </small>
              {/* 不复用两个按钮的 DOM。取消后若原按钮立即变成 submit，
                  浏览器会在同一次点击的默认动作中重新提交表单。 */}
              {busy ? (
                <button key="cancel" type="button" onClick={(event) => {
                  event.preventDefault();
                  cancel();
                }}>
                  取消查询
                </button>
              ) : (
                <button key="search" className="deal-main" type="submit">
                  {alternative ? "重试航班查询" : error ? "重试查询" : "查询报价"}
                </button>
              )}
            </form>
          )}
          {busy && (
            <p role="status">
              <Spin size="small" /> 正在核对报价…
            </p>
          )}
          {error && <p role="alert">{error}</p>}
          {alternative && (
            <section role="status" className="flight-alternative">
              <p>{alternative.message}</p>
              <strong>{query.origin} → {query.destination} · {query.adults} 位成人</strong>
              <small>可在 Google 机票继续查询。请核对机场、日期和人数，外站价格不会自动带入预算。</small>
              {alternative.links.map(({ day, url }) =>
                url.startsWith("https://www.google.com/travel/flights/search?") && (
                  <a key={day} href={url} rel="noopener noreferrer" target="_blank">
                    {day} · 在 Google 机票查询 ↗
                  </a>
                ),
              )}
            </section>
          )}
          {initial && data !== initial && !busy && (
            <button
              onClick={() => {
                note([]);
                fail("");
                edit(initial.query);
                display(initial);
                setEditing(false);
              }}
            >
              回到这条回复的原报价
            </button>
          )}
          {data && !busy && (
            <button onClick={() => search(true)}>刷新并核对变化</button>
          )}
          {!!changes.length && (
            <section className="deal-diff" role="status">
              {changes.map((text, i) => (
                <div key={i}>{text}</div>
              ))}
              <button onClick={() => note([])}>收起变动明细</button>
            </section>
          )}
          <Saved
            rows={rows}
            data={data}
            update={save}
            restore={(v) => {
              cancel();
              setAlternative(undefined);
              note([]);
              edit(v.query);
              display(v);
              fail("");
            }}
          />
          {data && (
            <Compare
              onDraft={
                onDraft
                  ? (fact) => {
                      cancel();
                      show(false);
                      onDraft(fact);
                    }
                  : undefined
              }
              sessionId={sessionId}
              key={signature(data) + data.checked + rows.map(signature).join()}
              data={data}
              related={rows.filter((d) => signature(d) !== signature(data))}
            />
          )}
        </div>
      </Drawer>
    </>
  );
}
