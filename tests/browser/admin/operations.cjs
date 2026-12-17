const assert=require('node:assert/strict');
const path=require('node:path');
const {launchBrowser}=require('../runtime.cjs');

async function check(){
  const browser=await launchBrowser();
  try{
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    page.setDefaultTimeout(9000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    const base=process.env.SOCIAL_TEST_URL;
    await page.goto(base+'/admin#server');
    await page.click('[data-demo]');
    await page.click('#login [type=submit]');
    const view=async name=>{
      await page.waitForSelector('#operations[data-page="'+name+'"]');
      const dir=process.env.ATLAS_UI_EVIDENCE;
      if(dir)await page.screenshot({path:path.join(dir,name+'-'+page.viewportSize().width+'.png'),fullPage:true});
      assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),name);
      return page.innerText('#ops-data');
    };
    assert.match(await view('server'),/业务数据库[\s\S]*可读/);
    const before=await page.textContent('#ops-time');
    const button=await page.locator('#ops-refresh').elementHandle();
    await page.waitForFunction(s=>document.querySelector('#ops-time').textContent!==s,before);
    assert(await button.evaluate(el=>el.isConnected));
    for(const name of ['tasks','api','usage']){
      await page.click('[data-view="'+name+'"]');
      const content=await view(name);
      if(name==='tasks'){
        assert.match(content,/53%/);
        await page.selectOption('#ops-filter','error');
        await page.getByText('没有符合筛选条件的任务').waitFor();
      }else{
        if(name==='api')assert.match(content,/\/api\/auth\/login/);
        else{
          assert.match(content,/2,100/);
          assert.match(content,/未上报/);
          assert.match(content,/1\/2 次/);
        }
        for(const [hours,bars] of [[1,12],[168,7],[24,24]]){
          await page.click('[data-period="'+hours+'"]');
          await page.waitForSelector('[data-period="'+hours+'"][aria-pressed=true]');
          assert.equal(await page.locator('.ops-bars>span').count(),bars);
        }
      }
    }
    await page.setViewportSize({width:390,height:844});
    for(const name of ['server','tasks','api','usage']){
      await page.goto(base+'/admin#'+name);
      await page.reload();
      await view(name);
    }
    assert.deepEqual(errors,[]);
    console.log('Monitoring desktop/mobile, auto refresh, filters, usage and intervals passed');
  }finally{await browser.close()}
}
check().catch(err=>{console.error(err);process.exitCode=1});
