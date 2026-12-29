import { Empty, List, Typography } from "antd";
import { HistoryOutlined } from "@ant-design/icons";
import type { RecentPlan } from "../types";

const { Text } = Typography;

export function RecentPlans({
  plans,
  loading,
  onOpen
}: {
  plans: RecentPlan[];
  loading: boolean;
  onOpen: (sessionId: string) => void;
}) {
  return (
    <section className="recent-plans" aria-label="最近任务">
      <div className="recent-plans-head">
        <Text strong>最近任务</Text>
        <Text className="recent-plans-note">最多 3 个</Text>
      </div>
      {plans.length ? (
        <List
          loading={loading}
          dataSource={plans.slice(0, 3)}
          renderItem={(plan) => (
            <List.Item>
              <button className="recent-plan-row" type="button" onClick={() => onOpen(plan.id)}>
                <HistoryOutlined />
                <span>
                  <Text strong>{plan.title}</Text>
                  <Text className="recent-plan-summary">{plan.summary || plan.stage}</Text>
                </span>
              </button>
            </List.Item>
          )}
        />
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无最近任务" />
      )}
    </section>
  );
}
