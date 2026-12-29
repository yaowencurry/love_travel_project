import { List, Typography } from "antd";
import type { ToolEventData } from "../types";
import { reviewLabel, shopLink, toolHint } from "../selectors/tripArtifacts";

/** 门店资料来自本次工具事件。与模型建议分开，避免把候选列表误认成已安排的餐次。 */
export function DianpingShops({event}: {event: ToolEventData}) {
  const result = event.dianping;
  if (!result?.shops.length) return <Typography.Paragraph>{toolHint(event)}</Typography.Paragraph>;
  return <section aria-label="大众点评候选餐厅" style={{overflowWrap:"anywhere"}}>
    <Typography.Title level={5}>大众点评 · {result.query.city} · {result.query.keyword}</Typography.Title>
    <List dataSource={result.shops} renderItem={shop => {
      const href = shopLink(shop.url);
      return <List.Item key={shop.url}>
        <div style={{minWidth:0}}>
          {href ? <a href={href} style={{display:"inline-flex",alignItems:"center",minHeight:40}} target="_blank" rel="noreferrer">{shop.name} ↗</a> : shop.name}
          <div className="meta-line">{[shop.region, shop.category, shop.rating && `评分 ${shop.rating}`,
            shop.averagePrice || "人均待核实", reviewLabel(shop.reviewCount)].filter(Boolean).join(" · ")}</div>
          {shop.dishes?.length ? <div>推荐菜 · {shop.dishes.join("、")}</div> : null}
          {shop.address && <div>{shop.address}</div>}
          {shop.openingHours && <div>营业时间 · {shop.openingHours}</div>}
          {/* 只显示当前门店明确返回的字段，保留商家原文，不替用户判断过敏风险。 */}
          {typeof shop.highChair === "boolean" && <div>儿童椅 · {shop.highChair ? "有" : "无"}</div>}
          {shop.allergenInfo && <div>过敏原信息 · {shop.allergenInfo}</div>}
          {shop.veganInfo && <div>纯素信息 · {shop.veganInfo}</div>}
        </div>
      </List.Item>;
    }}/>
    <Typography.Paragraph type="secondary">人均仅供参考，出发前请打开店铺核实营业时间和价格。</Typography.Paragraph>
  </section>;
}
