import React from "react";
import ReactDOM from "react-dom/client";
import { App as AntApp, ConfigProvider, theme } from "antd";
import "antd/dist/reset.css";
import App from "./App";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ConfigProvider
      theme={{
        algorithm: theme.defaultAlgorithm,
        token: {
          colorPrimary: "#087458",
          colorSuccess: "#10B981",
          colorWarning: "#F59E0B",
          colorError: "#EF4444",
          // 统一表单和浮层的圆角、聚焦色及弹出节奏，门户挂载的控件也继承这些值。
          borderRadius: 8,
          borderRadiusLG: 12,
          colorPrimaryBorder: "#68bca9",
          colorLink: "#086c60",
          motionEaseOutCirc: "cubic-bezier(.18,.88,.26,1.06)",
          fontSize: 14,
          controlHeight: 36,
          fontFamily:
            "-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
        }
      }}
    >
      <AntApp>
        <App />
      </AntApp>
    </ConfigProvider>
  </React.StrictMode>
);
