// 按用户任务组织核对入口。
import { items as dates } from "./dates";
import { items as money } from "./money";
import { items as people } from "./people";
import { items as routes } from "./routes";
import { items as agenda } from "./agenda";
import { items as stay } from "./stay";
import { items as fare } from "./fare";
import { items as transfer } from "./transfer";
import { items as drive } from "./drive";
import { items as walk } from "./walk";
import { items as food } from "./food";
import { items as carry } from "./carry";
import { items as group } from "./group";
import { items as places } from "./places";
import { items as play } from "./play";
import { items as camera } from "./camera";
import { items as log } from "./log";
import { items as ledger } from "./ledger";
import { items as adapt } from "./adapt";
import { items as brief } from "./brief";
export const sections = [
  { label: "日期核对", items: dates },
  { label: "费用约束", items: money },
  { label: "同行需求", items: people },
  { label: "交通核对", items: routes },
  { label: "日程推演", items: agenda },
  { label: "住宿选择", items: stay },
  { label: "票务与权益", items: fare },
  { label: "联程安排", items: transfer },
  { label: "自驾路线", items: drive },
  { label: "徒步节奏", items: walk },
  { label: "餐饮安排", items: food },
  { label: "行李与装备", items: carry },
  { label: "同行协作", items: group },
  { label: "地点决策", items: places },
  { label: "旅途玩法", items: play },
  { label: "影像制作", items: camera },
  { label: "旅行记录", items: log },
  { label: "旅后结算", items: ledger },
  { label: "变更与恢复", items: adapt },
  { label: "规划交接", items: brief },
];
