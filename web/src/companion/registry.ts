import { studio } from "./studio";
import { play } from "./play";
import { field } from "./field";
import { wallet } from "./wallet";
import { timing } from "./timing";
import { review } from "./review";
import type { Topic } from "./model";
// 按使用场景分组，模块内的标题作为搜索和本机进度的稳定键。
export const topics:Topic[]=[
  {label:"出发前检查",missions:review},
  {label:"动态排程",missions:timing},
  {label:"旅行钱包",missions:wallet},
  {label:"途中补给",missions:field},
  {label:"同行挑战",missions:play},
  {label:"拍摄和回忆",missions:studio},
];
