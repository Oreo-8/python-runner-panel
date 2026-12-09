<script setup>
import {ref,computed,onMounted,onBeforeUnmount,watch,nextTick} from 'vue'
import {Terminal,LayoutDashboard,FolderCode,Activity,CalendarClock,LogOut,Server,Plus,ChevronRight,Download,Square,LockKeyhole,Eye,EyeOff,UserRound,Search,ArrowDownToLine,CircleAlert,Shield} from 'lucide-vue-next'
import {api,states,kinds,stamp,duration} from './api'
import RunTable from './RunTable.vue'
import Project from './Project.vue'
import Firewall from './Firewall.vue'
import ThemeToggle from './ThemeToggle.vue'
import RunActivity from './RunActivity.vue'
const sections=[['overview','运行概览',LayoutDashboard],['projects','脚本项目',FolderCode],['runs','运行记录',Activity],['schedules','定时任务',CalendarClock],['firewall','放行规则',Shield]]
const logged=ref(null),pw=ref(''),error=ref(''),notice=ref(''),busy=ref(false),projects=ref([]),runs=ref([]),schedules=ref([]),route=ref(location.hash.slice(1)||'overview'),modal=ref(''),newName=ref(''),newType=ref('task')
const schedule=ref({}),scheduleFilter=ref(''),planType=ref('daily'),clock=ref('09:00'),weekday=ref('1')
const logs=ref(''),files=ref([]),connection=ref(''),consoleBox=ref(null)
let timer,stream,noticeTimer
const dialog=ref(null)
watch(modal,value=>{if(value && dialog.value && !dialog.value.open)dialog.value.showModal()},{flush:'post'})
const projectDrafts=new Map()
function draftsFor(pid){
  if(!projectDrafts.has(pid))projectDrafts.set(pid,new Map())
  return projectDrafts.get(pid)
}
const username=ref(''),account=ref(''),showPassword=ref(false)
const query=ref(''),statusFilter=ref(''),dayFilter=ref(''),follow=ref(true)
const scheduledPreview=computed(()=>[...schedules.value].sort((a,b)=>b.enabled-a.enabled||a.due-b.due).slice(0,3))
const filteredRuns=computed(()=>runs.value.filter(r=>
  (!scheduleFilter.value||r.sid===scheduleFilter.value) &&
  (!statusFilter.value||(statusFilter.value==='active'?!r.ended:r.status===statusFilter.value)) &&
  (!dayFilter.value||new Date(r.started*1000+8*3600000).toISOString().slice(0,10)===dayFilter.value) &&
  r.name.toLowerCase().includes(query.value.trim().toLowerCase())))
