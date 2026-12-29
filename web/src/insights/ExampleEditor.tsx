import { useState } from "react";
import { Input, Button } from "antd";
import { inspectReport, type Lens } from "./core";
import { invalidField, rowText, sampleGrid } from "./worksheet";

type Props = { lens: Lens; text: string; disabled?: boolean; insert: (data: string) => void };

/** 示例和正式输入隔离。核对不匹配时不冒充通过，只有用户点击后才将数据带回原草稿。 */
export function ExampleEditor({ lens, text, disabled, insert }: Props) {
  const grid = sampleGrid(lens.sample);
  const [editing, show] = useState(false);
  const [data, set] = useState(() => grid?.data ?? []);
  const [note, write] = useState(lens.sample);
  const [index, choose] = useState(0);
  const value = grid ? rowText(grid.header, data) : note;
  const { issues, hints } = inspectReport(value, [lens]);
  const error = (grid ? invalidField(grid.header, data) : "") || issues[0];
  const preview = hints[0];
  const changed = value !== lens.sample;
  const repeated = grid && text.split("\n").includes(grid.header.join(" "));
  function addRow() {
    if (!grid || data.length >= 80) return;
    choose(data.length);
    set([...data, grid.header.map(() => "")]);
  }
  function removeRow() {
    if (data.length <= 1) return;
    choose(Math.min(index, data.length - 2));
    set(data.filter((_, i) => i !== index));
  }
  return (
    <div className="lens-demo">
      <p>{lens.goal}</p>
      {!editing ? (
        <pre>{value}</pre>
      ) : grid ? (
        <div className="lens-sheet">
          <select value={index} aria-label="编辑第几行" onChange={(e) => choose(Number(e.target.value))}>
            {data.map((row, i) => (
              <option key={i} value={i}>
                第 {i + 1} 行 · {row[0] || "待填写"}
              </option>
            ))}
          </select>
          {grid.header.map((label, column) => (
            <label key={label}>
              {label}
              <Input
                aria-label={label}
                value={data[index][column]}
                maxLength={80}
                placeholder={grid.data[0][column]}
                onChange={(e) =>
                  set(
                    data.map((line, i) =>
                      i === index ? line.map((cell, j) => (column === j ? e.target.value : cell)) : line,
                    ),
                  )
                }
              />
            </label>
          ))}
          <Button type="text" disabled={data.length >= 80} onClick={addRow}>
            新增一行
          </Button>
          <Button type="text" disabled={data.length === 1} onClick={removeRow}>
            移除此行
          </Button>
        </div>
      ) : (
        <Input.TextArea
          value={note}
          aria-label="试写内容"
          maxLength={3000}
          autoSize={{ minRows: 2, maxRows: 6 }}
          onChange={(e) => write(e.target.value)}
        />
      )}
      <p role="status">{error || (preview ? preview.note : "未触发这项提示，请核对填写格式或查看其他项目。")}</p>
      {repeated && changed && <p>草稿已有同类表格，请在原文中修改，避免重复。</p>}
      <div className="lens-controls">
        <Button
          disabled={
            disabled ||
            !value.trim() ||
            !!error ||
            !!repeated ||
            text.includes(value) ||
            value.length + text.length + 2 > 12000
          }
          onClick={() => insert(value)}
        >
          {changed ? "填入草稿" : "填入示例"}
        </Button>
        <Button type="text" onClick={() => show(!editing)}>
          {editing ? "收起编辑" : "修改数据"}
        </Button>
        {changed && (
          <Button
            type="text"
            onClick={() => {
              choose(0);
              set(grid?.data ?? []);
              write(lens.sample);
            }}
          >
            恢复示例
          </Button>
        )}
      </div>
    </div>
  );
}
