// 每个分组对应一个独立业务模块，展示次序同时用于键盘浏览。
import { tasks as routes } from "./routes";
import { tasks as transport } from "./transport";
import { tasks as lodging } from "./lodging";
import { tasks as budget } from "./budget";
import { tasks as companions } from "./companions";
import { tasks as outdoors } from "./outdoors";
import { tasks as packing } from "./packing";
import { tasks as photography } from "./photography";
import { tasks as games } from "./games";
import { tasks as memories } from "./memories";

export const groups = [
  { label: "路线取舍", items: routes },
  { label: "交通接驳", items: transport },
  { label: "住宿安排", items: lodging },
  { label: "预算决策", items: budget },
  { label: "结伴出行", items: companions },
  { label: "户外探索", items: outdoors },
  { label: "打包补给", items: packing },
  { label: "旅拍创作", items: photography },
  { label: "同行游戏", items: games },
  { label: "手记与复盘", items: memories },
];
