import { CopyOutlined } from "@ant-design/icons";
import { App, Button } from "antd";

/** 复制对应消息的原文，不附带其他要求、卡片或工具记录。无剪贴板权限时选中可见正文。 */
export function ReplyCopy({text}: {text: string}) {
  const {message} = App.useApp();
  return <Button aria-label="复制回复" title="复制回复" className="copy-reply"
    size="small" type="text" icon={<CopyOutlined/>} onClick={async event => {
      const paragraph = event.currentTarget.parentElement?.querySelector('[aria-label="旅行助手"]');
      try {
        await navigator.clipboard.writeText(text);
        message.success("已复制回复");
      } catch {
        // 权限弹窗关闭前可能已切换行程，不能跨会话选中其他正文。
        const selection = window.getSelection();
        if (paragraph?.isConnected && selection) {
          selection.selectAllChildren(paragraph);
          message.info("已选中回复，请手动复制");
        } else message.error("复制失败，请手动选择文字");
      }
    }}/>;
}
