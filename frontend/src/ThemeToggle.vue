<script setup>
import {Sun, Moon} from 'lucide-vue-next'
import {lightTheme, toggleTheme} from './theme'
</script>

<template>
  <button type="button" class="theme-toggle" @click="toggleTheme"
    :aria-label="lightTheme ? '切换到深色主题' : '切换到浅色主题'"
    :title="lightTheme ? '切换到深色主题' : '切换到浅色主题'">
    <component :is="lightTheme ? Moon : Sun" :size="17" aria-hidden="true"/>
  </button>
</template>