function clearFilters(){query.value='';dayFilter.value='';statusFilter.value='';scheduleFilter.value=''}
function byDay(day){clearFilters();dayFilter.value=day;go('runs')}
function toggleFollow(){follow.value=!follow.value;if(follow.value && consoleBox.value)consoleBox.value.scrollTop=consoleBox.value.scrollHeight}
const section=computed(()=>route.value.split('/')[0]),id=computed(()=>route.value.split('/')[1])
const project=computed(()=>projects.value.find(p=>p.id===id.value)),run=computed(()=>runs.value.find(r=>r.id===id.value))
const active=computed(()=>runs.value.filter(r=>!r.ended)),failed=computed(()=>runs.value.filter(r=>r.status==='failed')),tasks=computed(()=>projects.value.filter(p=>p.kind==='task'))
function go(path){location.hash=path;route.value=path;modal.value='';error.value=''}
function toRun(rid){go('runs/'+rid)}
function byStatus(status){clearFilters();statusFilter.value=status;go('runs')}
const sectionLabel=computed(()=>sections.find(([key])=>key===section.value)?.[1]||'运行概览')
const detailName=computed(()=>section.value==='projects'?project.value?.name:section.value==='runs'?run.value?.name:'')
const failedOnly=ref(false)
const ended=computed(()=>runs.value.filter(r=>r.ended))
const projectRuns=computed(()=>{
  const latest=new Map()
  for(const r of runs.value){
    if(r.kind==='install')continue
    const previous=latest.get(r.pid)
    if(!previous || (previous.ended && !r.ended))latest.set(r.pid,r)
  }
  return latest
})
function info(msg){notice.value=msg;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>notice.value='',3500)}
async function guard(fn){if(busy.value)return;busy.value=true;error.value='';try{await fn()}catch(e){error.value=e.message}finally{busy.value=false}}
async function refresh(){if(!logged.value)account.value=(await api('/account')).username;const data=await Promise.all([api('/projects'),api('/runs'),api('/schedules')]);[projects.value,runs.value,schedules.value]=data;logged.value=true}
function expired(){projectDrafts.clear();logged.value=false;showPassword.value=false;stream?.close()}
function hashChange(){route.value=location.hash.slice(1)||'overview';error.value='';modal.value=''}
async function login(){await api('/login','POST',{username:username.value.trim(),password:pw.value});pw.value='';await refresh()}
const previewTimes=ref([]),previewError=ref('')
const expression=computed(()=>{
  if(planType.value==='cron')return schedule.value.cron
  if(!clock.value)return ''
  const [h,m]=clock.value.split(':').map(Number)
  return [m,h,'*','*',planType.value==='weekly'?weekday.value:'*'].join(' ')
})
watch([modal,expression],([type,cron],_,cancel)=>{
  previewTimes.value=[];previewError.value=''
  if(type!=='schedule'||!cron)return
  let valid=true
  const pending=setTimeout(async()=>{
    try{const times=await api('/schedule-preview?cron='+encodeURIComponent(cron));if(valid)previewTimes.value=times}
    catch(e){if(valid)previewError.value=e.message}
  },180)
  cancel(()=>{valid=false;clearTimeout(pending)})
})
function editPlan(plan){
  const [m,h,day,month,w]=plan.cron.trim().split(/\s+/)
  const simple=/^\d+$/.test(m)&&/^\d+$/.test(h)&&day==='*'&&month==='*'
  planType.value=simple&&w==='*'?'daily':simple&&/^[0-6]$/.test(w)?'weekly':'cron'
  clock.value=planType.value==='cron'?'09:00':h.padStart(2,'0')+':'+m.padStart(2,'0')
  weekday.value=planType.value==='weekly'?w:'1';schedule.value={...plan};modal.value='schedule'
}
function newPlan(){planType.value='daily';clock.value='09:00';weekday.value='1';schedule.value={pid:tasks.value[0]?.id,name:'',cron:'0 9 * * *'};modal.value='schedule'}
async function addPlan(){
  const s=schedule.value
  await api(s.id?'/schedules/'+s.id:'/schedules',s.id?'PUT':'POST',{pid:s.pid,name:s.name,cron:expression.value})
  modal.value='';await refresh()
}
const retry=ref(null),retryArgs=ref('')
async function showRetry(){
  retry.value=await api('/runs/'+id.value+'/rerun-options')
  retryArgs.value=JSON.stringify(retry.value.args);modal.value='retry'
}
async function doRetry(){
  let args
  try{args=JSON.parse(retryArgs.value)}catch{throw Error('参数应为 JSON 字符串数组')}
  const result=await api('/runs/'+id.value+'/rerun','POST',{args})
  await refresh();toRun(result.id)
}
const searchOpen=ref(false),needle=ref(''),hit=ref(0)
const matches=computed(()=>{
  const word=needle.value, positions=[]
  if(!searchOpen.value||!word)return positions
  let offset=0
  while((offset=logs.value.indexOf(word,offset))!==-1){positions.push(offset);offset+=word.length}
  return positions
})
const selectedMatch=computed(()=>matches.value[Math.min(hit.value,matches.value.length-1)])
async function moveHit(direction=0){
  if(!matches.value.length)return
  follow.value=false
  hit.value=(Math.min(hit.value,matches.value.length-1)+direction+matches.value.length)%matches.value.length
  await nextTick();consoleBox.value?.querySelector('mark')?.scrollIntoView({block:'nearest'})
}
watch(needle,()=>{hit.value=0;moveHit()})
async function planAction(s,act){const result=await api('/schedules/'+s.id+'/'+act,'POST');await refresh();if(result.id)toRun(result.id)}
async function newProject(){const p=await api('/projects','POST',{name:newName.value,kind:newType.value});await refresh();newName.value='';go('projects/'+p.id)}
async function stop(){await api('/runs/'+id.value+'/stop','POST');await refresh()}
async function openLogs(){
 searchOpen.value=false;needle.value='';hit.value=0
 stream?.close();logs.value='';files.value=[];follow.value=true
 if(!logged.value||section.value!=='runs'||!id.value)return
 const rid=id.value;connection.value='正在连接'
 const es=new EventSource('/api/runs/'+rid+'/logs');stream=es
 const decoder=new TextDecoder()
 es.onopen=()=>connection.value='已连接'
 es.onmessage=async e=>{const bytes=Uint8Array.from(atob(e.data),c=>c.charCodeAt(0));logs.value=(logs.value+decoder.decode(bytes,{stream:true})).slice(-250000);await nextTick();if(follow.value&&consoleBox.value)consoleBox.value.scrollTop=consoleBox.value.scrollHeight}
 es.onerror=()=>connection.value='正在重连'
 es.addEventListener('done',async()=>{es.close();connection.value='日志已结束';try{const out=await api('/runs/'+rid+'/outputs');if(id.value===rid)files.value=out;await refresh()}catch(e){error.value=e.message}})
}
watch([route,logged],openLogs)
onMounted(async()=>{window.addEventListener('expired',expired);window.addEventListener('hashchange',hashChange);try{await refresh()}catch(e){if(logged.value!==false){logged.value=false;error.value=e.message}}
timer=setInterval(async()=>{if(logged.value)try{await refresh()}catch(e){error.value=e.message}},3500)})
onBeforeUnmount(()=>{clearInterval(timer);clearTimeout(noticeTimer);stream?.close();window.removeEventListener('expired',expired);window.removeEventListener('hashchange',hashChange)})
</script>
<template>
<div v-if="logged===null" class="loading">正在连接管理面板…</div>
<div v-else-if="!logged" class="login"><div class="login-header"><div class="brand"><i><Terminal :size="21"/></i>Python Runner</div><ThemeToggle/></div><form @submit.prevent="guard(login)" class="loginbox"><h1>管理员登录</h1>
<label for="account">管理员账号</label><div class="login-input"><UserRound :size="16"/><input id="account" v-model.trim="username" required maxlength="64" autocomplete="username" autofocus></div>
<label for="password">管理员密码</label><div class="login-input"><LockKeyhole :size="16"/><input id="password" v-model="pw" :type="showPassword?'text':'password'" required autocomplete="current-password"><button type="button" :aria-label="showPassword?'隐藏密码':'显示密码'" @click="showPassword=!showPassword"><component :is="showPassword?EyeOff:Eye" :size="16"/></button></div>
<p role="alert" class="errtext" v-if="error">{{error}}</p><button class="primary" :disabled="busy">{{busy?'正在登录…':'登录面板'}} <ChevronRight :size="16"/></button></form></div>
<div v-else class="layout">
<aside class="sidebar">
  <div class="brand"><i><Terminal :size="19"/></i>Python Runner</div>
  <nav aria-label="主导航">
    <button v-for="[key,label,icon] in sections" :key="key" :class="{current:section===key}" :aria-current="section===key?'page':undefined" @click="clearFilters();go(key)"><component :is="icon" :size="17"/>{{label}}</button>
  </nav>
  <div class="account"><UserRound :size="16"/><span>{{account}}</span><ThemeToggle/><button class="logout" aria-label="退出登录" title="退出登录" @click="guard(async()=>{await api('/logout','POST');expired()})"><LogOut :size="16"/></button></div>
