import { Button } from "antd";
import { CarOutlined, CoffeeOutlined, EnvironmentOutlined } from "@ant-design/icons";

// 示例只填入当前输入框，用户可以修改，确认前不发起规划请求。
const starters = [
  { icon: <CoffeeOutlined/>, label: "周末慢游", prompt: "两个人从上海去杭州，周六上午出发，周日下午回。想逛西湖和街巷，预算 2000 元，每天留半天自由活动。" },
  { icon: <CarOutlined/>, label: "自驾看山", prompt: "周六两人从杭州开电车去安吉，当天往返，预算 800 元。想看竹林，顺路安排停车和充电。" },
  { icon: <EnvironmentOutlined/>, label: "城市漫步", prompt: "两个人在上海散步一天，从武康路出发，想看老建筑、逛书店，中途找家咖啡馆歇一歇。" }
];

export function TripStarters({ text, change }: { text: string; change: (value: string) => void }) {
  // 保留已有草稿。点击后把焦点交回输入框，键盘用户也可以接着编辑。
  if (text.trim()) return null;
  return <div className="trip-starters" role="group" aria-label="填入旅行示例">
    {starters.map(({ label, icon, prompt }) => <Button key={label} aria-label={label} icon={icon} onClick={event => {
      const editor = event.currentTarget.closest("footer")?.querySelector("textarea");
      change(prompt);
      editor?.focus();
    }}>{label}</Button>)}
  </div>;
}
