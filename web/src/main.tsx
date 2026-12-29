import React from "react";
import ReactDOM from "react-dom/client";
import { App as AntApp, ConfigProvider, theme } from "antd";
import "antd/dist/reset.css";
import App from "./App";
import { useAppearance } from "./theme/useAppearance";
import "./theme/palette.css";

/** 门户继承 React 上下文。静态 message 另起 React 根，也订阅相同的模式变化。 */
function Themed({ children }: React.PropsWithChildren) {
  const { scheme } = useAppearance();
  const dark = scheme === "dark";
  return (
    <ConfigProvider
      theme={{
        algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
        token: {
          // 亮绿色用于文字，深绿色用于白字主按钮。弹层比页面略亮，便于区分层级。
          colorPrimary: dark ? "#129572" : "#087458",
          ...(dark && {
            colorBgBase: "#141716",
            colorBgContainer: "#202422",
            colorBgElevated: "#252a28",
            colorTextBase: "#f1f5f3",
            colorTextPlaceholder: "#a1aba6",
            colorBorder: "#48524d",
            colorBorderSecondary: "#353d39",
            colorPrimaryText: "#63dfb8",
            colorLinkHover: "#91edcf",
            colorLinkActive: "#54cfac",
            colorPrimaryHover: "#63dfb8",
            colorPrimaryBg: "#193d33",
            colorPrimaryBgHover: "#245044"
          }),
          colorSuccess: "#10B981",
          colorWarning: "#F59E0B",
          colorError: "#EF4444",
          // 统一表单和浮层的圆角、聚焦色及弹出节奏，门户挂载的控件也继承这些值。
          borderRadius: 8,
          borderRadiusLG: 12,
          colorPrimaryBorder: dark ? "#348c73" : "#68bca9",
          colorLink: dark ? "#63dfb8" : "#086c60",
          motionEaseOutCirc: "cubic-bezier(.18,.88,.26,1.06)",
          fontSize: 14,
          controlHeight: 36,
          fontFamily:
            "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
        }
      }}
    >
      {children}
    </ConfigProvider>
  );
}

ConfigProvider.config({ holderRender: children => <Themed>{children}</Themed> });

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Themed>
      <AntApp>
        <App />
      </AntApp>
    </Themed>
  </React.StrictMode>
);
