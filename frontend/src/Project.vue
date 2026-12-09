<script setup>
import {ref,watch,computed,defineAsyncComponent,onBeforeUnmount} from 'vue'
import {api} from './api'
import {FileCode,Upload,Play,RotateCw,Folder,FolderOpen,Save,Package,FilePlus} from 'lucide-vue-next'
const CodeEditor=defineAsyncComponent(()=>import('./CodeEditor.vue'))
const reading=ref(false)
const codeUpload=ref(null),createDialog=ref(null),fileName=ref(''),createError=ref('')
function openCreate(){
  createError.value=''
  const slash=path.value.lastIndexOf('/')
  fileName.value=slash<0?'':path.value.slice(0,slash+1)
  createDialog.value.showModal()
}
async function createFile(){
  if(busy.value)return
  busy.value=true;createError.value=''
  try{
    const result=await api(base.value+'/files','POST',{path:fileName.value.trim()})
    files.value=await api(base.value+'/files')
    for(const dir of folded.value)if(result.path.startsWith(dir+'/'))folded.value.delete(dir)
    await read(result.path)
    createDialog.value.close()
    emit('notice','已创建 '+result.path)
  }catch(e){createError.value=e.message}finally{busy.value=false}
}
const props=defineProps({project:Object,initialTab:String,drafts:Map,serviceActive:Boolean})
const emit=defineEmits(['error','changed','run','notice'])
const tab=ref(props.initialTab||'文件'), files=ref([]),path=ref(''),source=ref(''),deps=ref({wheels:[]}),config=ref({}),argText=ref('[]'),envText=ref('{}'),runArgs=ref('[]'),inputs=ref([]),busy=ref(false)
const base=computed(()=>'/projects/'+props.project.id)
const saved=ref(''),drafts=props.drafts,folded=ref(new Set())
const dirty=computed(()=>source.value!==saved.value)
onBeforeUnmount(()=>{if(path.value&&dirty.value)drafts.set(path.value,source.value)})
const editable=file=>/\.(py|json|ya?ml|toml|txt|ini|cfg|csv|md|conf)$/i.test(file)
function parseArgs(raw){
  let value
  try{value=JSON.parse(raw)}catch{}
  if(!Array.isArray(value)||!value.every(x=>typeof x==='string'))throw Error('参数应为 JSON 字符串数组，例如 ["--delay","2"]')
  return value
}
function parseEnv(raw){
  let value
  try{value=JSON.parse(raw)}catch{}
  if(!value||Array.isArray(value)||typeof value!=='object'||Object.values(value).some(v=>typeof v!=='string'))throw Error('环境变量应为 JSON 对象，变量值须为字符串')
  return value
}
async function guard(fn){if(busy.value)return;busy.value=true;try{await fn()}catch(e){emit('error',e.message)}finally{busy.value=false}}
async function read(p){
  if(path.value && dirty.value) drafts.set(path.value,source.value)
  else drafts.delete(path.value)
  reading.value=true
  try{
    const result=await api(base.value+'/source?path='+encodeURIComponent(p))
    path.value=p
    saved.value=result.text
    source.value=drafts.get(p)??result.text
  }finally{reading.value=false}
}
function toggleFolder(key){
  if(folded.value.has(key)) folded.value.delete(key)
  else folded.value.add(key)
}
async function load(){
  const p=props.project
  config.value={...p};argText.value=JSON.stringify(p.args);envText.value=JSON.stringify(p.env,null,2);runArgs.value=argText.value
  files.value=await api(base.value+'/files');deps.value=await api(base.value+'/deps')
  const selected=files.value.includes(path.value)?path.value:p.entry
  if(files.value.includes(selected))await read(selected)
}
watch(()=>props.project.id,()=>guard(load),{immediate:true})
const tree=computed(()=>{
  const result=[],seen=new Set()
  for(const file of files.value){
    const parts=file.split('/')
    parts.forEach((name,i)=>{const key=parts.slice(0,i+1).join('/');if(!seen.has(key)){result.push({key,name,level:i,dir:i<parts.length-1});seen.add(key)}})
  }
  return result.filter(f=>!Array.from(folded.value).some(dir=>f.key.startsWith(dir+'/')))
})
async function upload(event,isDeps){
  const chosen=[...event.target.files];event.target.value=''
  await guard(async()=>{for(const f of chosen){const data=new FormData();data.append('file',f);await api(base.value+'/upload?deps='+isDeps,'POST',data)}
    await load();emit('notice','已导入 '+chosen.length+' 个文件')})
}
async function save(){
  if(!dirty.value)return
  const value=source.value
  await api(base.value+'/source?path='+encodeURIComponent(path.value),'PUT',{text:value})
  saved.value=value
  drafts.delete(path.value)
  emit('notice','已保存代码，下次启动生效')
}
async function settings(){await api(base.value,'PUT',{...config.value,args:parseArgs(argText.value),env:parseEnv(envText.value)});runArgs.value=argText.value;emit('changed');emit('notice','项目设置已保存')}
async function run(action){
  const d=new FormData()
  if(action==='run'){d.append('args',JSON.stringify(parseArgs(runArgs.value)));for(const f of inputs.value)d.append('files',f)}
  const r=await api(base.value+'/'+action,'POST',d)
  emit('run',r.id)
}
</script>
<template>
<div class="tabs"><button v-for="t in ['文件','依赖管理','运行','项目设置']" :key="t" :aria-pressed="tab===t" :class="{selected:tab===t}" @click="tab=t">{{t}}</button></div>
<fieldset :disabled="busy" class="card">
<template v-if="tab==='文件'">
<input ref="codeUpload" type="file" accept=".py,.zip" @change="upload($event,false)" hidden>
<div class="editor"><div class="tree"><div class="tree-title">文件目录<div class="actions"><button class="import-file" aria-label="新建文件" title="新建文件" @click="openCreate"><FilePlus :size="14"/>新建</button><button class="import-file" title="导入 .py 或 ZIP 文件" @click="codeUpload.click()"><Upload :size="13"/>导入</button></div></div><button v-for="f in tree" :key="f.key" :disabled="!f.dir&&!editable(f.key)" :title="!f.dir&&!editable(f.key)?'二进制或不支持编辑的附件':undefined" :aria-expanded="f.dir?!folded.has(f.key):undefined" :class="{chosen:path===f.key}" :style="{paddingLeft:(12+f.level*14)+'px'}" @click="f.dir?toggleFolder(f.key):path!==f.key&&guard(()=>read(f.key))"><component :is="f.dir?(folded.has(f.key)?Folder:FolderOpen):FileCode" :size="15"/>{{f.name}}</button><p v-if="!files.length">可新建文件或导入项目</p></div>
<div v-if="path" class="source-pane" :inert="reading"><div class="source-tools"><code><FileCode :size="14"/> {{path}}</code><small>{{dirty?'未保存':'已保存'}}</small><button :disabled="!dirty" title="保存代码 (Ctrl / ⌘ + S)" @click="guard(save)"><Save :size="14"/> 保存代码</button></div><CodeEditor :key="path" v-model="source" :path="path" @save="guard(save)"/></div><div v-else class="editor-hint">选择文件以编辑</div></div>
</template>
<template v-if="tab==='依赖管理'"><div class="bar"><span>当前环境　{{deps.active==='builtin'?'内置 STEP 环境':deps.active||'基础 Python 环境'}}</span><button class="primary" @click="guard(()=>run('install'))"><Package :size="16"/> 安装依赖</button></div>
<label class="button"><Upload :size="15"/> 导入清单 / wheel / ZIP<input hidden multiple type="file" accept=".whl,.zip,.txt" @change="upload($event,true)"></label>
<h3>requirements.txt</h3><pre class="manifest">{{deps.requirements||'尚未导入清单'}}</pre>
<h3>本地 wheel（{{deps.wheels.length}}）</h3><div v-for="w in deps.wheels" class="fileline">{{w}}</div>
</template>
<template v-if="tab==='项目设置'"><div class="form">
<label>项目名称<input v-model="config.name"></label><label>项目类型<select v-model="config.kind"><option value="task">一次性任务</option><option value="service">常驻服务</option></select></label>
<label>入口脚本<input list="entries" v-model="config.entry"><datalist id="entries"><option v-for="f in files.filter(x=>x.endsWith('.py'))" :value="f"/></datalist></label>
<label>默认参数（JSON 字符串数组）<input v-model="argText"></label><label>环境变量（JSON 对象）<textarea v-model="envText"></textarea></label>
<div v-if="config.kind==='service'" class="cols"><label>容器端口<input type="number" v-model.number="config.port"></label><label>VM 映射端口<input type="number" v-model.number="config.host_port"></label></div>
<button class="primary" @click="guard(settings)">保存设置</button></div></template>
<template v-if="tab==='运行'"><div class="form"><label>本次参数（JSON 字符串数组）<input v-model="runArgs"></label><label>本次输入文件<input type="file" multiple @change="inputs=[...$event.target.files]"></label>
<div class="actions"><button class="primary" :disabled="serviceActive" :title="serviceActive?'服务已经运行，可使用重启操作':undefined" @click="guard(()=>run('run'))"><Play :size="15"/> 启动运行</button><button v-if="project.kind==='service'" @click="guard(()=>run('restart'))"><RotateCw :size="15"/> 按已保存设置重启</button></div></div></template>
</fieldset>
<dialog ref="createDialog" class="modal-shell" aria-labelledby="new-file-title">
<form class="dialog form" @submit.prevent="createFile"><h2 id="new-file-title">新建文件</h2>
<label>文件路径<input v-model.trim="fileName" required maxlength="512" placeholder="例如 main.py 或 src/config.yaml" autofocus></label>
<p v-if="createError" role="alert" class="errtext">{{createError}}</p>
<div class="actions"><button type="button" @click="createDialog.close()">取消</button><button class="primary" :disabled="busy">创建文件</button></div>
</form></dialog></template>