</aside>
<main>
<header class="toolbar">
  <div class="location"><template v-if="detailName"><button class="link" :aria-label="'返回'+sectionLabel" @click="go(section)">{{sectionLabel}}</button><ChevronRight :size="14"/></template><h1>{{detailName||sectionLabel}}</h1></div>
  <button v-if="section==='overview'" @click="go('projects')"><FolderCode :size="15"/>管理项目</button>
  <button v-else-if="section==='projects'&&!id" class="primary" @click="modal='project'"><Plus :size="15"/>新建项目</button>
  <div v-else-if="section==='schedules'" class="actions"><time class="quiet">Asia/Shanghai</time><button class="primary" @click="newPlan"><Plus :size="15"/>新建计划</button></div>
  <button v-else-if="section==='runs'&&run&&!run.ended" :disabled="busy" @click="guard(stop)"><Square :size="14"/>停止运行</button>
  <button v-else-if="run?.kind==='task' && run.ended && run.status!=='skipped'" @click="guard(showRetry)">再次运行</button>
</header>
<article>
<div v-if="error" role="alert" class="alert">{{error}} <button @click="error=''">关闭</button></div><div v-if="notice" role="status" class="toast">{{notice}}</div>
<Firewall v-if="section==='firewall'"/>
<template v-else-if="section==='overview'">
  <div class="dashboard">
    <div class="summary">
      <button @click="byStatus('active')"><span><Activity :size="16"/>运行中</span><strong>{{active.length}}</strong></button>
      <button @click="go('projects')"><span><FolderCode :size="16"/>脚本项目</span><strong>{{projects.length}}</strong></button>
      <button @click="go('schedules')"><span><CalendarClock :size="16"/>定时计划</span><strong>{{schedules.length}}</strong></button>
      <button @click="byStatus('failed')"><span><CircleAlert :size="16"/>失败记录</span><strong>{{failed.length}}</strong></button>
    </div>
    <section class="sheet"><div class="sheet-head"><h2>当前运行</h2></div><RunTable :rows="active" @select="toRun"/></section>
    <div class="dashboard-pair">
      <RunActivity :runs="runs" @day="byDay"/>
      <section class="sheet"><div class="sheet-head"><h2>定时任务</h2><button class="link" @click="go('schedules')">管理计划</button></div>
        <div v-for="s in scheduledPreview" :key="s.id" class="plan-row"><button class="link" @click="clearFilters();scheduleFilter=s.id;go('runs')">{{s.name}}</button><code>{{s.cron}}</code><span>{{s.enabled?stamp(s.due):'已暂停'}}</span></div>
        <p v-if="!scheduledPreview.length" class="empty">暂无定时计划</p>
      </section>
    </div>
    <section class="sheet"><div class="sheet-head"><div class="switches" aria-label="执行记录筛选"><button :aria-pressed="!failedOnly" @click="failedOnly=false">最近结束</button><button :aria-pressed="failedOnly" @click="failedOnly=true">失败记录</button></div><button class="link" @click="byStatus(failedOnly?'failed':'')">全部记录</button></div><RunTable :rows="(failedOnly?failed:ended).slice(0,6)" @select="toRun"/></section>
  </div>
