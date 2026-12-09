// Observe the current flows on a disposable instance with the CAD service running.
const {chromium}=require(process.env.PRP_PLAYWRIGHT || 'playwright')
const fs=require('node:fs')
const assert=require('node:assert/strict')

;(async()=>{
  const url=process.env.PRP_TEST_URL
  const password=fs.readFileSync(process.env.PRP_TEST_PASSWORD_FILE,'utf8').trim()
  const browser=await chromium.launch({channel:'chrome'})
  try{
    const p=await browser.newPage()
    const errors=[]
    p.on('pageerror',error=>errors.push(error.message))
    const button=name=>p.getByRole('button',{name,exact:true})
    const editor=p.getByLabel('文件内容')
    const project=async()=>{
      await button('脚本项目').click()
      await p.locator('.projectcard').filter({hasText:'STEP 转 GLB'}).click()
      await editor.waitFor()
    }
    await p.goto(url)
    await p.getByLabel('管理员账号').fill(process.env.PRP_TEST_USERNAME||'admin')
    await p.getByLabel('管理员密码',{exact:true}).fill(password)
    await button('登录面板').click()
    await project()

    const mark='# unsaved QA marker'
    await editor.press('Control+End')
    await editor.press('Enter')
    await p.keyboard.insertText(mark)
    await p.getByText('未保存',{exact:true}).waitFor()
    assert.ok((await editor.innerText()).includes(mark),'输入后编辑器应包含标记')
    await button('server.py').click()
    await p.locator('.source-tools code').filter({hasText:'server.py'}).waitFor()
    await button('serve.py').click()
    await p.locator('.source-tools code').filter({hasText:'serve.py'}).waitFor()
    assert.ok((await editor.innerText()).includes(mark))
    let warned=false
    p.on('dialog',async d=>{warned=true;await d.accept()})
    await project()
    assert.ok((await editor.innerText()).includes(mark)||warned)

    const unsupported=button('bracket-assembly.step')
    console.log('STEP 附件可点击:',await unsupported.isEnabled())
    assert.equal(await unsupported.isEnabled(),false)
    if(await unsupported.isEnabled()){
      await unsupported.click()
      console.log('点击 STEP 后反馈:',(await p.getByRole('alert').innerText()).trim())
      await button('关闭').click()
    }

    const runsBefore=await (await p.request.get(url+'/api/runs')).json()
    const cad=runsBefore.filter(r=>r.pid==='cad'&&!r.ended)
    assert.equal(cad.length,1,'要求预先启动测试用 STEP 服务')
    await button('运行').click()
    await p.getByLabel('本次参数').fill('[abc]')
    if(await button('启动运行').isEnabled())throw Error('运行中的服务不应重复启动')
    await button('项目设置').click()
    await p.getByLabel('默认参数').fill('[abc]')
    await button('保存设置').click()
    assert.match(await p.getByRole('alert').innerText(),/JSON 字符串数组/)
    await button('关闭').click()
    await button('运行').click()
    await p.getByLabel('本次参数').fill('[]')
    console.log('服务已在线时启动按钮可点击:',await button('启动运行').isEnabled())
    if(await button('启动运行').isEnabled()){
      await button('启动运行').click()
      console.log('重复启动反馈:',(await p.getByRole('alert').innerText()).trim())
    }
    const runsAfter=await (await p.request.get(url+'/api/runs')).json()
    assert.deepEqual(runsAfter.filter(r=>r.pid==='cad'&&!r.ended).map(r=>r.id),cad.map(r=>r.id))
    assert.deepEqual(errors,[])
  }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1})
