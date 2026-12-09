<script setup>
import {states,kinds,stamp,duration} from './api'
defineProps({rows:Array})
defineEmits(['select'])
</script>
<template>
<div v-if="rows.length" class="scroll"><table><thead><tr><th>项目名称</th><th>类型</th><th>状态</th><th>启动时间</th><th>耗时</th><th></th></tr></thead><tbody>
<tr v-for="r in rows" :key="r.id"><td><strong>{{r.name}}</strong></td><td>{{kinds[r.kind]}}</td><td><span class="badge" :class="r.status">{{states[r.status]}}</span></td><td class="mono">{{stamp(r.started)}}</td><td>{{duration(r)}}</td><td><button class="link" @click="$emit('select',r.id)">查看日志</button></td></tr>
</tbody></table></div><div v-else class="empty">暂无运行记录</div>
</template>
