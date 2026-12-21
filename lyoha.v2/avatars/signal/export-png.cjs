// Take local screenshots of the shipped mock-up. No server or board connection.
const {chromium}=require('playwright');
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const out=path.join(__dirname,'..','PNG-2.13.1');
for(const dir of ['Экраны','Диалог','Аватары']) fs.mkdirSync(path.join(out,dir),{recursive:true});
const states=['Покой','Слушает','Думает','Говорит'];
const screens=[
 ['Часы',1],['Дела 1',2,0,0],['Дела 2',2,0,1],['Дела 3',2,0,2],
 ['Работа 1',2,1,0],['Работа 2',2,1,1],['Личное',2,2,0],
 ['Кино 1',3,0,0],['Кино 2',3,0,1],['Громкость на часах',1,0,0,true]
];
const imageList=[];
const num=n=>String(n).padStart(2,'0');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
 try{
 const errors=[];
 const p=await browser.newPage({viewport:{width:1200,height:910},reducedMotion:'reduce'});
 p.on('pageerror',e=>errors.push(e));
 await p.route('**/*',r=>r.request().url().startsWith('file:')?r.continue():r.abort());
 await p.goto(pathToFileURL(path.resolve(__dirname,'../lyoha-2.13.1.html')).href);
 await p.addStyleTag({content:`
  *,*::before,*::after{transition:none!important;animation:none!important}
  #device{position:fixed;top:0;left:0;width:960px!important;height:720px!important;border:0;border-radius:0;z-index:20;overflow:hidden}
  #lcd{transform:scale(3)!important}
  #content:hover,#keys button:hover{filter:none}
 `});
 await p.evaluate(async()=>{paused=true;await document.fonts.ready;await document.fonts.load('570 68px Oxanium','16:24');await document.fonts.load('750 20px Manrope','Дела')});
 async function save(dir,label,config){
  const raw=await p.evaluate(o=>{
   mode=o.mode;phase=o.phase??1;
   filter=o.filter||0;page=o.page||0;update();
   if(o.notification) $('status').textContent='Громкость 75%';
   if(mode>=2&&page*4>=rows().length)throw Error('Missing page');
   if(mode===0)return $('hero').toDataURL();
  },config);
  if(raw&&dir==='Диалог')fs.writeFileSync(path.join(out,'Аватары',label+'.png'),Buffer.from(raw.split(',')[1],'base64'));
  const dest=path.join(out,dir,label+'.png');
  const buf=await p.screenshot({path:dest,clip:{x:0,y:0,width:960,height:720}});
  assert.equal(buf.readUInt32BE(16),960);assert.equal(buf.readUInt32BE(20),720);
  imageList.push('data:image/png;base64,'+buf.toString('base64'));
 }
 for(let i=0;i<screens.length;i++){
  const [name,mode,filter,page,notification]=screens[i];
  await save('Экраны',num(i+1)+' '+name,{mode,filter,page,notification})
 }
 for(let j=0;j<4;j++){
  const name=num(j+1)+' Облако — '+states[j];
  await save('Диалог',name,{mode:0,phase:j});
 }
 await save('Экраны','11 Громкость в диалоге',{mode:0,phase:3,notification:true});
 await p.evaluate(()=>{
   window.onresize=null;
   document.querySelector('main').remove();
   document.body.innerHTML='<article></article>';
 });
 await p.addStyleTag({content:`
  body{margin:0;background:#0a1012;color:#edf6f5}
  article{width:max-content;padding:40px 42px 44px}
  .top{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #2e393c;padding-bottom:24px;margin-bottom:26px}
  .top h1{font-size:30px}
  .top span{color:#62f6c0;font:570 22px Oxanium;padding-left:9px}
  .top strong{font:650 26px Manrope;letter-spacing:-.7px}
  .set{display:grid;gap:26px 26px}
  figure{margin:0}
  figcaption{font-size:22px;font-weight:650;letter-spacing:-.3px;display:flex;align-items:center;gap:11px;margin:0 0 11px 1px}
  figcaption em{color:#62f6c0;font:550 16px Oxanium}
  img{display:block;width:100%;height:auto;border-radius:17px;outline:1px solid #354044}
  .bottom{display:flex;justify-content:space-between;color:#9eb0b6;font-size:16px;margin-top:27px}
  .bottom small{font-size:15px;letter-spacing:.04em}
  .matrix figcaption{font-size:18px}
 `});
 async function sheet(file,heading,ids,labels,cols,width,blurb){
  const images=ids.map(i=>imageList[i]);
  await p.setViewportSize({width:cols*width+26*(cols-1)+84,height:1800});
  await p.evaluate(async ({images,labels,cols,width,heading,blurb})=>{
   const a=document.querySelector('article');
   a.innerHTML='<div class="top"><h1>ЛЁХА<span>2.13.1</span></h1><strong>'+heading+'</strong></div><div class="set"></div><div class="bottom"><div>'+blurb+'</div><small>ESP32-S3 &nbsp; / &nbsp; 320 × 240</small></div>';
   const grid=a.querySelector('.set');
   grid.style.gridTemplateColumns='repeat('+cols+', '+width+'px)';
   if(cols===4)grid.classList.add('matrix');
   images.forEach((url,i)=>{
    const fig=document.createElement('figure');
    fig.innerHTML='<figcaption><em>'+String(i+1).padStart(2,'0')+'</em>'+labels[i]+'</figcaption><img>';
    fig.querySelector('img').src=url;grid.append(fig)
   });
   await Promise.all([...a.querySelectorAll('img')].map(e=>e.decode()));await document.fonts.ready;
  },{images,labels,cols,width,heading,blurb});
  await p.locator('article').screenshot({path:path.join(out,file+'.png')});
 }
 await sheet('00 Обзор','Облако',[0,1,6,7,10,11,12,13],['Часы','Дела','Личное','Кино',...states],2,480,'Макет с демонстрационными данными');
 await sheet('01 Интерфейс','Часы и списки',[0,1,4,6,7,14],['Часы','Все дела','Рабочие дела','Личные дела','Кино','Громкость'],2,544,'Макет с демонстрационными данными');
 await sheet('02 Облако','Облако',[10,11,12,13],states,2,512,'Четыре состояния Лёхи');
 assert.deepEqual(errors,[]);
 console.log('Saved',out);
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
