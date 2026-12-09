export async function api(path, method='GET', body) {
  const options={ method, credentials:'same-origin' }
  if(body instanceof FormData) options.body=body
  else if(body!==undefined) {
    options.body=JSON.stringify(body)
    options.headers={'Content-Type':'application/json'}
  }
  const r=await fetch('/api'+path,options)
  if(!r.ok) {
    if(r.status===401 && path!='/login') window.dispatchEvent(new Event('expired'))
    const result=await r.json().catch(()=>({}))
    const detail=result.detail
    throw new Error(typeof detail==='string'?detail:Array.isArray(detail)?detail.map(e=>e.loc.at(-1)+' '+e.msg).join('，'):'请求失败 ('+r.status+')')
  }
  return r.json()
}
export const states={queued:'准备中',running:'运行中',stopping:'停止中',stopped:'已停止',success:'成功',failed:'失败',skipped:'已跳过'}
export const kinds={task:'一次性任务',service:'常驻服务',install:'安装依赖'}
export const stamp=t=>t?new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(t*1000):'—'
export function duration(r){
  const s=Math.max(0,Math.floor((r.ended||Date.now()/1000)-r.started))
  return s<60?s+' 秒':Math.floor(s/60)+' 分 '+s%60+' 秒'
}
