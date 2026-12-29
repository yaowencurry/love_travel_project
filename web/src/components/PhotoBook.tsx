import { useEffect, useRef, useState } from "react";
import { Button } from "antd";
import { downloadText } from "../downloadText";

type Photo={day:number;url:string;name:string;caption:string;star:boolean};

/** 只有用户点击放映才自动切换，退出大图即卸载定时器。键盘与按钮共用循环索引。 */
function Viewer({photos,start,play,close}:{photos:Photo[];start:number;play:boolean;close:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null);
  const [index,show]=useState(start);
  const [running,toggle]=useState(play);
  const photo=photos[index];
  const size=photos.length;
  function move(step:number) {show(previous=>(previous+step+size)%size)}
  useEffect(()=>{dialog.current?.showModal()},[]);
  useEffect(()=>{
    if (!running || size<2) return;
    const timer=window.setInterval(()=>show(previous=>(previous+1)%size),3000);
    return ()=>window.clearInterval(timer);
  },[running,size]);
  return <dialog ref={dialog} aria-label="照片大图" onClose={close} onKeyDown={event=>{
    if (event.key==="ArrowLeft") move(-1);
    if (event.key==="ArrowRight") move(1);
  }}>
    <img src={photo.url} alt={photo.name}/>
    <p>{photo.caption || photo.name}</p>
    <output>{index+1} / {size}</output>
    {size>1 && <>
      <Button onClick={()=>move(-1)}>上一张</Button>
      <Button onClick={()=>move(1)}>下一张</Button>
      <Button onClick={()=>toggle(!running)}>{running?"暂停放映":"继续放映"}</Button>
    </>}
    <Button onClick={()=>dialog.current?.close()}>关闭大图</Button>
  </dialog>;
}

/** 照片不进归档和浏览器存储。逐张解码校验，移除、加载失败和卸载时释放本机对象地址。 */
export function PhotoBook({day}:{day:number}) {
  const [photos,setPhotos]=useState<Photo[]>([]);
  const [starred,filter]=useState(false);
  const [busy,loading]=useState(false);
  const [notice,notify]=useState("");
  const [viewer,view]=useState<{start:number;play:boolean}>();
  const urls=useRef(new Set<string>());
  useEffect(()=>{
    const pool=urls.current;
    return ()=>{pool.forEach(url=>URL.revokeObjectURL(url));pool.clear()};
  },[]);
  const visible=photos.filter(photo=>photo.day===day && (!starred || photo.star));
  function release(url:string) {
    urls.current.delete(url);
    URL.revokeObjectURL(url);
  }
  async function add(files:File[]) {
    loading(true);
    const added:Photo[]=[];
    for (const file of files.slice(0,30-photos.length)) {
      if (!["image/jpeg","image/png","image/webp"].includes(file.type) || file.size>10*1024*1024) continue;
      const url=URL.createObjectURL(file);
      urls.current.add(url);
      const image=new Image();
      image.src=url;
      try {await image.decode()} catch {
        if (!urls.current.has(url)) return;
        release(url);continue;
      }
      if (!urls.current.has(url)) return;
      added.push({day,url,name:file.name,caption:"",star:false});
    }
    setPhotos(current=>[...current,...added]);
    notify(`第 ${day} 天添加 ${added.length} 张，跳过 ${files.length-added.length} 张`);
    filter(false);loading(false);
  }
  function update(photo:Photo,patch:Partial<Photo>) {
    setPhotos(current=>current.map(item=>item.url===photo.url?{...item,...patch}:item));
  }
  const captions=visible.filter(photo=>photo.caption.trim()).map(photo=>`${photo.name}\n${photo.caption}`).join("\n\n");
  return <details className="photo-book">
    <summary>当天照片与放映</summary>
    <p>仅此页面暂存，刷新或离开会清空。每趟限 30 张，每张不超过 10 MB，支持 JPEG、PNG、WebP。</p>
    <label>添加当天照片<input type="file" accept="image/jpeg,image/png,image/webp" multiple disabled={busy||photos.length>=30}
      onChange={event=>{const files=Array.from(event.target.files||[]);event.target.value="";void add(files)}}/></label>
    <p role="status">{busy?"正在检查照片":notice}</p>
    <label><input type="checkbox" checked={starred} onChange={event=>filter(event.target.checked)}/>只看精选</label>
    <Button disabled={visible.length<2 || busy} onClick={()=>view({start:0,play:true})}>放映照片</Button>
    <Button disabled={!captions} onClick={()=>downloadText(`第${day}天图注.txt`,captions)}>下载图注</Button>
    <div className="day-photos">
      {visible.map((photo,index)=><figure key={photo.url}>
        <button type="button" disabled={busy} onClick={()=>view({start:index,play:false})}><img src={photo.url} alt={photo.name}/></button>
        <figcaption>{photo.name}</figcaption>
        <input placeholder="写下图注" maxLength={300} aria-label={`${photo.name} 图注`} value={photo.caption} onChange={event=>update(photo,{caption:event.target.value})}/>
        <Button size="small" onClick={()=>update(photo,{star:!photo.star})}>{photo.star?"取消精选":"加入精选"}</Button>
        <Button size="small" onClick={()=>{release(photo.url);setPhotos(photos.filter(item=>item.url!==photo.url))}}>移除照片</Button>
      </figure>)}
    </div>
    {viewer && <Viewer photos={visible} {...viewer} close={()=>view(undefined)}/>}
  </details>;
}