</template>
<template v-else-if="section==='projects'&&project"><Project :drafts="draftsFor(project.id)" :service-active="active.some(r=>r.pid===project.id&&r.kind==='service')" :initial-tab="route.endsWith('/run')?'运行':'文件'" :key="project.id" :project="project" @notice="info" @error="error=$event" @changed="refresh" @run="async rid=>{await refresh();toRun(rid)}"/></template>
<template v-else-if="section==='projects'">
  <div class="scroll project-list"><table><thead><tr><th>项目名称</th><th>入口脚本</th><th>类型</th><th>映射端口</th><th>运行状态</th></tr></thead>
  <tbody><tr v-for="p in projects" :key="p.id">
    <td><button class="projectcard project-name" @click="go('projects/'+p.id)"><component :is="p.kind==='service'?Server:FolderCode" :size="17"/>{{p.name}}</button></td>
    <td><code>{{p.entry}}</code></td><td>{{kinds[p.kind]}}</td><td><code>{{p.kind==='service'?p.host_port:'—'}}</code></td>
    <td><button v-if="projectRuns.has(p.id)" class="status-link" :title="'查看'+p.name+'的运行记录'" @click="toRun(projectRuns.get(p.id).id)"><span class="badge" :class="projectRuns.get(p.id).status">{{states[projectRuns.get(p.id).status]}}</span></button><span v-else class="quiet">未运行</span></td>
  </tr></tbody></table></div>
