import { useState } from "react";
import { Button, Input, Switch, message } from "antd";
import { emptyDetails, type Companion, type Details, type LocalProfile } from "./context";
import { createLocal, editLocal } from "./store";
import "./profile.css";

/** 新增的资料留在本浏览器。多人共用设备时，组件按档案修订号重新挂载，草稿不会串档。 */
export function ProfileEditor({row,revision}:{row?:LocalProfile;revision:number}) {
  const [d,set]=useState<Details>(row?.details??emptyDetails);
  const [enabled,enable]=useState(row?.profile.enabled??true);
  const [name,rename]=useState("我的档案");
  const [error,fail]=useState("");
  function patch(value:Partial<Details>){set(current=>({...current,...value}));fail("");}
  function change(index:number,value:Partial<Companion>){
    patch({companions:d.companions.map((p,i)=>i===index?{...p,...value}:p)});
  }
  function save(){
    const city=/^[\p{L}· -]{2,24}$/u;
    if([d.home,d.origin].some(v=>v&&!city.test(v.trim())))return fail("请只填写城市名。");
    if(d.companions.some(p=>!p.role.trim() || (p.birthday && !(new Date(p.birthday+"T00:00:00")<=new Date())) ||
      (p.height && (!/^\d{2,3}$/.test(p.height)||+p.height>250))))return fail("请检查同行人称呼、生日和身高。");
    if(/证件|身份证|银行卡|密码|密钥|护照|sk-|@|\d{8}/i.test(JSON.stringify([d.home,d.origin,d.style,d.needs,d.spending,...d.companions.map(p=>p.role)])))
      return fail("请删除证件、联系方式或密钥等敏感信息。");
    try {
      const details={...d,home:d.home.trim(),origin:d.origin.trim()};
      if(!row){
        if(!/^[\w一-龥· -]{1,24}$/.test(name.trim()) || /sk-|\d{8}/i.test(name))return fail("请使用简单的档案名称。");
        createLocal(revision,{details,trips:{},profile:{name:name.trim(),enabled,learn:false,entries:[],seen:[],notes:[]}});
      }else editLocal(revision,row.profile.name,record=>{
        record.profile.enabled=enabled;
        if(!enabled||!d.history)delete record.pendingHistory;
        record.details=details;
      });
      message.success("旅行资料已保存在本机");
    }catch{fail("保存失败，请检查存储或重新打开档案。");}
  }
  const field=(key:"home"|"origin"|"style"|"needs"|"spending",title:string,placeholder:string)=>
    <label>{title}<Input value={d[key]} maxLength={key==="home"||key==="origin"?24:140} placeholder={placeholder}
      onChange={e=>patch({[key]:e.target.value})} allowClear/></label>;
  const toggle=(title:string,checked:boolean,change:(v:boolean)=>void)=>
    <div className="privacy-line">{title}<Switch aria-label={title} checked={checked} onChange={change}/></div>;
  return <section className="profile-editor">
    <div className="profile-fields">
      {!row&&<label>档案名称<Input maxLength={24} value={name} onChange={e=>rename(e.target.value)}/></label>}
      {toggle("允许规划时使用旅行记忆",enabled,enable)}
      {toggle("自动定位城市（含 IP 估算）",d.location,v=>patch({location:v}))}
      <small>首页请求浏览器定位，定位失败时用 IP 估算。手填和常用出发地优先。只带入城市名，坐标不上传。</small>
      <div className="city-fields">{field("home","常住城市","仅城市名")}{field("origin","常用出发地","未填时尝试定位")}</div>
      <strong>常用同行人</strong>
      {toggle("允许按需使用同行人资料",d.family,v=>patch({family:v}))}
      <small>请填称呼。生日仅在本机计算当前年龄，不发送生日。</small>
      {d.companions.map((p,i)=><div className="family-fields" key={i}>
        <label>称呼<Input value={p.role} maxLength={16} placeholder="如孩子" onChange={e=>change(i,{role:e.target.value})}/></label>
        <label>生日（选填）<Input type="date" value={p.birthday} onChange={e=>change(i,{birthday:e.target.value})}/></label>
        <label>身高（厘米）<Input inputMode="numeric" maxLength={3} value={p.height} onChange={e=>change(i,{height:e.target.value})}/></label>
        <Button type="text" onClick={()=>patch({companions:d.companions.filter((_,j)=>i!==j)})}>移除同行人</Button>
      </div>)}
      {d.companions.length<8 && <Button onClick={()=>patch({companions:[...d.companions,{role:"",birthday:"",height:""}]})}>添加同行人</Button>}
      <strong>旅行偏好</strong>
      {field("style","玩法与交通","如喜欢博物馆、优先高铁")}
      {field("spending","消费偏好","如偏好带早餐的酒店")}
      {field("needs","特殊需求","如不吃辣、少走台阶")}
      {toggle("记录并按需查询历史行程",d.history,v=>patch({history:v}))}
      <small>只记录开启后在本档案生成的方案目的地和天数，不读取共享列表，不代表实际到访。</small>
      {d.past.map(p=><div className="privacy-line" key={p.id}>{p.destination} · {p.days} 天
        <Button type="text" onClick={()=>patch({past:d.past.filter(t=>t.id!==p.id)})}>移除记录</Button></div>)}
      {error&&<span role="alert">{error}</span>}
      <Button type="primary" onClick={save}>保存旅行资料</Button>
    </div>
  </section>;
}
