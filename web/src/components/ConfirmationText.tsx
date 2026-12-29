import { useState } from "react";
import { Input } from "antd";
import { confirmationMail } from "../selectors/confirmationMail";

/** 用户明确选文件后在本机解码，不转发邮件。读取中锁定输入，防止覆盖粘贴的内容。 */
export function ConfirmationText({value, change}: {value:string; change:(text:string) => void}) {
  const [reading, setReading] = useState(false);
  const [error, setError] = useState("");
  async function load(file: File) {
    setReading(true);
    setError("");
    try {
      if (file.size > 1048576 || !/\.eml$/i.test(file.name)) throw new Error();
      const text = confirmationMail(new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer()));
      if (!text || text.length > 16000) throw new Error();
      change(text);
    } catch {
      setError("未读到可用正文，请选 1 MB 内含 UTF-8 纯文本的 EML 文件，或直接粘贴确认文字。");
    } finally {
      setReading(false);
    }
  }
  return <>
    <Input.TextArea aria-label="确认单文字" rows={4} disabled={reading} placeholder="粘贴火车票、航班或酒店确认文字"
      value={value} onChange={event => {change(event.target.value); setError("");}}/>
    <details>
      <summary>读取本机确认邮件</summary>
      <div className="meta-line">清空文字后可读取 EML 的首段纯文本。不会上传邮件，请在核对前删除私人信息。</div>
      <input type="file" aria-label="读取确认邮件" accept=".eml" style={{maxWidth:"100%"}} disabled={reading || !!value}
        onChange={event => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void load(file);
        }}/>
      {error && <div role="alert">{error}</div>}
    </details>
  </>;
}
