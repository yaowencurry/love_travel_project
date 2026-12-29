import {useEffect, useState} from "react";
import {Input, Spin} from "antd";

type Example = {section:string; title:string; sample:string};

/** 示例从同一规则注册表获取，只有用户展开后才请求。合成输入只能回填，不能触发规划。 */
function isExample(x:unknown):x is Example {
  return !!x && typeof x==="object" && "section" in x && typeof x.section==="string"
    && "title" in x && typeof x.title==="string" && "sample" in x && typeof x.sample==="string";
}

export function ExamplePicker({text,insert}:{text:string;insert:(example:string)=>void}){
  const [open,setOpen]=useState(false);
  const [query,setQuery]=useState("");
  const [data,setData]=useState<Example[]>();
  const [error,setError]=useState(false);
  useEffect(()=>{
    if(!open||data)return;
    const controller=new AbortController();
    setError(false);
    fetch("/api/planning/examples",{signal:controller.signal}).then(async response=>{
      if(!response.ok)throw Error();
      const examples:unknown=await response.json();
      if(!Array.isArray(examples)||!examples.every(isExample))throw Error();
      if(!controller.signal.aborted)setData(examples);
    }).catch(()=>{if(!controller.signal.aborted)setError(true)});
    return ()=>controller.abort();
  },[open,data]);
  const filtered=data?.filter(x=>(x.title+x.section+x.sample).includes(query.trim()));
  return <details className="basis-samples" onToggle={event=>setOpen(event.currentTarget.open)}>
    <summary>查看输入示例</summary>
    {open&&<>
      <p>选一句补入草稿，修改数字后再预览。不会自动发送。</p>
      <Input aria-label="查找规划示例" placeholder="试试搜「雨天」或「步行」" allowClear
        value={query} onChange={e=>setQuery(e.target.value)}/>
      {error?<p role="alert">暂时无法读取示例，请收起后重试。</p>:!filtered?
        <p role="status"><Spin size="small"/> 正在读取示例…</p>:
        <div className="basis-example-list">
          <small role="status">{filtered.length?filtered.length+" 个示例":"换个词试试，也可以直接描述需求。"}</small>
          {filtered.map(item=><button key={item.title} disabled={text.includes(item.sample)}
            type="button" onClick={()=>insert(item.sample)}>
            <b>{item.title}</b><br/>{item.sample}
          </button>)}
        </div>}
    </>}
  </details>;
}
