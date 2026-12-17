const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {launchBrowser} = require('../runtime.cjs');
const base = process.env.SOCIAL_TEST_URL;
if (!base) throw Error('Set SOCIAL_TEST_URL via python -m tests.verify_all --only responsive_ui');
const origin = new URL(base).origin;
const out = process.env.ATLAS_UI_EVIDENCE;
const views = ['feed','library','bench','launch','friends','coop','worlds'];
const sizes = [[1440,960],[1000,768],[768,900],[390,844],[320,650],[720,400]];

async function dimensions(page, view, width) {
  const metrics = await page.evaluate(() => {
    const nav = document.querySelector('.sidebar .nav');
    const root = document.documentElement;
    const bad = [document.querySelector('main'),document.querySelector('#content'),nav]
      .filter(el => el.scrollWidth > el.clientWidth + 1)
      .map(el => [el.className || el.id || el.tagName, el.scrollWidth, el.clientWidth]);
    const buttons = [...nav.querySelectorAll('[data-view]')].map(el => el.getBoundingClientRect()).filter(b=>b.width>0);
    return {
      over: Math.max(root.scrollWidth-innerWidth, document.body.scrollWidth-innerWidth),
      bad,
      side: buttons.every((b,i) => !i || (Math.abs(b.left-buttons[0].left) < 3 && b.top > buttons[i-1].top)),
      offenders: [...document.querySelectorAll('main *')].filter(el => el.getBoundingClientRect().right > innerWidth+1)
        .slice(0,8).map(el => [el.tagName, el.className || el.id,Math.round(el.getBoundingClientRect().right)])
    };
  });
  if(width>900)assert(!metrics.side, width+'px navigation should use the hotbar: '+view);
  assert(metrics.over <= 1 && !metrics.bad.length, width+'px overflow on '+view+': '+JSON.stringify(metrics));
}

async function main() {
  if(out) fs.mkdirSync(out,{recursive:true});
  const browser = await launchBrowser();
  try {
    const page = await browser.newPage({viewport:{width:1440,height:960},reducedMotion:'reduce'});
    page.setDefaultTimeout(9000);
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    await page.goto(base);
    await page.locator('.demo-options summary').click();await page.locator('[data-demo=alice]').click();
    await page.locator('#login-form button[type=submit]').click();
    await page.locator('#content h1').waitFor();
    for(const [width,height] of sizes){
      await page.setViewportSize({width,height});const narrow=width<=900;
      const rail = page.locator('.sidebar .nav');
      assert.equal(await rail.locator('[data-view]').count(),views.length);
      for(const view of views){
        if(narrow){
          await page.locator('#rail-toggle').click();await page.locator('body.rail-open').waitFor();
        }
        const dest=rail.locator('[data-view="'+view+'"]');await dest.click();
        await rail.locator('[data-view="'+view+'"][aria-current=page]').waitFor({state:'attached'});
        await page.locator('#content h1').waitFor();
        if(narrow) await page.locator('body:not(.rail-open)').waitFor();
        await dimensions(page,view,width);
        if(out&&view==='feed'&&(width===1440||width===390)){
          await page.evaluate(()=>window.scrollTo(0,0));
          await page.screenshot({path:path.join(out,'rail-'+(width===1440?'desktop':'mobile')+'.png')});
        }
        if(view==='feed'&&width===390){
          await page.locator('#rail-toggle').click();await page.locator('body.rail-open').waitFor();
          const drawer=await rail.boundingBox();
          assert(drawer.width>=190 && drawer.x>=0 && drawer.x+drawer.width<=width+1,'drawer must fit viewport');
          const labels=await rail.locator('.nav-label').evaluateAll(els=>els.map(e=>e.getBoundingClientRect().toJSON()));
          assert.equal(labels.length,views.length);
          assert(labels.every(x=>x.width>20 && x.right<=drawer.x+drawer.width+1),'all drawer labels must be visible');
          if(out) await page.screenshot({path:path.join(out,'rail-drawer.png')});
          await page.keyboard.press('Escape');await page.locator('body:not(.rail-open)').waitFor();
          await page.locator('#rail-toggle').click();await page.locator('body.rail-open').waitFor();
          const mask=await page.locator('#rail-scrim').boundingBox();assert(mask);
          await page.locator('#rail-scrim').click({position:{x:Math.floor(mask.width-4),y:Math.floor(mask.height-5)}});
          await page.locator('body:not(.rail-open)').waitFor();
        }
      }
      console.log('PASS',width+' x '+height,'seven main routes, hotbar navigation, content widths');
    }
    assert.deepEqual(errors,[]);
  } finally {await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
