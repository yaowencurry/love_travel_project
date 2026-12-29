import { useMemo, useState } from "react";
import { Button, Input, Modal } from "antd";
import { inspectReport, noteLine } from "./core";
import { sections } from "./registry";
import { ExampleEditor } from "./ExampleEditor";
import { matchesQuery } from "./worksheet";
import "./draftLens.css";

const catalog = sections.flatMap((section) => section.items);
type Props = { text: string; change: (next: string) => void; disabled?: boolean };

/** 首页和直接回复共用同一套本地核对。关闭窗口不发送、不丢草稿，撤回限于最后一次原样写入。 */
export function DraftLens({ text, change, disabled }: Props) {
  const [open, setOpen] = useState(false);
  const [writes, track] = useState(() => new Map<string, string>());
  const [undo, setUndo] = useState<{ before: string; after: string; writes: Map<string, string> }>();
  const [query, setQuery] = useState("");
  const [preview, setPreview] = useState("");
  const { hints, issues } = useMemo(() => inspectReport(text, catalog), [text]);
  const visible = useMemo(
    () =>
      sections.flatMap((section) =>
        section.items.filter((x) =>
          matchesQuery(query, [section.label, x.title, x.goal, x.sample.split("\n")[0]]),
        ),
      ),
    [query],
  );
  const demo = catalog.find((x) => x.title === preview);
  const long = text.length > 12000;
  function apply(after: string, record?: { title: string; line: string }) {
    setUndo({ before: text, after, writes });
    if (record) track(new Map(writes).set(record.title, record.line));
    change(after);
  }
  // 只替换唯一且仍为原样的已写入行，避免误改用户手动补充的要求。
  const lines = text.split("\n");
  return (
    <>
      <button
        type="button"
        className={text.trim() ? "draft-lens" : "lens-start"}
        aria-label="核对草稿"
        disabled={disabled}
        onClick={() => setOpen(true)}
      >
        {text.trim() ? "核对" : "核对示例"}
        {issues.length > 0 && <span>!</span>}
        {hints.length > 0 && <span>{hints.length}</span>}
      </button>
      <Modal
        open={open}
        onCancel={() => {
          setOpen(false);
          setPreview("");
          setQuery("");
        }}
        title="核对草稿"
        footer={null}
        width={530}
        className="insight-modal"
      >
        <div className="lens-body">
          <p className="lens-caption">只在本机核算。加入后仍需你发送。</p>
          <div aria-live="polite">
            {issues.map((issue) => (
              <p key={issue} className="lens-warning">
                {issue}
              </p>
            ))}
            {!issues.length && hints.length === 0 && (
              <p>{long ? "草稿较长，请分段核对。" : "暂未识别出可核对的内容。可展开示例查看写法。"}</p>
            )}
            {hints.map((h) => {
              const line = noteLine(h);
              const exists = lines.includes(line);
              const old = writes.get(h.title);
              const index = old ? lines.indexOf(old) : -1;
              const update = old && index >= 0 && lines.lastIndexOf(old) === index;
              return (
                <section key={h.title} className="lens-item">
                  <strong>{h.title}</strong>
                  <p>{h.note}</p>
                  <Button
                    type="link"
                    disabled={exists || disabled}
                    onClick={() => {
                      const after = update
                        ? lines.map((v, i) => (i === index ? line : v)).join("\n")
                        : text + "\n" + line;
                      apply(after, { title: h.title, line });
                    }}
                  >
                    {exists ? "已加入" : update ? "更新草稿" : "加入草稿"}
                  </Button>
                </section>
              );
            })}
          </div>
          <details>
            <summary>查看核对示例</summary>
            <Input
              aria-label="搜索核对示例"
              placeholder="按关键词查找，如日期"
              allowClear
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setPreview("");
              }}
            />
            <select aria-label="核对项目" value={preview} onChange={(event) => setPreview(event.target.value)}>
              <option value="">{visible.length ? "选择想核对的内容" : "没有匹配项"}</option>
              {sections.map((section) => (
                <optgroup key={section.label} label={section.label}>
                  {section.items
                    .filter((x) => visible.includes(x))
                    .map((x) => (
                      <option key={x.title}>{x.title}</option>
                    ))}
                </optgroup>
              ))}
            </select>
            {demo && (
              <ExampleEditor
                key={demo.title}
                lens={demo}
                text={text}
                disabled={disabled}
                insert={(value) => apply([text, value].filter(Boolean).join("\n\n"))}
              />
            )}
          </details>
        </div>
        <div className="lens-footer">
          {undo?.after === text && (
            <Button
              type="text"
              disabled={disabled}
              onClick={() => {
                change(undo.before);
                track(undo.writes);
                setUndo(undefined);
              }}
            >
              撤回加入
            </Button>
          )}
          <Button onClick={() => setOpen(false)}>返回编辑</Button>
        </div>
      </Modal>
    </>
  );
}
