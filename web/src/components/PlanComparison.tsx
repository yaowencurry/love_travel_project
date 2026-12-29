import { Button, Drawer } from "antd";
import type { AgentSnapshot, CandidatePlan } from "../types";

/** 只展示当前快照中的实际候选。允许先比较再带回输入区，关闭面板不会发送消息。 */
export function PlanComparison({ snapshot, selected, choose }: {
  snapshot: AgentSnapshot | null;
  selected?: string;
  choose?: (plan: CandidatePlan) => void;
}) {
  const recommendation = snapshot?.plan_evaluation?.recommended_plan_id;
  return (
    <div className="plan-comparison">
      {snapshot?.candidate_plans.map(plan => (
        <section key={plan.id}>
          <h4>{plan.title}{recommendation === plan.id && <small>推荐</small>}</h4>
          <p>{plan.summary}</p>
          {plan.strategy && plan.strategy !== plan.summary && <p>{plan.strategy}</p>}
          {plan.tradeoff && <p className="plan-tradeoff">{plan.tradeoff}</p>}
          <div>
            <span>{plan.estimated_total_cny > 0 ? "预计 ¥" + plan.estimated_total_cny.toLocaleString("zh-CN") : "价格待核实"}</span>
            {choose && <Button aria-pressed={selected === plan.id} onClick={() => choose(plan)}>
              {selected === plan.id ? "已带入回答" : "带入回答"}
            </Button>}
          </div>
        </section>
      ))}
      {!snapshot?.candidate_plans.length && <p>暂无备选方案</p>}
    </div>
  );
}

/** 独立入口直达对比，手机上无需在横向标签栏里寻找候选方案。 */
export function ComparisonDrawer({ open, close, ...props }: React.ComponentProps<typeof PlanComparison> & {
  open: boolean;
  close: () => void;
}) {
  return (
    <Drawer title="比较方案" width="min(520px,100vw)" open={open} onClose={close}>
      <PlanComparison {...props}/>
    </Drawer>
  );
}