</template>
<template v-else-if="section==='runs'&&id&&run">
<div class="run-facts"><span>类型 <b>{{kinds[run.kind]}}</b></span><span>启动时间 <b>{{stamp(run.started)}}</b></span><span>耗时 <b>{{duration(run)}}</b></span><span>退出码 <b>{{run.exit_code??'—'}}</b></span></div>
<div class="alert" v-if="run.reason">{{run.reason}}</div><section class="terminal"><div class="bar"><h2><Terminal :size="17"/> 运行日志</h2><div class="actions"><small>{{states[run.status]}} · {{connection}}</small><button @click="searchOpen=!searchOpen" :aria-expanded="searchOpen">查找</button><a class="button" :href="'/api/runs/'+id+'/logs/download'" download>下载完整日志</a><button :aria-pressed="follow" @click="toggleFollow"><ArrowDownToLine :size="15"/> 跟随输出</button></div></div><div v-if="searchOpen" class="filters log-find"><input aria-label="日志关键词" placeholder="查找最近 25 万字符" v-model="needle" @keydown.enter="moveHit(1)"><span>{{matches.length?Math.min(hit+1,matches.length):0}} / {{matches.length}}</span><button :disabled="!matches.length" @click="moveHit(-1)">上一处</button><button :disabled="!matches.length" @click="moveHit(1)">下一处</button></div><pre ref="consoleBox" tabindex="0"><template v-if="selectedMatch!==undefined">{{logs.slice(0,selectedMatch)}}<mark>{{needle}}</mark>{{logs.slice(selectedMatch+needle.length)}}</template><template v-else>{{logs||'等待输出…'}}</template></pre></section><section class="card"><h2>输出文件</h2><a v-for="f in files" class="fileline" :href="'/api/runs/'+id+'/download?path='+encodeURIComponent(f)"><Download :size="15"/> {{f}}</a><p v-if="!files.length">暂无可下载文件</p></section></template>
<template v-else-if="section==='runs'"><section class="card"><div class="filters"><label class="search-box"><Search :size="15"/><input aria-label="搜索项目名称" placeholder="搜索项目名称" v-model="query" type="search"></label><select v-model="statusFilter" aria-label="运行状态"><option value="">全部状态</option><option value="active">未结束</option><option v-for="(name,key) in states" :value="key">{{name}}</option></select><button v-if="scheduleFilter||query||statusFilter||dayFilter" @click="clearFilters">清除筛选 {{dayFilter}}</button></div><RunTable :rows="filteredRuns" @select="toRun"/></section></template>
<template v-else-if="section==='schedules'"><section class="card"><div class="scroll"><table><thead><tr><th>计划名称</th><th>项目</th><th>Cron</th><th>下次执行</th><th>状态</th><th>操作</th></tr></thead><tbody><tr v-for="s in schedules" :key="s.id"><td><strong>{{s.name}}</strong></td><td>{{projects.find(p=>p.id===s.pid)?.name}}</td><td><code>{{s.cron}}</code></td><td>{{s.enabled?stamp(s.due):'—'}}</td><td>{{s.enabled?'已启用':'已暂停'}}</td><td><div class="actions"><button @click="editPlan(s)">编辑</button><button :disabled="busy" @click="guard(()=>planAction(s,s.enabled?'pause':'enable'))">{{s.enabled?'暂停':'启用'}}</button><button :disabled="busy" @click="guard(()=>planAction(s,'run'))">立即执行</button><button @click="clearFilters();scheduleFilter=s.id;go('runs')">历史</button></div></td></tr></tbody></table></div><div v-if="!schedules.length" class="empty">暂无定时计划</div></section></template>
</article></main></div>
<dialog class="modal-shell" v-if="modal" ref="dialog" aria-labelledby="dialog-title" @cancel.prevent="modal='';error=''"><form class="dialog form" @submit.prevent="guard(modal==='retry'?doRetry:modal==='project'?newProject:addPlan)"><h2 id="dialog-title">{{modal==='project'?'新建脚本项目':modal==='retry'?'再次运行':schedule.id?'编辑定时计划':'新建定时计划'}}</h2><template v-if="modal==='project'"><label>项目名称<input v-model.trim="newName" required autofocus></label><label>项目类型<select v-model="newType"><option value="task">一次性任务</option><option value="service">常驻服务</option></select></label></template>
<template v-else-if="modal==='retry'"><p>{{run?.name}} · 使用当前代码与依赖</p><p v-if="!retry.historical">此记录未保存上次参数，已填入项目当前默认值。</p><label>本次参数<input v-model="retryArgs" required></label><p>复用输入文件：{{retry.inputs.join('、')||'无'}}</p><div v-if="retry.missing.length" class="errtext">缺失输入：{{retry.missing.join('、')}} <button type="button" @click="go('projects/'+retry.pid+'/run')">进入项目运行页</button></div></template>
<template v-else><label>计划名称<input v-model.trim="schedule.name" required></label><label>关联项目<select v-model="schedule.pid" :disabled="!!schedule.id" required><option v-for="p in tasks" :value="p.id">{{p.name}}</option></select></label><label>周期<select v-model="planType"><option value="daily">每天</option><option value="weekly">每周</option><option value="cron">五段式 Cron</option></select></label><label v-if="planType==='weekly'">星期<select aria-label="星期" v-model="weekday"><option v-for="(day,i) in ['日','一','二','三','四','五','六']" :value="String(i)">星期{{day}}</option></select></label><label v-if="planType!=='cron'">执行时间<input type="time" v-model="clock" required></label><label v-else>Cron 表达式<input v-model="schedule.cron" required></label><div class="quiet">接下来三次（上海时间）<div v-for="t in previewTimes" :key="t">{{stamp(t)}}</div>{{previewError}}</div></template><p v-if="error" class="errtext">{{error}}</p><div class="actions"><button type="button" @click="modal='';error=''">取消</button><button class="primary" :disabled="busy||(modal==='retry'&&!!retry.missing.length)">{{modal==='retry'?'确认运行':modal==='schedule'&&schedule.id?'保存':'创建'}}</button></div></form></dialog>
</template>
