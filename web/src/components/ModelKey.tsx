import {useEffect,useRef,useState} from "react";
import {Button} from "antd";
import {configureKey,keyState,temporaryKey,persistTemporaryKey} from "../modelAccess";
import "./modelKey.css";

/** 密钥表单与旅行档案独立。只将启用状态交给 React，离开前清空未提交的密码框。 */
export function ModelKey(){
  const input=useRef<HTMLInputElement>(null);
  const [status,update]=useState(keyState);
  const [legacy,mark]=useState(temporaryKey);
  const [error,warn]=useState("");
  const [notice,say]=useState("");
  useEffect(()=>{
    // 其他标签页更换了密钥时同步状态，不把新旧值回显到表单。
    function sync(){update(keyState());mark(temporaryKey());say("");}
    window.addEventListener("storage",sync);
    return ()=>window.removeEventListener("storage",sync);
  },[]);
  function save(action:"save"|"clear"|"keep"){
    try{
      if(action==="keep")persistTemporaryKey();
      else configureKey(action==="clear"?null:input.current?.value??"");
      if(input.current)input.current.value="";
      update(keyState());mark(temporaryKey());warn("");
      say(action==="clear"?"已恢复平台密钥":"已保存，首次请求时验证密钥");
    }catch(e){warn(e instanceof Error?e.message:"保存失败，请重试。");say("");}
  }
  return <form className="model-key-form" autoComplete="off" onSubmit={event=>{event.preventDefault();save("save");}}>
    <strong>DeepSeek</strong>
    <p>{status==="personal"?"当前使用个人密钥。调用费用由你的 DeepSeek 账户承担，失败时不会切回平台。":
      status==="platform"?"当前使用平台密钥。保存后，新发起的模型请求将使用你的个人密钥。":
      "密钥读取异常，模型请求已暂停。请重新配置或恢复平台密钥。"}</p>
    {legacy&&<div>旧密钥仅在当前标签页有效。<Button onClick={()=>save("keep")}>保存在此浏览器</Button></div>}
    <label htmlFor="travel-deepseek-key">{status==="personal"?"更换 API Key":"DeepSeek API Key"}</label>
    <input ref={input} id="travel-deepseek-key" type="password" placeholder="sk-…" autoComplete="off"
      aria-describedby="key-usage" spellCheck={false} onChange={()=>{warn("");say("");}}/>
    <small id="key-usage">密钥以明文保存在此浏览器的本地存储，关闭页面后仍有效，所有本机档案共用。请勿在共享设备上保存。调用时经本站后端转发至 DeepSeek，服务端不保存密钥。</small>
    {error&&<div role="alert">{error}</div>}
    {notice&&<span className="saved-state" role="status">{notice}</span>}
    <div className="model-key-actions">
      {status!=="platform"&&<Button type="text" onClick={()=>save("clear")}>清除并恢复平台密钥</Button>}
      <Button type="primary" htmlType="submit">使用个人密钥</Button>
    </div>
  </form>;
}
