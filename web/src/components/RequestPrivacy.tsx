import { Button } from "antd";

/** 多人意见合并时只建议清理整行完全相同的要求，首处原文、段落空行及相近意见保留。 */
export function DuplicateRequests({text,change}:{text:string;change:(next:string)=>void}) {
  const seen = new Set<string>();
  const lines = text.split("\n");
  const unique = lines.filter(line=>{
    const key = line.trim();
    if (!key) return true;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  if (lines.length===unique.length) return null;
  return <details style={{gridColumn:"1 / -1",minWidth:0}}>
    <summary>有 {lines.length-unique.length} 行重复要求，核对后整理</summary>
    <div style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{unique.join("\n")}</div>
    <Button size="small" type="link" onClick={()=>change(unique.join("\n"))}>移除重复要求</Button>
  </details>;
}

/** 只在新建草稿中提示常见联系方式和明确标注的订单号，不把检测结果送往服务端。 */
export function RequestPrivacy({text, change}: {text:string; change:(next:string)=>void}) {
  let count = 0;
  // 优先识别完整邮箱，避免把邮箱用户名里的数字单独当手机号。无标签的短数字可能是日期或预算。
  // 兼容通讯录复制的 3-4-4 分隔格式，只认行内空格或连字符，不能跨行吞掉两项独立数字。
  const pattern = /(?<![a-z\d._%+-])[a-z\d._%+-]+@[\da-z.-]+\.[a-z]{2,}|(?:订单号|订单编号|预订编号)\s*[:：]?\s*[\da-z-]{5,}|(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)/gi;
  const masked = text.replace(pattern, match => {
    count++;
    if (match.includes("@")) return "[邮箱]";
    return /^订|^预/.test(match) ? "[订单号]" : "[手机号]";
  });
  if (!count) return null;
  return <div className="meta-line" style={{gridColumn:"1 / -1"}}>
    发现 {count} 处可能的手机号、邮箱或订单号。请核对后再发送。
    <Button size="small" type="link" onClick={() => change(masked)}>隐藏敏感信息</Button>
  </div>;
}
