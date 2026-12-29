// 逐项执行示例，保护本地推演算法的基准结果和字段契约。
import assert from 'node:assert/strict';
import test from 'node:test';
import * as kit from '../web/src/planning/kit.ts';
const expected = ["老街、茶馆", "展馆 13:00–13:50", "首日 古镇、桥", "展厅", "车站 → 湖边 → 茶园", "80 分钟", "登塔 → 博物馆", "美术馆：2027-01-05", "古道前休息 15 分", "文化·博物馆、自然·湖畔", "10:55", "封顶 42.00", "330 分钟", "自驾 160.00", "09:10", "专线，38 分", "不限里程省 300.00", "480 公里加满", "联票低 25.00", "15:38 至 15:42", "酒店 620.00", "500.00 元", "84.00 元", "逐晚方案 880.00", "04-02 缺住宿", "乙 8.83", "多用 240 分", "车站 17:10", "多订节省 70.00", "少 30 分", "银行 465.00", "手续费 28", "取消 夜游", "02-02 前补足 90.00", "06-04 激活", "超额 50.00", "净收益 65", "阿明 450.00", "阿川 → 小江 100.00", "02-10 前另备 250.00", "03-03 可到 2", "290 分", "东口，最长 42", "茶园 7 分", "小何家坐乙车", "乙：订餐、带伞", "500.00 元至 700.00", "甲与丙", "09:18 接甲、乙", "08:45 取车", "10:35", "6 公里", "山门至亭子 20%", "15:40 前入场", "10:00 至 13:00", "15:00 看海", "接驳 2.5 公里", "桥头约 1.11", "花海 09:50", "海边改为水族馆", "帐篷放红箱", "桌布由小山带", "余 6 升", "周六 保暖层、外套、轻装", "意面买 2 包", "鸡蛋 3 枚", "面需另处理", "沙拉覆盖甲、乙", "证件包、水、纸巾", "未找到：雨伞", "还缺 0.4 米", "桥头 偏离 7°", "3 张", "主体中心会被裁掉", "第 1 晚：湖边、车站", "青与海", "首选 B", "花：不足", "渡口 超时 5 分钟", "缺少：美食", "已连成 1 条", "阿金 2 分", "抽到：古桥；备选：书店", "现在可玩：找船", "小溪 3 色，集齐", "口碑优胜：甲", "默契度 50%", "阿金 43.75%", "青 扣 1 分", "再完成：听浪", "最长连续 2 天", "古镇 第 4–6 页", "第 1 段建议删 2 字", "茶：苏州、杭州", "2028-02-29", "甲至乙 222.39 公里", "预留 15 分钟", "抵消 30.00 元", "优先再访：平江", "建议至少 4 天"];
const modules = ['routes', 'transport', 'lodging', 'budget', 'companions', 'outdoors', 'packing', 'photography', 'games', 'memories'];
const names = new Set();
for (let i=0; i<Math.ceil(expected.length/10); i++) {
  const {tasks} = await import('../web/src/planning/'+modules[i]+'.ts');
  for(const [offset,tool] of tasks.entries()){
    test(tool.title,()=>{
      assert(!names.has(tool.title));
      names.add(tool.title);
      assert.equal(tool.labels.length,tool.examples.length);
      assert.equal(new Set(tool.labels).size,tool.labels.length);
      const output=tool.solve(tool.examples,kit);
      assert(output.includes(expected[10*i+offset]),output);
      assert(!/NaN|Infinity|undefined/.test(output));
    });
  }
}
