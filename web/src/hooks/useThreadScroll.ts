import { useLayoutEffect, useRef, useState } from "react";

/** 只跟随当前会话。读历史时不抢滚动位置，长回复从开头读，输入区升高时保持末尾可见。 */
export function useThreadScroll(id:string|null, latest:string|undefined, isUser:boolean) {
  const viewport=useRef<HTMLElement>(null);
  const pinned=useRef(true);
  // 手动跳转后优先保持末尾。按钮消失也会改变布局，不能让 ResizeObserver 又滚回段首。
  const requestedEnd=useRef(false);
  const previous=useRef<string|null>(null);
  const [away,setAway]=useState(false);
  function track(){
    const node=viewport.current;
    if(!node)return;
    pinned.current=node.scrollHeight-node.clientHeight-node.scrollTop<48;
    if(!pinned.current)requestedEnd.current=false;
    setAway(!pinned.current);
  }
  function bottom(){
    requestedEnd.current=true;
    const node=viewport.current;
    if(node)node.scrollTop=node.scrollHeight;
    track();
  }
  useLayoutEffect(()=>{
    const node=viewport.current;
    if(!node)return;
    requestedEnd.current=false;
    const changed=previous.current!==id;
    previous.current=id;
    if(changed||pinned.current||isUser){
      const answer=node.querySelector<HTMLElement>(".message-row:last-child");
      const offset=answer?answer.getBoundingClientRect().top-node.getBoundingClientRect().top+node.scrollTop:node.scrollHeight;
      node.scrollTop=Math.min(node.scrollHeight,Math.max(0,offset-12));
    }
    track();
    // 当前回复超过可读高度时保留段首；只有能完整阅读时才吸附到底部。
    const observer=new ResizeObserver(()=>{
      const reply=node.querySelector<HTMLElement>(".message-row:last-child");
      if(!requestedEnd.current&&pinned.current&&reply&&reply.offsetHeight>node.clientHeight-28){
        node.scrollTop+=reply.getBoundingClientRect().top-node.getBoundingClientRect().top-12;
        track();
      }else if(pinned.current){
        node.scrollTop=node.scrollHeight;
        track();
      }
      else track();
    });
    observer.observe(node);
    if(node.firstElementChild)observer.observe(node.firstElementChild);
    return ()=>observer.disconnect();
  },[id,latest,isUser]);
  return {viewport,away,track,bottom};
}
