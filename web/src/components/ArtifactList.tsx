import { BookOutlined, CameraOutlined, CloudOutlined, CoffeeOutlined, CompassOutlined,
  FileTextOutlined, GlobalOutlined, ProfileOutlined, ReadOutlined, RightOutlined,
  ShoppingOutlined, WalletOutlined } from "@ant-design/icons";
import type { AgentSession, AgentSnapshot } from "../types";
import { trusted, yuan } from "../deals/types";
import type { ArtifactItem, ArtifactKey } from "../selectors/tripArtifacts";

const icons = {context:CloudOutlined, itinerary:FileTextOutlined, sources:GlobalOutlined,notes:BookOutlined, quotes:ShoppingOutlined,
  bookings:ProfileOutlined, budget:WalletOutlined, meals:CoffeeOutlined, photos:CameraOutlined,
  candidates:CompassOutlined, trace:ReadOutlined, thinking:ReadOutlined};

/** 桌面右栏和窄屏抽屉使用同一份数据。未产生的资料不显示数量占位。 */
export function ArtifactList({items,select}:{items:ArtifactItem[];select:(tab:ArtifactKey)=>void}) {
  return <div className="artifact-list">
    {!items.length && <p>查询到的天气、攻略和行程会显示在这里。</p>}
    {items.map(item=>{
      const Icon=icons[item.tab];
      return <button key={item.title} type="button" onClick={()=>select(item.tab)}>
        <Icon aria-hidden="true"/><span><strong>{item.title}</strong><small>{item.hint}</small></span><RightOutlined aria-hidden="true"/>
      </button>;
    })}
  </div>;
}

/** 订单仅来自原有模拟订单和手工登记。搜索到的报价不会被计入。 */
export function Bookings({session,snapshot}:{session:AgentSession;snapshot:AgentSnapshot|null}) {
  const reservations=session.reservations ?? [];
  const bookings=snapshot?.bookings ?? [];
  const quotes=snapshot ? [...snapshot.transport_options,...snapshot.hotel_options,...snapshot.attraction_options] : [];
  return <section className="artifact-records">
    {!reservations.length&&!bookings.length&&<p>暂无订单。生成行程不会自动下单。可在「打开行程」的「预订」中登记已订项目。</p>}
    {reservations.map((item,i)=><div key={i}><strong>{item.name}</strong><p>已登记 · {item.date} {item.deadline.slice(0,5)} · {item.place.name}</p></div>)}
    {bookings.map(item=><div key={item.id}><strong>{quotes.find(q=>q.id===item.quote_id)?.name ?? "历史模拟订单"}</strong>
      <p>模拟记录 · {item.status==="mock_confirmed"?"已模拟确认":"未执行"}，未支付或预订。</p></div>)}
  </section>;
}

/** 保留外部查价记录的原始时间与跳转规则，避免历史价格被当作实时库存。 */
export function OfferHistory({session}:{session:AgentSession}) {
  return <section className="artifact-records">{session.messages.map(m=>m.results?.offers.length ?
    <div key={m.id}><strong>{m.results.query.destination} · {m.results.source ?? "Trip.com"} 查价记录</strong><p>{m.results.checked}</p>
      {m.results.offers.map(offer=><p key={offer.id}>{trusted(offer.link)?
        <a target="_blank" rel="noreferrer" href={offer.link}>{offer.title}</a>:offer.title} · {yuan(offer.total)} · {offer.basis}</p>)}
    </div>:null)}</section>;
}
