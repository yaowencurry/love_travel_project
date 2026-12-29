import { CheckOutlined, DesktopOutlined, MoonOutlined, SunOutlined } from "@ant-design/icons";
import { Button, Dropdown } from "antd";
import { chooseAppearance, useAppearance } from "./useAppearance";
import "./menu.css";

const modes = [
  { key: "light", label: "白天", icon: <SunOutlined /> },
  { key: "dark", label: "晚上", icon: <MoonOutlined /> },
  { key: "system", label: "跟随系统", icon: <DesktopOutlined /> }
] as const;

/** 用所选偏好标识入口。即使系统正处于晚上，跟随系统也保留显示器图标和选中标记。 */
export function AppearanceMenu() {
  const { preference } = useAppearance();
  const selected = modes.find(mode => mode.key === preference)!;
  const title = "切换外观，当前为" + selected.label;
  return (
    <Dropdown trigger={["click"]} placement="bottomRight" autoFocus
      menu={{
        className: "appearance-menu",
        selectable: true,
        selectedKeys: [preference],
        items: modes.map(({ key, label, icon }) => ({
          key, icon,
          label: <span className="appearance-item">{label}{preference === key && <CheckOutlined />}</span>,
          onClick: () => chooseAppearance(key)
        }))
      }}>
      <Button type="text" className="appearance-button" aria-label={title} title={title} icon={selected.icon}>
        <span>{selected.label}</span>
      </Button>
    </Dropdown>
  );
}
