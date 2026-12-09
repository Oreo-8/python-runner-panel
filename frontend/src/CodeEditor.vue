<script setup>
import {ref,onMounted,onBeforeUnmount,watch} from 'vue'
import {basicSetup} from 'codemirror'
import {EditorView,keymap} from '@codemirror/view'
import {EditorState,Prec,Compartment} from '@codemirror/state'
import {lightTheme} from './theme'
import {oneDark} from '@codemirror/theme-one-dark'
import {python} from '@codemirror/lang-python'
import {json} from '@codemirror/lang-json'
import {yaml} from '@codemirror/lang-yaml'
import {indentWithTab} from '@codemirror/commands'

const props=defineProps({modelValue:String,path:String})
const emit=defineEmits(['update:modelValue','save'])
const host=ref(null),line=ref(1),column=ref(1)
const suffix=props.path.split('.').pop().toLowerCase()
const languages={py:['Python',python],json:['JSON',json],yml:['YAML',yaml],yaml:['YAML',yaml]}
const [language,mode]=languages[suffix] || ['纯文本',()=>[]]
const editorTheme = new Compartment()
const palette = () => lightTheme.value ? [] : oneDark
let view
onMounted(()=>{
  view=new EditorView({
    parent:host.value,
    state:EditorState.create({doc:props.modelValue,extensions:[
      basicSetup,editorTheme.of(palette()),mode(),EditorState.tabSize.of(4),
      Prec.high(keymap.of([{key:'Mod-s',run:()=>{emit('save');return true}},indentWithTab])),
      EditorView.contentAttributes.of({'aria-label':'文件内容',spellcheck:'false'}),
      EditorView.updateListener.of(update=>{
        if(update.docChanged)emit('update:modelValue',update.state.doc.toString())
        if(update.selectionSet||update.docChanged){
          const pos=update.state.selection.main.head
          const current=update.state.doc.lineAt(pos)
          line.value=current.number
          column.value=pos-current.from+1
        }
      })
    ]})
  })
})
watch(lightTheme,()=>view?.dispatch({effects:editorTheme.reconfigure(palette())}))
watch(()=>props.modelValue,text=>{
  if(view && text!==view.state.doc.toString())view.dispatch({changes:{from:0,to:view.state.doc.length,insert:text}})
})
onBeforeUnmount(()=>view?.destroy())
</script>
<template>
<div ref="host" class="cm-host"></div>
<div class="editor-footer"><span>{{language}}</span><span>UTF-8</span><span>行 {{line}}，列 {{column}}</span></div>
</template>
