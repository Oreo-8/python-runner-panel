// Exercise the existing cascadio-preview-demo viewer against the panel-managed HTTP service.
const {chromium}=require(process.env.PRP_PLAYWRIGHT || 'playwright')
const http=require('node:http')
;(async()=>{
 const proxy=http.createServer((req,res)=>{
  const target=new URL(req.url==='/api/convert'?process.env.PRP_TEST_CAD:new URL(req.url,process.env.PRP_TEST_VIEWER))
  const upstream=http.request(target,{method:req.method,headers:{...req.headers,host:target.host}},response=>{
   res.writeHead(response.statusCode,response.headers)
   response.pipe(res)
  })
  upstream.on('error',e=>{res.writeHead(502);res.end(e.message)})
  req.pipe(upstream)
 })
 await new Promise(resolve=>proxy.listen(0,'127.0.0.1',resolve))
 const browser=await chromium.launch({channel:'chrome',args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']})
 try{
  const page=await browser.newPage({viewport:{width:1380,height:900}})
  await page.goto('http://127.0.0.1:'+proxy.address().port)
  await page.getByText('2 个部件',{exact:true}).waitFor({timeout:60000})
  await page.locator('input[type=file]').setInputFiles(process.env.PRP_TEST_PRIVATE_STEP)
  await page.getByText('52 个部件',{exact:true}).waitFor({timeout:150000})
  const canvas=page.locator('canvas').first()
  const before=await canvas.screenshot()
  const slider=page.locator('#explosion-range')
  await slider.focus()
  await slider.press('End')
  await page.getByText('100%',{exact:true}).waitFor()
  const after=await canvas.screenshot()
  if(before.equals(after))throw Error('Explosion did not change the rendered canvas')
  await slider.press('Home')
  await page.getByText('0%',{exact:true}).waitFor()
  console.log('Existing WebGL viewer: 2 and 52 parts decoded; explosion 0 → 100 changed rendered geometry, reset to 0.')
 }finally{await browser.close();proxy.closeAllConnections();proxy.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
