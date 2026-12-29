import { useEffect, useRef, useState } from "react";
import { ArchiveBrowser } from "./ArchiveBrowser";
import { CompassOutlined, MenuOutlined } from "@ant-design/icons";
import { Button, Empty, List, Typography } from "antd";
import { HistoryOutlined, PlusOutlined } from "@ant-design/icons";
import type { RecentPlan } from "../types";

const { Text } = Typography;

export function TravelSidebar({
  stageLabels,
  plans,
  loading,
  activeSessionId,
  onNewPlan,
  onOpenPlan
}: {
  stageLabels: Readonly<Record<string, string>>;
  plans: RecentPlan[];
  loading: boolean;
  activeSessionId: string | null;
  onNewPlan: () => void;
  onOpenPlan: (sessionId: string) => void;
}) {
  const [expanded,setExpanded]=useState(false);
  // 手机菜单可以轻触外部关闭。抽屉和对话框挂载到门户，操作这些控件不算点击空白。
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!expanded) return;
    function closeOutside(event: PointerEvent) {
      if (event.target instanceof Element && !event.target.closest(".travel-sidebar,.ant-drawer,.ant-modal")) setExpanded(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.isComposing || document.querySelector(".ant-drawer-open,.ant-modal-wrap:not([style*='display: none'])")) return;
      setExpanded(false);
      trigger.current?.focus();
    }
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("keydown", escape);
    };
  }, [expanded]);
  return (
    <aside className="travel-sidebar" aria-label="旅行任务">
      <div className="travel-sidebar-head">
        <div className="travel-brand"><span className="brand-icon"><CompassOutlined/></span><Text strong>旅行手记</Text></div>
        <Button ref={trigger} className="mobile-history" aria-expanded={expanded} aria-controls="recent-trips" icon={<MenuOutlined/>} onClick={()=>setExpanded(v=>!v)}>最近行程</Button>
        <Button block icon={<PlusOutlined />} onClick={()=>{setExpanded(false);onNewPlan();}}>
          新建行程
        </Button>
      </div>
      <section id="recent-trips" className={"sidebar-plan-section"+(expanded?" mobile-open":"")} aria-label="最近任务">
        <div className="sidebar-section-title">
          <Text strong>最近行程</Text>
          <ArchiveBrowser onOpenPlan={id=>{setExpanded(false);onOpenPlan(id);}}/>

        </div>
        {plans.length ? (
          <List
            loading={loading}
            dataSource={plans.slice(0, 3)}
            renderItem={(plan) => {
              const active = activeSessionId === plan.id;
              return (
                <List.Item>
                  <button className={`sidebar-plan-row ${active ? "active" : ""}`} type="button" aria-current={active?"page":undefined} onClick={()=>{setExpanded(false);onOpenPlan(plan.id);}}>
                    <HistoryOutlined />
                    <span>
                      <Text strong>{plan.title}</Text>
                      {/* 侧栏只呈现阶段和日期，完整方案摘要仍在归档内。 */}
                      <Text className="sidebar-plan-summary">{stageLabels[plan.stage] || "行程"}{plan.date_range && ` · ${plan.date_range.start}`}</Text>
                    </span>
                  </button>
                </List.Item>
              );
            }}
          />
        ) : (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无最近任务" />
        )}
      </section>
    </aside>
  );
}
