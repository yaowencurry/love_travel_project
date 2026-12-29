// 覆盖空查询、跨字段查找、手改保护和跨段更新，实际界面另测焦点与撤回。
import test from 'node:test';
import assert from 'node:assert/strict';
import {searchScenarios,suggestScenarios,planWrite} from '../web/src/planning/selection.ts';
import {tasks} from '../web/src/planning/budget.ts';
const groups=[{label:"预算决策",items:tasks}];
test('检索使用分类与标题交集，草稿建议不改变列表',()=>{
  assert.deepEqual(searchScenarios(groups,"","预算 超支").map(x=>x.title),["行程超支削减"]);
  assert.ok(suggestScenarios(groups,"预算超支").includes("行程超支削减"));
  assert.deepEqual(suggestScenarios(groups,"【行程超支削减 · 本地推演】"),[]);
  assert.deepEqual(searchScenarios(groups,"结伴出行",""),[]);
  assert.deepEqual(searchScenarios(groups,""," "),tasks);
});
test('带换行的旧结果只在完整匹配时更新，保留周围内容',()=>{
  const old="【排程】第一天\n第二天";
  for(const before of ["", "原有文字\n"]){
    for(const tail of ["", "\n下一处"]){
      const draft=before+old+tail;
      const next=planWrite(draft,"新结果",old);
      assert.equal(next.update,true);
      assert.equal(next.after,before+"新结果"+tail);
      assert.equal(planWrite(draft,old).added,true);
    }
  }
  assert.equal(planWrite(old+"手改","替换",old).update,false);
  assert.equal(planWrite(old+"\n"+old,"替换",old).update,false);
  assert.equal(planWrite("测试 10","测试 1").added,false);
});

import * as kit from '../web/src/planning/kit.ts';
import {tasks as memories} from '../web/src/planning/memories.ts';
import {tasks as games} from '../web/src/planning/games.ts';
import {tasks as transport} from '../web/src/planning/transport.ts';
import {tasks as companions} from '../web/src/planning/companions.ts';
// 金额、跨年、断档和依赖循环都用非示例输入复核，防止只通过展示用例。
test('半分进位影响是否需要削减可选项',()=>{
  assert.equal(kit.price('1.0049'),100);
  assert.equal(kit.price('1.005'),101);
  assert.equal(kit.price('0.005'),1);
  assert.equal(tasks[2].solve(['2','1.005','饮料 1'],kit),'取消 饮料，剩余支出 1.01 元');
});
test('普通出发表述不触发多人日期投票',()=>{
  const list=[...groups,{label:'同行',items:companions}];
  assert.deepEqual(suggestScenarios(list,'杭州出发，预算超支，想调整计划'),['行程超支削减']);
});
test('无符合条件的轻松日不沿用高强度排程',()=>{
  assert.match(memories[9].solve(['2','10','山路 4 8 7'],kit),/暂不按/);
});
test('处理闰日、跨年与非法日期',()=>{
  assert.throws(()=>kit.day("2027-02-29"),/有效日期/);
  assert.match(memories[4].solve(['2029-01-01','2024-02-29 在西湖'],kit),/2032-02-29/);
  assert.match(memories[0].solve(['2027-12-31','2028-01-02','2028-01-01 2027-12-31'],kit),/连续 2 天/);
});
test('任务有循环时仍能显示其余可解锁的部分',()=>{
  const tips=games[3].solve(['桥 船\n船 桥\n湖 无','无'],kit);
  assert.match(tips,/现在可玩：湖/);
  assert.match(tips,/循环或受阻：桥、船/);
});
test('末站超出续航范围时给出断档位置',()=>{
  assert.match(transport[7].solve(['50','10','8','1001','500 1002'],kit),/从 500 公里起有断档/);
});
