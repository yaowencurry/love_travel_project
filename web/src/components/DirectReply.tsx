import {BasisPreview} from "../basis/BasisPreview";
import {DraftLens} from "../insights/DraftLens";
import { ArrowUpOutlined, LeftOutlined } from "@ant-design/icons";
import { Button, Input } from "antd";
import type { ReactNode } from "react";

type ReplyProps = {
  text: string;
  currentNote: string;
  change: (text: string) => void;
  back: () => void;
  send: (text: string) => void;
  loading: boolean;
  latestButton?: ReactNode;
};

/** 主动切换到对话时只发送编辑区原文。不会把未答题、已选方案或默认建议附在追问后。 */
export function DirectReply({text, currentNote, change, back, send, loading, latestButton}: ReplyProps) {
  function submit() {
    if (!loading && text.trim()) send(text.trim());
  }

  return (
    <section className="direct-reply" aria-label="直接回复">
      <header>
        <Button type="text" icon={<LeftOutlined/>} disabled={loading} onClick={back}>返回选项</Button>
        <DraftLens text={text} change={change} disabled={loading}/>
        {latestButton}
      </header>
      <Input.TextArea
        autoFocus aria-label="直接回复旅行助手" variant="borderless" value={text}
        autoSize={{minRows:2, maxRows:6}} disabled={loading}
        placeholder="例如：日期还没定，先帮我比较一下高铁和自驾"
        onChange={event => change(event.target.value)}
        onKeyDown={event => {
          // 输入法选词、换行与系统快捷键均由编辑器处理。Esc 只返回问题，不删除输入。
          if (event.nativeEvent.isComposing || event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return;
          if (event.key === "Escape") back();
          if (event.key === "Enter") {
            event.preventDefault();
            if (!event.repeat) submit();
          }
        }}/>
      {!loading&&<BasisPreview text={text} change={change}/>}
      <footer>
        {currentNote.trim() && !text.trim()
          ? <Button type="link" onClick={() => change(currentNote)}>引用本题文字</Button>
          : <small>只发送这段话，不附带选项</small>}
        <Button className="send-prompt" type="primary" title="发送 · Enter" aria-label="发送直接回复"
          loading={loading} disabled={!text.trim()} icon={<ArrowUpOutlined/>} onClick={submit}/>
      </footer>
    </section>
  );
}
