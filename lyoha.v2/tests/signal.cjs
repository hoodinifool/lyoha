const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
 try {
 const p=await browser.newPage({viewport:{width:1170,height:840}});
 const errors=[];p.on('pageerror',e=>errors.push(e));
 await p.goto('file://'+path.resolve('avatars/lyoha-2.13.1.html'));
 await p.evaluate(()=>document.fonts.ready);
 p.setDefaultTimeout(2500);
 const click=(id,n)=>p.locator('#'+id+' button').nth(n).click();
 const key=i=>click('keys',i);
 const screen=()=>p.locator('#content').innerText();
 await p.waitForTimeout(360);
 await p.screenshot({path:'avatars/signal/cloud-overview.png',fullPage:true});
 const first=await p.locator('#hero').evaluate(c=>c.toDataURL());await p.waitForTimeout(200);
 assert.notEqual(first,await p.locator('#hero').evaluate(c=>c.toDataURL()));
 await p.locator('#play').click();
 const frames=new Set();
 for(let i=0;i<4;i++){
 await click('grid',i);
 const data=await p.locator('#hero').evaluate(c=>c.toDataURL());
 assert.equal(data,await p.locator('#grid [aria-pressed=true] canvas').evaluate(c=>c.toDataURL()));
 frames.add(data);
 assert.equal(await p.locator('#badge').isVisible(),false);
 }
 assert.equal(frames.size,4);
 assert.doesNotMatch(await p.locator('body').innerText(),/Шифр|Орбита|Рельеф/);
  await key(0);assert.match(await p.locator('#status').innerText(),/65%/);
 await key(3);assert.match(await p.locator('#status').innerText(),/75%/);
 await p.locator('#hero').click();
 assert.match(await screen(),/16:24/);
 await p.screenshot({path:'avatars/signal/cloud-clock.png',fullPage:true});
 const badge=await p.locator('#badge').evaluate(c=>c.toDataURL());
 assert.ok(await p.locator('#badge').isVisible());
 await key(1);assert.ok(await p.locator('#badge').isVisible());
 assert.equal(badge,await p.locator('#badge').evaluate(c=>c.toDataURL()));
 assert.match(await screen(),/1\/3/);
 await key(3);assert.match(await screen(),/2\/3/);
 await key(0);await key(1);assert.match(await screen(),/Работа/);
 await key(1);assert.match(await screen(),/Личное/);
 await key(2);await key(2);assert.match(await screen(),/Прибытие/);
 await key(3);assert.match(await screen(),/Обливион/);
 await key(2);await p.locator('#content').click();
 await p.locator('#size').click();
 const box=await p.locator('#hero').boundingBox();
 assert.equal(box.width,144);assert.equal(box.height,144);
 await p.mouse.move(box.x+120,box.y+60);await p.mouse.down();await p.mouse.move(box.x+30,box.y+60,{steps:10});await p.mouse.up();
 assert.equal(await p.locator('#grid [aria-pressed=true]').innerText().then(s=>s.includes("Говорит")),true);
 assert.ok(await p.locator('#hero').isVisible());
 await click('modes',2);
 await p.mouse.move(box.x+120,box.y+60);await p.mouse.down();await p.mouse.move(box.x+30,box.y+60,{steps:10});await p.mouse.up();
 assert.match(await screen(),/2\/3/);
 await p.locator('#size').click();
 for(const width of [390,320,800]){
 await p.setViewportSize({width,height:844});await p.waitForTimeout(120);
 assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth),width);
 }
 await p.goto('file://'+path.resolve('avatars/signal/cloud.gif'));
 assert.equal(await p.locator('img').evaluate(i=>i.naturalWidth),432);
 assert.deepEqual(errors,[]);
 console.log('All four cloud states, small cloud icon, motion, volume, pages, filters, swipe, scale and viewport tests passed')
 }finally{await browser.close()}
})()
