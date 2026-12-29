import { AppearanceMenu } from "../theme/AppearanceMenu";
import {useEffect,useState} from "react";
import {createPortal} from "react-dom";
import {Button} from "antd";
import {ArrowLeftOutlined,LinkOutlined,KeyOutlined,ReadOutlined,UserOutlined} from "@ant-design/icons";
import {Coach} from "../coach/Coach";
import {ProfileEditor} from "../coach/ProfileEditor";
import {readShelf,changed,chooseLocal} from "../coach/store";
import {SourceAccounts} from "./SourceAccounts";
import {ModelKey} from "./ModelKey";
import "./personalCenter.css";

const sections=[
  {id:"profile",title:"个人资料",icon:<UserOutlined/>},
  {id:"key",title:"模型密钥",icon:<KeyOutlined/>},
  {id:"accounts",title:"平台账号",icon:<LinkOutlined/>},
  {id:"memory",title:"旅行记忆",icon:<ReadOutlined/>},
];
function currentSection(){
  const value=new URLSearchParams(window.location.search).get("settings");
  return sections.find(s=>s.id===value);
}

/** 资料切换沿用本机档案，访客可从空白表单开始。跨页发生修改时不静默覆盖在填的草稿。 */
function ProfilePage(){
  const [,refresh]=useState(0);
  const [stale,mark]=useState(false);
  useEffect(()=>{
    const sync=()=>{mark(false);refresh(n=>n+1);};
    const storage=(e:StorageEvent)=>{if(!e.key||e.key==="travel:coach:v1"||e.key==="travel:active-profile:v1")mark(true);};
    window.addEventListener(changed,sync);
    window.addEventListener("storage",storage);
    return ()=>{window.removeEventListener(changed,sync);window.removeEventListener("storage",storage);};
  },[]);
  let state:ReturnType<typeof readShelf>;
  try{state=readShelf();}catch{return <p role="alert">无法读取本机资料，请检查浏览器存储权限。</p>;}
  const {shelf,current,names}=state;
  return <>
    <p>资料保存在当前浏览器。规划时按需读取已允许的内容，线上新行程按浏览器隔离，旧共享行程仍可见。</p>
    {names.length>0&&<label className="profile-picker">当前档案
      <select value={current?.profile.name??""} onChange={e=>{
        try{chooseLocal(e.target.value);}catch{mark(true);}
      }}>
        <option value="">退出当前档案</option>
        {names.map(n=><option key={n}>{n}</option>)}
      </select>
    </label>}
    {stale?<p role="alert">其他页面已修改档案。<Button onClick={()=>mark(false)}>读取最新资料</Button></p>:
      <ProfileEditor key={JSON.stringify([shelf.rev,current?.profile.name])} row={current} revision={shelf.rev}/>}
  </>;
}

/** 使用独立设置地址，保留原会话的 hash 和挂载状态，返回时不会重启规划或丢失聊天草稿。 */
export function PersonalCenter({sessionId}:{sessionId?:string}){
  const [active,set]=useState(currentSection);
  useEffect(()=>{
    const read=()=>set(currentSection());
    window.addEventListener("popstate",read);
    return ()=>window.removeEventListener("popstate",read);
  },[]);
  function navigate(id?:string){
    const url=new URL(window.location.href);
    if(id)url.searchParams.set("settings",id);
    else url.searchParams.delete("settings");
    // 只把栏目名写入地址栏。切换栏目复用历史项，浏览器返回可一步回到对话。
    if(active)window.history.replaceState(null,"",url);
    else window.history.pushState(null,"",url);
    set(currentSection());
  }
  useEffect(()=>{
    if(!active)return;
    const app=document.querySelector<HTMLElement>(".thread-app");
    const title=document.title;
    document.title=active.title+" · 旅行手记";
    if(app)app.inert=true;
    // 进入设置后焦点离开聊天输入框，数字和回车键不能触发背后的行程选择。
    document.querySelector<HTMLElement>(".settings-column h2")?.focus({preventScroll:true});
    const onKey=(e:KeyboardEvent)=>{
      if(e.key==="Escape"&&!e.isComposing){e.preventDefault();e.stopPropagation();navigate();}
    };
    document.addEventListener("keydown",onKey);
    return ()=>{if(app)app.inert=false;document.title=title;document.removeEventListener("keydown",onKey);};
  },[active]);
  return <>
    <Button aria-label="个人中心" type="text" className="personal-entry" icon={<UserOutlined/>}
      onClick={()=>navigate("profile")}><span>个人中心</span></Button>
    {active&&createPortal(<div className="settings-page">
      <aside>
        <div className="settings-actions">
          <Button aria-label="返回行程" type="text" icon={<ArrowLeftOutlined/>} onClick={()=>navigate()}>返回行程</Button>
          <AppearanceMenu />
        </div>
        <h1>个人中心</h1>
        <nav aria-label="个人中心设置">{sections.map(s=>
          <button aria-label={s.title} key={s.id} type="button" aria-current={s===active?"page":undefined}
            onClick={()=>navigate(s.id)}>{s.icon}{s.title}</button>)}</nav>
      </aside>
      <main className="settings-body" key={active.id}>
        <div className="settings-column">
          <h2 tabIndex={-1}>{active.title}</h2>
          {active.id==="profile"?<ProfilePage/>:active.id==="key"?<ModelKey/>:active.id==="accounts"?<SourceAccounts/>:<Coach sessionId={sessionId}/>}
        </div>
      </main>
    </div>,document.body)}
  </>;
}
