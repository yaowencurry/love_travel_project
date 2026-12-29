import {useCallback, useEffect, useRef, useState} from "react";
import {Button} from "antd";

const names = {dianping:"大众点评", xhs:"小红书"};
type Channel = keyof typeof names;
const labels = {
  disabled:"此环境暂未开放", off:"未连接", starting:"正在获取登录码…", scan:"请用对应 App 扫码并确认",
  connected:"已连接", expired:"登录码已失效，请重新扫码", failed:"未获取到登录码，请重新获取",
  retrying:"平台响应较慢，正在重新获取…", timeout:"平台响应超时，请重新获取",
  verification:"请在大众点评 App 完成安全验证后重试", restricted:"平台暂时限制了登录，请稍后重试",
};
type Binding = {state:keyof typeof labels; image?:string};
type Accounts = {[K in Channel]:Binding};
const url="/api/source-accounts";
const starting=(item:Binding)=>item.state==="starting"||item.state==="retrying";
const pending=(item:Binding)=>starting(item)||item.state==="scan";
type Action="start"|"cancel"|"disconnect";

/** 只保留当前页面最近一次请求。读状态超时可自动恢复，写操作永不自动重放。 */
function useAccounts(){
  const [data,setData]=useState<Accounts>();
  const [error,report]=useState("");
  const [busy,setBusy]=useState(false);
  const current=useRef<AbortController | undefined>(undefined);
  const failures=useRef(0);
  const [attempt,setAttempt]=useState(0);
  const load=useCallback(async(channel?:Channel,action?:Action)=>{
    current.current?.abort();
    const ctrl=new AbortController();
    current.current=ctrl;
    const timer=setTimeout(()=>ctrl.abort(),7500);
    if(channel)setBusy(true);
    try{
      if(channel){
        const result=await fetch(url+"/"+channel+(action==="cancel"?"?cancel_only=true":""),{
          method:action==="start"?"POST":"DELETE",signal:ctrl.signal,
          headers:{"X-Travel-Source":"settings"},cache:"no-store"});
        if(!result.ok)throw Error(result.status===429?"扫码人数较多，请稍后再试。":"操作失败，请确认浏览器允许 Cookie 后重试。");
        // 直接使用启动或取消的响应，避免多等一次网络回读。后续轮询以服务端状态为准。
        const item:Binding=await result.json();
        if(ctrl===current.current)setData(old=>old&&({...old,[channel]:item}));
      }else{
        const response=await fetch(url,{signal:ctrl.signal,cache:"no-store"});
        if(!response.ok)throw Error("无法读取连接状态。");
        const next:Accounts=await response.json();
        if(ctrl===current.current)setData(next);
      }
      if(ctrl===current.current){failures.current=0;setAttempt(0);report("");}
    }catch(e){
      if(ctrl!==current.current)return;
      // 第一次网络中断时自动重新读状态，保留已经显示的有效码。连续失败允许手动恢复。
      if(!channel||ctrl.signal.aborted){
        failures.current++;
        setAttempt(failures.current);
        report(failures.current<3?"网络较慢，正在重新读取登录状态…":"连接中断，请刷新登录状态。");
      }else report(e instanceof Error?e.message:"无法连接，请重试。");
    }finally{
      clearTimeout(timer);
      if(ctrl===current.current)setBusy(false);
    }
  },[]);
  useEffect(()=>{
    void load();
    return ()=>{current.current?.abort();current.current=undefined;};
  },[load]);
  useEffect(()=>{
    if(busy||attempt>=3)return;
    const items=data?Object.values(data):[];
    if(!attempt&&!items.some(pending))return;
    // 浏览器挂起后台标签页时可能不运行定时器。恢复前台或网络后立即重新确认。
    const refresh=()=>{if(!document.hidden)void load();};
    const timer=setTimeout(refresh,attempt?1400:items.some(starting)?900:2300);
    document.addEventListener("visibilitychange",refresh);
    window.addEventListener("online",refresh);
    return ()=>{
      clearTimeout(timer);
      document.removeEventListener("visibilitychange",refresh);
      window.removeEventListener("online",refresh);
    };
  },[data,busy,attempt,load]);
  return {data,error,busy,load};
}

/** 扫码图只留在设置页内存，页面不接触第三方 Cookie、密码或浏览器票据。 */
export function SourceAccounts(){
  const {data,error,busy,load}=useAccounts();
  return <>
    <p>用自己的账号查餐厅和旅行笔记。连接后，规划时可按需查询公开资料，结果会保存在你的行程中。</p>
    <p>登录凭据保存在服务器，仅当前浏览器可用。共用设备请先解除连接。换设备或清除 Cookie 后需要重新扫码，也无法找回此浏览器的私有行程。</p>
    {error&&<p role="alert">{error} <Button disabled={busy} onClick={()=>void load()}>刷新状态</Button></p>}
    {!error&&!data&&<p role="status">正在读取连接状态…</p>}
    {data&&(["dianping","xhs"] as const).map(key=>{
      const item=data[key],active=pending(item),linked=item.state==="connected";
      return <section key={key} className="source-account">
        <div><strong>{names[key]}</strong><span role="status">{labels[item.state]}</span></div>
        {item.state!=="disabled"&&<Button disabled={busy} onClick={()=>void load(key,linked?"disconnect":active?"cancel":"start")}>
          {linked?"解除连接":active?"取消扫码":item.state==="off"?"扫码登录":"重新获取"}
        </Button>}
        {starting(item)&&!error&&<Button type="link" disabled={busy} onClick={()=>void load()}>刷新状态</Button>}
        {item.state==="scan"&&item.image&&<img alt={names[key]+"登录二维码"} src={"data:image/png;base64,"+item.image}/>}
      </section>;
    })}
    <p>旧共享行程不会使用已连接的账号。请新建行程或复制已完成的方案。</p>
  </>;
}
