<script setup>
import {computed,onMounted,onBeforeUnmount,ref} from 'vue'
import {api,stamp} from './api'
const data=ref(null),draft=ref([]),revision=ref(0),error=ref(''),busy=ref(false)
const editor=ref(null),index=ref(-1),sourceText=ref(''),selected=ref(''),preview=ref(null),now=ref(Date.now()/1000)
let timer
const dirty=computed(()=>JSON.stringify(draft.value)!==JSON.stringify(data.value?.rules??[]))
const pending=computed(()=>data.value?.pending)
const seconds=computed(()=>Math.max(0,Math.ceil((pending.value?.until??0)-now.value)))
const clone=rows=>JSON.parse(JSON.stringify(rows))
function describe(r){return r.address+' · '+r.port+'/'+r.protocol.toUpperCase()}
async function reload(){
  const next=await api('/firewall')
  data.value=next;revision.value=next.revision;draft.value=clone(next.rules)
  preview.value=null;editor.value=null
}
async function guard(fn){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await fn()}catch(e){error.value=e.message}finally{busy.value=false}
}
function edit(i=-1){
  index.value=i;preview.value=null;selected.value='';error.value=''
  editor.value=i<0?{address:'*',protocol:'tcp',port:5058,zone:data.value.defaultZone,sources:[],note:''}:clone(draft.value[i])
  sourceText.value=editor.value.sources.join('\n')
}
function pick(){
  const port=data.value.listeners[Number(selected.value)]
  if(selected.value===''||!port)return
  Object.assign(editor.value,{address:port.address,protocol:port.protocol,port:port.port,zone:port.docker?'':data.value.defaultZone,note:port.name})
}
function saveDraft(){
  const row={...editor.value,sources:sourceText.value.trim().split(/[\s,，]+/).filter(Boolean)}
  if(!row.sources.length){error.value='请至少填写一个来源';return}
  if(index.value<0)draft.value.push(row);else draft.value.splice(index.value,1,row)
  editor.value=null;preview.value=null;error.value=''
}
function remove(i){draft.value.splice(i,1);preview.value=null}
async function inspect(){preview.value=(await api('/firewall/preview','POST',{rules:draft.value,revision:revision.value})).rules}
async function apply(action){
  const body=action==='trial'?{rules:preview.value,revision:revision.value}:{token:pending.value.token}
  await api('/firewall/'+action,'POST',body);await reload()
}
function diff(a,b){return a.filter(r=>!b.some(p=>JSON.stringify(p)===JSON.stringify(r)))}
onMounted(()=>{
  guard(reload)
  timer=setInterval(()=>{now.value=Date.now()/1000;if(pending.value&&!seconds.value&&!error.value)guard(reload)},1000)
})
onBeforeUnmount(()=>clearInterval(timer))
</script>
<template>
<div class="bar"><h2>入站端口白名单</h2><div class="actions"><button :disabled="busy||dirty||!!editor" @click="guard(reload)">刷新</button><button v-if="data&&!pending" class="primary" :disabled="busy||!!editor" @click="edit()">添加端口</button></div></div>
<p v-if="error" role="alert" class="alert">{{error}}</p>
<p v-if="!data&&!error" class="quiet">读取宿主机规则…</p>
<template v-if="data">
<div v-if="pending" class="bar"><span>试用中 · {{seconds}} 秒后自动恢复</span><div class="actions"><button :disabled="busy||!seconds" @click="guard(()=>apply('rollback'))">立即回滚</button><button class="primary" :disabled="busy||!seconds" @click="guard(()=>apply('confirm'))">确认保留</button></div></div>
<section class="sheet"><div class="scroll"><table><thead><tr><th>监听地址与端口</th><th>允许来源</th><th>区域</th><th>备注</th><th>状态</th><th>操作</th></tr></thead><tbody>
<tr v-for="(r,i) in pending?.rules||draft" :key="i"><td>{{describe(r)}}</td><td>{{r.sources.join('、')}}</td><td>{{r.zone||'Docker 转发'}}</td><td>{{r.note||'—'}}</td><td>{{pending?'待确认':dirty?'草稿':'已确认'}}</td><td><div v-if="!pending" class="actions"><button :disabled="busy||!!editor" @click="edit(i)">编辑</button><button :disabled="busy||!!editor" @click="remove(i)">移除</button></div></td></tr></tbody></table></div>
<p v-if="!(pending?.rules||draft).length" class="empty">暂无托管端口，使用服务器原有策略。</p></section>
<form v-if="editor" class="form fw-form" @submit.prevent="saveDraft"><label>从监听端口选择<select v-model="selected" @change="pick"><option value="">手动填写</option><option v-for="(p,i) in data.listeners" :key="i" :value="i">{{p.name}} · {{describe(p)}} {{p.address==='::1'||p.address.startsWith('127.')?'（仅本机监听）':''}}</option></select></label>
<div class="cols"><label>监听地址<input v-model.trim="editor.address" required placeholder="* 表示 IPv4 和 IPv6"></label><label>协议<select v-model="editor.protocol"><option>tcp</option><option>udp</option></select></label></div>
<div class="cols"><label>发布端口<input v-model.number="editor.port" type="number" min="1" max="65535" required></label><label>入站区域<select v-model="editor.zone"><option value="">Docker 转发</option><option v-for="z in data.zones" :key="z">{{z}}</option></select></label></div>
<label>允许来源 IP 或 CIDR<textarea v-model="sourceText" required placeholder="每行一个，例如 192.168.10.25"></textarea></label><label>备注<input v-model="editor.note" maxlength="120"></label><div class="actions"><button type="button" @click="editor=null">取消</button><button class="primary">保存到草稿</button></div></form>
<div v-if="dirty&&!editor&&!pending" class="fw-form"><div v-for="r in diff(data.rules,draft)" :key="describe(r)">移除旧规则 {{describe(r)}} · {{r.sources.join('、')}}。移除托管后恢复系统原有策略。</div>
<div v-if="preview"><p v-for="r in preview" :key="describe(r)">仅允许 {{r.sources.join('、')}} 访问 {{describe(r)}}，其他来源的新连接将被拦截。</p></div>
<div class="actions"><button :disabled="busy" @click="guard(reload)">放弃草稿</button><button v-if="!preview" :disabled="busy" @click="guard(inspect)">预览变更</button><button v-else class="primary" :disabled="busy" @click="guard(()=>apply('trial'))">试用规则 120 秒</button></div></div>
<h3>变更记录</h3><p v-if="!data.history.length" class="quiet">尚无变更</p><details v-for="(h,i) in [...data.history].reverse()" :key="i" class="fw-event"><summary>{{stamp(h.time)}} · {{h.actor}} · {{h.action}}</summary><div v-for="r in diff(h.before,h.after)" :key="describe(r)">原规则 {{describe(r)}} · {{r.sources.join('、')}}</div><div v-for="r in diff(h.after,h.before)" :key="describe(r)">试用规则 {{describe(r)}} · {{r.sources.join('、')}}</div><p v-if="h.detail">{{h.detail}}</p></details>
</template></template>
<style scoped>
.fw-form,.fw-event{margin-block:16px}.fw-form .actions{margin-top:8px}.fw-event>summary{cursor:pointer}td{white-space:normal;overflow-wrap:anywhere}
</style>
