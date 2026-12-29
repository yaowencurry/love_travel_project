import { useState } from "react";

/** 转为整毫米再按长到短比较，允许交换摆放方向，避免体积相同但单边超限。 */
function edges(text:string) {
  // 只接受数字后显式的厘米单位。英寸和毫米不能直接当作厘米。
  const parts = text.trim().replace(/(\d)\s*(?:厘米|cm)(?=\s|[×x*]|$)/gi,"$1").split(/\s*[×xX*]\s*|\s+/);
  if (parts.length !== 3 || !parts.every(value => /^\d{1,3}(\.\d)?$/.test(value) && Number(value)>0)) return;
  return parts.map(value => Math.round(Number(value)*10)).sort((left,right) => right-left);
}

/** 航司限制由旅客按机票填写，不预设统一标准或判断能否登机。 */
export function BagDimensions() {
  const [limit,setLimit] = useState("");
  const [bag,setBag] = useState("");
  const [sumLimit,setSumLimit] = useState("");
  const maximum = edges(limit);
  const actual = edges(bag);
  // 总长限制与单边分别核对，支持机票仅列总长的情况。
  const total = actual?.reduce((sum, edge) => sum + edge, 0);
  const allowed = /^\d{1,4}(\.\d)?$/.test(sumLimit.trim()) ? Math.round(Number(sumLimit)*10) : 0;
  const issues = maximum && actual?.flatMap((value,index) => value > maximum[index]
    ? [`${["长","中","短"][index]}边超出 ${(value-maximum[index])/10} 厘米`] : []);
  return <details>
    <summary>核对随身行李尺寸</summary>
    <div className="meta-line">含轮子与提手，单位厘米，按机票规定填写单边或总长限制。重量另行核对。</div>
    <div><label>三边之和上限（可选）<input size={7} inputMode="decimal" value={sumLimit}
      onChange={event => setSumLimit(event.target.value)}/></label></div>
    <div><label>航司三边上限 <input size={12} placeholder="如 55×40×20" value={limit} onChange={event=>setLimit(event.target.value)}/></label></div>
    <div><label>箱包三边实测 <input size={12} placeholder="如 54 38 19" value={bag} onChange={event=>setBag(event.target.value)}/></label></div>
    <div role="status">{issues ? issues.join("，") || "三边均在上限内" :
      (!sumLimit || limit || !actual) && "每组填三个正数，空格或 × 分隔，最多一位小数。"}
      {total && <div>三边之和 {total/10} 厘米</div>}
      {sumLimit && <div>{!allowed ? "总长上限请填正数，最多一位小数。" : total &&
        (total > allowed ? `三边之和超出 ${(total-allowed)/10} 厘米` : "三边之和在上限内")}</div>}
    </div>
  </details>;
}
