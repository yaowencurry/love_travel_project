import { createContext } from "react";

/** 传递草稿回填能力；不直接创建会话，也不触发原计划的任何修改。 */
export const Replan = createContext<((text:string)=>void)|null>(null);
