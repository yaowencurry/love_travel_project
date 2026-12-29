/** 每份 PDF 用行程编号和文件名作为联合键。列表只读文件名，用户下载或查重时再读文件。 */
function openDocuments(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open("travel-documents", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("pdf");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

/** 等事务提交再更新界面。存储空间不足时，即使单个请求成功也可能回滚。 */
async function documentRequest<Result>(mode: IDBTransactionMode, run: (store: IDBObjectStore) => IDBRequest<Result>) {
  const database = await openDocuments();
  try {
    return await new Promise<Result>((resolve, reject) => {
      const transaction = database.transaction("pdf", mode);
      const request = run(transaction.objectStore("pdf"));
      transaction.oncomplete = () => resolve(request.result);
      transaction.onabort = () => reject(transaction.error);
    });
  } finally {
    database.close();
  }
}

export async function documentNames(plan: string) {
  const range = IDBKeyRange.bound([plan], [plan, []], false, true);
  const keys = await documentRequest("readonly", store => store.getAllKeys(range));
  return keys.flatMap(key => Array.isArray(key) && typeof key[1] === "string" ? [key[1]] : []);
}

export class DocumentFormatError extends Error {}

/** 新键写入和旧键删除共用一个事务。使用 add 保证并发改名冲突时整笔回滚。 */
export async function renameDocument(plan: string, previous: string, draft: string) {
  const stem = draft.trim().replace(/\.pdf$/i, "").trim();
  if (!stem || stem.length > 80 || /[\\/:*?"<>|\u0000-\u001f]/.test(stem) || /^\.+$/.test(stem)) {
    throw new DocumentFormatError("请填写有效文件名，最多 80 字，不含路径或特殊符号。");
  }
  const name = `${stem}.pdf`;
  if (name === previous) return;
  try {
    const source: unknown = await documentRequest("readwrite", store => {
      const request = store.get([plan, previous]);
      request.onsuccess = () => {
        const file: unknown = request.result;
        if (!(file instanceof Blob)) return;
        store.add(file, [plan, name]);
        store.delete([plan, previous]);
      };
      return request;
    });
    if (!(source instanceof Blob)) throw new DocumentFormatError("原资料已不存在，请重新打开资料夹。");
  } catch (reason) {
    if (reason instanceof DOMException && reason.name === "ConstraintError") {
      throw new DocumentFormatError("已有同名资料，请换一个名称。");
    }
    throw reason;
  }
}

export async function storeDocument(plan:string, file:File) {
  // 只检查扩展名和签名，避免误选文件。资料仅供下载，不在应用中执行或预览。
  if (!/\.pdf$/i.test(file.name) || file.size > 10 * 1024 * 1024 || await file.slice(0,5).text() !== "%PDF-") {
    throw new DocumentFormatError("只支持 10 MB 以内的 PDF 文件。");
  }
  return documentRequest("readwrite", store => store.add(file,[plan,file.name]));
}

export function removeDocument(plan:string, name:string) {
  return documentRequest("readwrite", store => store.delete([plan,name]));
}

async function readDocument(plan:string, name:string) {
  const file: unknown = await documentRequest("readonly", store => store.get([plan,name]));
  if (!(file instanceof Blob)) throw new Error("资料不存在");
  return file;
}

/** 逐份计算摘要，避免同时展开多份 10 MB 的文件。只返回同组文件名，不写库也不联网。 */
export async function duplicateDocuments(plan:string, names:string[]) {
  if (!crypto.subtle) throw new DocumentFormatError("当前浏览器环境不支持安全摘要，无法查重。");
  const groups = new Map<string,string[]>();
  for (const name of names) {
    const file = await readDocument(plan,name);
    const digest = await crypto.subtle.digest("SHA-256",await file.arrayBuffer());
    const key = new Uint8Array(digest).join(",");
    const group = groups.get(key) ?? [];
    group.push(name);
    groups.set(key,group);
  }
  return [...groups.values()].filter(group => group.length>1);
}

export async function downloadDocument(plan:string, name:string) {
  const file = await readDocument(plan,name);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
