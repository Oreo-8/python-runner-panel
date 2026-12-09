// Optional end-to-end check. Use a disposable panel or keep the resulting demonstration project.
const {chromium}=require(process.env.PRP_PLAYWRIGHT || 'playwright')
const fs=require('node:fs')
const path=require('node:path')
;(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true})
 try{
  const p=await browser.newPage({viewport:{width:1400,height:960}})
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  p.on('response',async r=>{if(r.status()>=400 && r.status()!==401)console.error(r.url(),r.status(),await r.text().catch(()=>''))})
  const url=process.env.PRP_TEST_URL || 'http://127.0.0.1:8088'
  await p.route('**/*',async route=>{
   if(new URL(route.request().url()).origin===new URL(url).origin)await route.continue()
   else{errors.push('外部资源 '+route.request().url());await route.abort()}
  })
  await p.goto(url)
  await p.getByLabel('管理员账号').fill(process.env.PRP_TEST_USERNAME || 'admin')
  await p.getByLabel('管理员密码',{exact:true}).fill(fs.readFileSync(process.env.PRP_TEST_PASSWORD_FILE,'utf8').trim())
  const b=(name)=>p.getByRole('button',{name,exact:true})
  await b('登录面板').click()
  await b('管理项目').click()
  const existing=p.locator('.projectcard').filter({hasText:'离线环境自检'})
  if(await existing.count())await existing.first().click()
  else{
   await b('新建项目').click()
   await p.getByLabel('项目名称').fill('离线环境自检')
   await b('创建').click()
  }
  const script=Buffer.from([
   "import os, sys",
   "from pathlib import Path",
   "from packaging.version import Version",
   "source = Path(os.environ['RUN_INPUT_DIR'], 'input.txt')",
   "report = 'Python 依赖可用 '+str(Version('3.12'))",
   "report += ' | '+sys.argv[1]+' | '+os.environ['QA_LABEL']",
   "if source.exists(): report += ' | '+source.read_text()",
   "print(report, flush=True)",
   "Path(os.environ['RUN_OUTPUT_DIR'],'report.txt').write_text(report)",
   ""
  ].join('\n'))
  const chooser=p.waitForEvent('filechooser')
  await b('导入').click()
  await (await chooser).setFiles({name:'main.py',mimeType:'text/plain',buffer:script})
  await p.getByText('已导入 1 个文件',{exact:true}).waitFor()
  await p.getByLabel('文件内容').fill(script.toString()+"print('自检结束')\n")
  await p.getByLabel('文件内容').press('Control+s')
  await p.getByText('已保存代码，下次启动生效').waitFor()
  await b('项目设置').click()
  await p.getByLabel('默认参数').fill('["计划默认值"]')
  await p.getByLabel('环境变量').fill('{"QA_LABEL":"验收环境"}')
  await b('保存设置').click()
  await p.getByText('项目设置已保存').waitFor()
  await b('依赖管理').click()
  const wheels=path.resolve(__dirname,'../build/wheels')
  const whl=fs.readdirSync(wheels).find(f=>f.startsWith('packaging-'))
  await p.locator('input[type=file]').setInputFiles([{name:whl,mimeType:'application/octet-stream',buffer:fs.readFileSync(path.join(wheels,whl))},{name:'requirements.txt',mimeType:'text/plain',buffer:Buffer.from('packaging==26.4')}])
  await p.getByText(whl,{exact:true}).waitFor()
  await b('安装依赖').click()
  await p.getByText('成功 · 日志已结束').waitFor()
  await b('脚本项目').click()
  await p.locator('.projectcard').filter({hasText:'离线环境自检'}).last().click()
  await b('运行').click()
  await p.getByLabel('本次参数').fill('["两个 单词"]')
  await p.getByLabel('本次输入文件').setInputFiles({
   name:'input.txt',mimeType:'text/plain',buffer:Buffer.from('中文输入')
  })
  await b('启动运行').click()
  await p.getByText('成功 · 日志已结束').waitFor()
  await p.reload()
  const download=p.waitForEvent('download')
  await p.getByRole('link',{name:'report.txt'}).click()
  const saved=await download
  if(fs.readFileSync(await saved.path(),'utf8')!=='Python 依赖可用 3.12 | 两个 单词 | 验收环境 | 中文输入')throw Error('download mismatch')
  await b('定时任务').click()
  await b('新建计划').click()
  const planName='每周环境自检 '+Date.now()
  await p.getByLabel('计划名称').fill(planName)
  await p.getByLabel('关联项目').selectOption({label:'离线环境自检'})
  await p.getByLabel('周期').selectOption('weekly')
  await p.getByLabel('执行时间').fill('09:30')
  await b('创建').click()
  const row=p.locator('tr').filter({hasText:planName})
  await row.getByRole('button',{name:'暂停'}).click()
  await row.getByRole('button',{name:'立即执行'}).click()
  await p.getByText('成功 · 日志已结束').waitFor()
  await p.locator('.terminal pre').filter({hasText:'计划默认值 | 验收环境'}).waitFor()
  await b('运行概览').click()
  if(errors.length)throw new Error(errors.join('\n'))
  console.log('Chrome: login, create, upload, edit, offline install, SSE, refresh, output download, weekly preset, pause and run verified.')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
