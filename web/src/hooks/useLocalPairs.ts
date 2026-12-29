import { useState } from "react";

/** 以物品名或日号等稳定键保存本机记录，避免排序后错配。父组件按行程挂载，读写失败时保留内存操作。 */
export function useLocalPairs(storage:string) {
  const [state,setState] = useState(()=>{
    const values = new Map<string,string>();
    try {
      const rows:unknown = JSON.parse(localStorage.getItem(storage) ?? "[]");
      if (!Array.isArray(rows)) return {values,failed:true};
      for (const row of rows) {
        if (!Array.isArray(row) || row.length!==2 || typeof row[0]!=="string" || typeof row[1]!=="string") return {values,failed:true};
        values.set(row[0],row[1]);
      }
      return {values,failed:false};
    } catch {return {values,failed:true};}
  });
  function change(key:string,value:string) {
    changeMany([[key,value]]);
  }
  /** 一次写入整批改动，避免循环调用单项更新时后一个操作覆盖前一个。 */
  function changeMany(entries:[string,string][]) {
    const values = new Map(state.values);
    for (const [key,value] of entries) {
      if (value) values.set(key,value);
      else values.delete(key);
    }
    try {
      if (values.size) localStorage.setItem(storage,JSON.stringify([...values]));
      else localStorage.removeItem(storage);
      setState({values,failed:false});
    } catch {setState({values,failed:true});}
  }
  return {...state,change,changeMany};
}
