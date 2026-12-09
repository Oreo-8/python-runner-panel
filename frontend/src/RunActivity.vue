<script setup>
import {computed} from 'vue'
const props=defineProps({runs:Array})
const emit=defineEmits(['day'])
const dayKey=ms=>new Date(ms+8*3600000).toISOString().slice(0,10)
const days=computed(()=>{
  const now=Date.now()
  const bins=Array.from({length:7},(_,i)=>({day:dayKey(now-(6-i)*86400000),success:0,failed:0,other:0,total:0}))
  const lookup=new Map(bins.map(d=>[d.day,d]))
  for(const r of props.runs){
    const bin=lookup.get(dayKey(r.started*1000))
    if(bin){bin.total++;bin[r.status==='success'?'success':r.status==='failed'?'failed':'other']++}
  }
  return bins
})
const max=computed(()=>Math.max(1,...days.value.map(d=>d.total)))
</script>
<template>
<section class="sheet activity-panel">
  <div class="sheet-head"><h2>运行趋势</h2><span class="quiet" title="按上海时间统计">近 7 天</span></div>
  <div class="week">
    <button v-for="d in days" :key="d.day" class="plot-day" @click="emit('day',d.day)"
      :aria-label="d.day+'，成功 '+d.success+'，失败 '+d.failed+'，其他 '+d.other+'，查看记录'">
      <b>{{d.total}}</b>
      <span class="plot-track"><span class="stack" :style="{height:100*d.total/max+'%'}">
        <i v-for="k in ['success','failed','other']" :key="k" :class="k" :style="{flex:d[k]}"></i>
      </span></span>
      <time :datetime="d.day">{{d.day.slice(5).replace('-','/')}}</time>
    </button>
  </div>
  <div class="legend"><span><i class="success"></i>成功</span><span><i class="failed"></i>失败</span><span><i class="other"></i>其他状态</span></div>
</section>
</template>
