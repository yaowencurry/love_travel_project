import { useState } from "react";
import { Button, Input, Popconfirm } from "antd";
import { DocumentFormatError, documentNames, downloadDocument, duplicateDocuments, removeDocument, renameDocument, storeDocument } from "../localDocuments";

/** 本机资料与服务端行程隔离。复制行程、导出同行版时均不携带附件。 */
export function LocalDocuments({plan}: {plan:string}) {
  const [names, setNames] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState("");
  const [draft, setDraft] = useState("");
  // 按名称筛选已加载的索引，不读取 PDF 内容。重名检查和查重始终覆盖完整资料夹。
  const [query,setQuery] = useState("");
  const term = query.normalize("NFKC").trim().toLowerCase();
  const matches = names.filter(name=>name.normalize("NFKC").toLowerCase().includes(term));
  const [duplicates, setDuplicates] = useState<string[][]>();
  async function update(action?: () => Promise<unknown>, readOnly=false) {
    // 下载不改变文件。若其他标签修改了索引，读取新列表时仍撤下失效的查重结果。
    if (!readOnly) setDuplicates(undefined);
    setBusy(true);
    setError("");
    try {
      await action?.();
      const next = await documentNames(plan);
      if (readOnly && JSON.stringify(next) !== JSON.stringify(names)) setDuplicates(undefined);
      if (editing && !next.includes(editing)) setEditing("");
      setNames(next);
    } catch (reason) {
      setError(reason instanceof DocumentFormatError ? reason.message :
        "操作失败，请检查浏览器存储权限和可用空间。");
    } finally {
      setBusy(false);
    }
  }
  return <details onToggle={event => {if (event.currentTarget.open) void update();}}>
    <summary>本机资料夹</summary>
    <p className="meta-line">仅保存在当前浏览器，不随行程导出或复制。清除网站数据会丢失资料，请保留原件。</p>
    <label>保存本机资料（PDF，最多 10 MB）
      <input style={{maxWidth:"100%"}} disabled={busy || !!editing} type="file" accept=".pdf" onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (!file) return;
        if (names.includes(file.name)) setError("已有同名资料，请改名后再添加。");
        else void update(async () => {
          await storeDocument(plan,file);
          // 添加成功后才解除遮住新文件的搜索条件。导入失败仍保留原查询。
          if (!file.name.normalize("NFKC").toLowerCase().includes(term)) setQuery("");
        });
      }}/>
    </label>
    {/* 改名期间固定当前列表，防止上传或刷新重排正在编辑的行。 */}
    {editing && <div className="meta-line">请先保存或取消改名，再添加资料。</div>}
    <Button size="small" disabled={busy || !!editing} onClick={()=>void update()}>刷新资料夹</Button>
    {error && <div role="alert">{error}</div>}
    {names.length>1 && <Button size="small" disabled={busy} onClick={()=>void update(async()=>{
      setDuplicates(await duplicateDocuments(plan,names));
    })}>检查重复资料</Button>}
    {duplicates && !error && <section aria-label="资料查重结果" style={{overflowWrap:"anywhere"}}>
      {duplicates.length ? "以下资料内容相同，未删除任何文件。" : "没有发现重复资料。"}
      {duplicates.map(group=><p key={group[0]}>{group.join("、")}</p>)}
    </section>}
    {!busy && !error && !names.length && <p>暂无本机资料</p>}
    {(names.length>1 || query) && <Input allowClear aria-label="搜索资料名称" placeholder="搜索资料名称" disabled={busy || !!editing}
      value={query} onChange={event=>setQuery(event.target.value)}/>}
    {!!names.length && !matches.length && <div role="status">没有匹配的资料</div>}
    {matches.map(name => <div key={name}>
      <span style={{overflowWrap:"anywhere"}}>{name}</span>
      <Button size="small" type="link" disabled={busy} aria-label={`下载 ${name}`}
        onClick={() => void update(() => downloadDocument(plan,name),true)}>下载</Button>
      <Button size="small" type="link" disabled={busy || !!editing} aria-label={`重命名 ${name}`}
        onClick={() => {setEditing(name); setDraft(name.slice(0,-4)); setError("");}}>重命名</Button>
      <Popconfirm title="从本机资料夹移除？" description={<span style={{overflowWrap:"anywhere"}}>{name}</span>} okText="确认移除" cancelText="取消"
        onConfirm={() => update(() => removeDocument(plan,name))}>
        <Button size="small" type="link" disabled={busy || !!editing} aria-label={`移除 ${name}`}>移除</Button>
      </Popconfirm>
      {editing === name && <div>
        {/* 编辑只选文件主名。原生表单支持回车提交，中文输入法组词期间不抢占按键。 */}
        <form onSubmit={event=>{
          event.preventDefault();
          if (busy || !draft.trim()) return;
          void update(async () => {
          await renameDocument(plan, name, draft);
          setEditing("");
          setQuery("");
          });
        }}>
        <Input aria-label="资料新名称" disabled={busy} value={draft} suffix=".pdf" autoFocus
          onFocus={event=>event.target.select()} onChange={event => {setDraft(event.target.value);setError("");}}/>
        <Button size="small" htmlType="submit" disabled={busy || !draft.trim()}>保存新名称</Button>
        <Button size="small" type="link" disabled={busy} onClick={() => {setEditing(""); setError("");}}>取消改名</Button>
        </form>
      </div>}
    </div>)}
  </details>;
}
