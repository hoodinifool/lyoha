const fs = require('node:fs');
process.chdir(__dirname);
const read = file=>fs.readFileSync(file,'utf8');
let src=read('preview.html').replace('RENDERER_BIN',fs.readFileSync('../../work/signal/renderer.wasm').toString('base64'));
let licenses='';
for(const family of ['Manrope','Oxanium']){
 const path='fonts/'+family;
 src=src.replace(path+'.ttf','data:font/ttf;base64,'+fs.readFileSync(path+'.ttf').toString('base64'));
 licenses+=read(path+'-OFL.txt')+'\n';
}
fs.writeFileSync('../lyoha-2.13.1.html',src.replace('FONT_NOTICES',licenses));
