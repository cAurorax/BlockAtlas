const assert=require('node:assert/strict'),path=require('path');
const {launchBrowser} = require('../runtime.cjs');
const url=process.env.SOCIAL_TEST_URL;if(!url)throw Error('Run inside python -m tests.integration.community.verify_social with an isolated database');
(async()=>{const b=await launchBrowser();try{
 async function login(n,pw){let c=await b.newContext({viewport:{width:1024,height:780}}),p=await c.newPage();await p.goto(url);await p.locator('#username').fill(n);await p.locator('#password').fill(pw);await p.locator('#login-form button').click();await p.locator('.journal').waitFor();return [c,p]}
 const [bob,p]=await login('bob','Bob12345!'),[carol,q]=await login('carol','Carol123!');
 for(const visibility of ['friends','private'])assert((await carol.request.post(url+'/api/posts',{data:{content:'qa-'+visibility,visibility}})).ok());
 const original=p.locator('.journal-card').filter({has:p.locator('.author-link[href="#player/4"]')}).first();
 await original.locator('.post-open').click();await p.getByRole('heading',{name:'帖子详情'}).waitFor();
 await p.waitForFunction(()=>document.querySelector('.story-detail .post-heat span')?.textContent==='1');
 assert(await p.locator('.post-heat img').evaluate(img=>img.src.endsWith('/blaze_powder.png')&&img.naturalWidth>0));
 const detail=p.url();await p.locator('.author-face').click();await p.getByRole('button',{name:'申请好友'}).click();await p.getByText('已申请 · 等待确认').waitFor();assert.equal(await p.getByText('qa-friends',{exact:true}).count(),0);assert.equal((await bob.request.post(url+'/api/friends',{data:{user_id:4}})).status(),409);
 await q.locator('.author-face[href="#player/3"]').first().click();await q.getByRole('button',{name:'接受好友申请'}).click();await q.getByText('已是好友',{exact:true}).waitFor();
 await p.reload();await p.getByText('已是好友',{exact:true}).waitFor();await p.getByText('qa-friends',{exact:true}).waitFor();assert.equal(await p.getByText('qa-private',{exact:true}).count(),0);
 await p.locator('#social-back').click();await p.waitForURL(detail);await p.getByRole('heading',{name:'帖子详情'}).waitFor();
 await p.goto(url+'/#player/3');await p.getByText('这是你自己').waitFor();assert.equal(await p.locator('#player-request').count(),0);
 console.log('PASS post -> player home, apply/duplicate protection, incoming acceptance, self profile, feed visibility before and after acceptance, and return to the exact source post.');
 const [,alice]=await login('alice','Alice123!');
 await alice.goto(url+'/#friends');
 await alice.fill('#find-friend input','carol');
 await alice.locator('.friend').filter({hasText:'@carol'}).locator('[data-accept]').click();
 await alice.waitForSelector('[data-chat="4"]');
 assert.equal(await alice.inputValue('#find-friend input'),'carol');

 // Ensure that media filters and score sorting operate before pagination.
 for(let i=0;i<13;i++){
   const data={content:i===0?'qa_100%!':'qa-'+i,visibility:'public',tags:['分页测试']};
   assert((await bob.request.post(url+'/api/posts',{data})).ok());
 }
 await p.goto(url+'/');
 const hero=await p.waitForSelector('.portal-hero');
 assert.equal(await p.locator('#portal-post-count').count(),0);
 await p.click('[data-pcat="recommended"]');
 await p.waitForSelector('[data-pcat="recommended"].active');
 assert.equal(await p.locator('.journal-card').count(),12);
 await p.click('[data-pcat="image"]');
 await p.waitForSelector('[data-pcat="image"].active');
 assert(await hero.evaluate(node=>node.isConnected));
 assert.equal(await p.locator('.journal-card').count(),2);
 assert.equal(await p.locator('#next').count(),0);
 await p.click('[data-pcat="top"]');
 await p.waitForSelector('[data-pcat="top"].active');
 assert.match(await p.locator('.post-score').first().innerText(),/5\.0/);
 await p.locator('.feed-more').scrollIntoViewIfNeeded();
 await p.locator('.journal-card').nth(12).waitFor();
 await p.locator('.feed-more').waitFor({state:'hidden'});
 assert(await p.isVisible('[data-pcat="top"].active'));
 await p.click('[data-pcat="all"]');
 await p.waitForSelector('[data-pcat="all"].active');
 await p.click('#filter-toggle');
 const submit='#filter button[type=submit]';
 await p.click('[data-picker=start]');
 await p.click('[data-step="-1"]');
 await p.click('[data-step="1"]');
 await p.locator('[data-day]').nth(2).click();
 assert(await p.locator('[data-day]').first().isDisabled());
 await p.locator('[data-day]').nth(2).click();
 assert.equal(await p.inputValue('#filter [name=start]'),await p.inputValue('#filter [name=end]'));
 await p.click('[data-range="0"]');
 await p.fill('#filter [name=q]','_');
 await p.click(submit);
 await p.getByText('qa_100%!',{exact:true}).waitFor();
 assert.equal(await p.locator('.journal-card').count(),1);
 const percent=await bob.request.get(url+'/api/posts?q=100%25%21');
 assert.equal((await percent.json()).total,1);
 await p.fill('#filter [name=q]','');
 await p.fill('#filter-tags','分页测试');
 await p.press('#filter-tags','Enter');
 await p.click(submit);
 await p.locator('.feed-more').scrollIntoViewIfNeeded();
 await p.locator('.journal-card').nth(12).waitFor();
 await p.locator('.feed-more').waitFor({state:'hidden'});
 await p.locator('.post-options summary').last().click();
 await p.locator('[data-delete]').last().click();
 await p.click('#confirm');
 await p.getByText('qa_100%!',{exact:true}).waitFor({state:'detached'});
 await p.getByText('qa-12',{exact:true}).waitFor();
 assert.equal(await p.locator('.journal-card').count(),12);

 // Title, tags, inclusive date range, and detail deletion from My posts.
 await p.click('#account-home');
 await p.click('[data-section=mine]');
 await p.click('#create-post');
 await p.fill('#post-title','小屋日志 <b>1</b>');
 await p.fill('#post-content','新家\n第二行');
 for(const name of ['生存','探索','建筑','探索']){
   await p.fill('#post-tags',name);
   await p.press('#post-tags','Enter');
 }
 await p.click('#post-form [data-remove-tag="1"]');
 assert.equal(await p.locator('#post-form [data-remove-tag]').count(),2);
 await p.click('#save-post');
 await p.getByText('小屋日志 <b>1</b>',{exact:true}).waitFor();
 const search=await bob.request.get(url+'/api/posts?q='+encodeURIComponent('小屋日志'));
 assert(search.ok());
 assert.equal((await search.json()).items[0].content,'新家\n第二行');
 await p.click('#filter-toggle');
 await p.fill('#filter [name=q]','小屋日志');
 for(const name of ['生存','建筑']){
   await p.fill('#filter-tags',name);
   await p.press('#filter-tags','Enter');
 }
 await p.click('[data-picker=start]');
 await p.click('[data-day][aria-current=date]');
 await p.click('[data-day][aria-current=date]');
 await p.click(submit);
 await p.waitForFunction(()=>document.querySelectorAll('.journal-card').length===1);
 await p.click('.post-open');
 await p.locator('.story-detail .journal-copy p').filter({hasText:'第二行'}).waitFor();
 await p.click('.post-options summary');
 await p.click('[data-delete]');
 await p.click('#confirm');
 await p.getByRole('heading',{name:'我的发布'}).waitFor();
 assert.equal(new URL(p.url()).hash,'#mine');
 assert.equal(await p.inputValue('#filter [name=q]'),'小屋日志');
 assert.equal(await p.locator('.journal-card').count(),0);
 console.log('PASS title/body, chip selection and removal, same-day inclusive filter, delete in detail stays in My posts.');

 await p.goto(url+'/#settings');
 await p.click('[data-vis-pick=private]');
 await p.click('#save-profile-btn');
 await p.getByText('个人资料已保存',{exact:true}).waitFor();
 await p.goto(url+'/');
 await p.reload();
 await p.click('#create-post');
 assert.equal(await p.inputValue('#post-visibility'),'private');
 await p.click('#close-modal');
 console.log('PASS global feed categories, sorting, literal search, invalid range recovery, last-page delete, and default privacy after reload.');

 await p.goto(url+'/#friends');
 await p.fill('#find-friend input','alice');
 await p.click('#find-friend button');
 await p.waitForSelector('[data-add-friend="2"]:disabled');
 await p.click('#content [data-view=coop]');
 await p.waitForURL(url+'/#coop');
 await p.goto(url+'/#friends');
 const openAlice=async()=>{
   await p.click('[data-chat="2"]');
   await p.waitForSelector('#chat-log > *');
 };
 await openAlice();
 await bob.setOffline(true);
 try {
   for(const body of ['离线一','离线二']){
     await p.fill('#chat-compose input',body);
     await p.click('#chat-compose button');
     await p.locator('.msg.failed').filter({hasText:body}).waitFor();
   }
   assert.equal(await p.locator('.msg.failed').count(),2);
 } finally {await bob.setOffline(false)}
 await p.fill('#chat-compose input','未发草稿');
 await p.click('[data-invite]');
 await p.fill('#chat-invite-form [name=note]','未发备注');
 await p.click('.chat-close');
 await p.click('[data-chat="4"]');
 await p.waitForSelector('#chat-log > *');
 assert.equal(await p.inputValue('#chat-compose input'),'');
 assert.equal(await p.inputValue('#chat-invite-form [name=note]'),'');
 assert.equal(await p.locator('.msg.failed').count(),0);
 await p.click('.chat-close');
 await openAlice();
 assert.equal(await p.inputValue('#chat-compose input'),'未发草稿');
 await p.click('.chat-close');
 const switchUser=async(name,pw)=>{
   await p.click('#account-home');
   await p.click('#logout');
   await p.fill('#username',name);
   await p.fill('#password',pw);
   await p.click('#login-form button');
   await p.waitForSelector('#find-friend');
 };
 await switchUser('carol','Carol123!');
 await openAlice();
 assert.equal(await p.locator('.msg.failed').count(),0);
 assert.equal(await p.inputValue('#chat-compose input'),'');
 assert.equal(await p.inputValue('#chat-invite-form [name=note]'),'');
 await p.click('.chat-close');
 await switchUser('bob','Bob12345!');
 await openAlice();
 assert.equal(await p.inputValue('#chat-compose input'),'');
 assert.equal(await p.locator('.msg.failed').count(),2);
 await p.locator('[data-retry]').first().click();
 await p.locator('.msg.mine').filter({hasText:'离线一'}).waitFor();
 assert.equal(await p.locator('.msg.failed').count(),1);
 await p.click('[data-drop-queue]');
 await p.click('.chat-close');
 await p.goto(url+'/');
 await p.click('#create-post');
 assert.equal(await p.inputValue('#post-visibility'),'private');
 await p.click('#close-modal');
 console.log('PASS friends, offline retries, account and peer isolation, and default privacy after login.');

 await alice.click('#new-room');
 await alice.fill('#room-name','测试小队');
 await alice.check('[name=member][value="3"]');
 await alice.fill('#fp-search','nothing-matches-this-name');
 assert.ok(await alice.isVisible('#room-form [data-empty]'));
 await alice.fill('#fp-search','carol');
 await alice.check('[name=member][value="4"]');
 await alice.fill('#fp-search','');
 assert.equal(await alice.locator('#room-form [name=member]:checked').count(),2);
 const roomLayout=()=>alice.locator('#room-form .fp-list').evaluate(el=>({
   columns:getComputedStyle(el).gridTemplateColumns.split(' ').length,
   height:el.clientHeight,overflow:el.scrollWidth-el.clientWidth,
 }));
 const desktop=await roomLayout();
 assert.ok(desktop.columns===2&&desktop.height>=300&&desktop.overflow===0);
 if(process.env.ATLAS_UI_EVIDENCE)await alice.locator('#create-room').screenshot({
   path:path.join(process.env.ATLAS_UI_EVIDENCE,'create-room.png'),animations:'disabled',
 });
 await alice.setViewportSize({width:320,height:580});
 const mobile=await roomLayout();
 assert.ok(mobile.columns===1&&mobile.height>=150&&mobile.overflow===0);
 assert.ok(await alice.locator('#create-room').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
 await alice.setViewportSize({width:1024,height:780});
 await alice.click('#room-form button[type=submit]');
 await alice.fill('#chat-compose input','试发群消息');
 await alice.click('#chat-compose button');
 await alice.locator('.msg.mine').filter({hasText:'试发群消息'}).waitFor();
 await p.click('#notif-bell');
 await p.locator('.notif-item').filter({hasText:'测试小队'}).click();
 await p.locator('#chat-name').filter({hasText:'测试小队'}).waitFor();
 assert.doesNotMatch(await p.locator('.room-chip').first().innerText(),/未读/);
 await p.fill('.chat-search','sender');
 assert.equal(await p.locator('.chat-log .msg').count(),0);
 await p.fill('.chat-search','群消息');
 assert.equal(await p.locator('.chat-log .msg').count(),1);
 console.log('PASS group notification routing, title, read state and message search.');
 }finally{await b.close()}})().catch(err=>{console.error(err);process.exit(1)});
