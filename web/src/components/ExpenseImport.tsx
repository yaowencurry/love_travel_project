import { useState } from "react";
import { Button } from "antd";
import { expenseRows } from "../expenseCsv";

/** 文件仅在本机读取。先预览再填入空白新增表单，沿用原有重复提醒、金额校验和保存流程。 */
export function ExpenseImport({categories, occupied, apply}: {
  categories: Record<string,string>;
  occupied: boolean;
  apply: (entry: ReturnType<typeof expenseRows>[number]) => void;
}) {
  const [rows, setRows] = useState<ReturnType<typeof expenseRows>>([]);
  const [index, setIndex] = useState(0);
  const [error, setError] = useState("");
  const [reading, setReading] = useState(false);
  async function load(file: File) {
    setRows([]);
    setIndex(0);
    setReading(true);
    setError("");
    try {
      if (file.size > 1024 * 1024) throw new Error("文件不能超过 1 MB。");
      const text = new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
      setRows(expenseRows(text, categories));
    } catch (reason) {
      setError(reason instanceof Error && reason.name === "Error" ? reason.message : "请使用 UTF-8 编码的 CSV。");
    } finally {
      setReading(false);
    }
  }
  return <details>
    <summary>从账本 CSV 选取支出</summary>
    <p className="meta-line">选择旅行实付账本原文件，每次填入一笔，核对后再保存。</p>
    <input type="file" aria-label="选择账本 CSV" accept=".csv" disabled={reading} style={{maxWidth:"100%"}}
      onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (file) void load(file);
      }}/>
    {error && <div role="alert">{error}</div>}
    {rows.length > 0 && <>
      <select aria-label="账本记录" value={index} style={{width:"100%"}} onChange={event => setIndex(Number(event.target.value))}>
        {rows.map((row, position) => <option key={position} value={position}>
          {row.date} {categories[row.category]} · {row.price} 元 · {row.label}
        </option>)}
      </select>
      <Button disabled={occupied} onClick={() => apply(rows[index])}>填入本笔</Button>
      {occupied && <div className="meta-line">请先保存或清空当前支出。</div>}
    </>}
  </details>;
}
