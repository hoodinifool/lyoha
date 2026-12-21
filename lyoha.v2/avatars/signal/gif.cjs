// A full turn of the cloud in the speaking state, with a simulated audio envelope.
const {GIFEncoder, quantize, applyPalette} = require('../../work/.signal-tools/node_modules/gifenc');
const fs=require('node:fs');
process.chdir(__dirname);
const {render,memory}=new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync('../../work/signal/renderer.wasm'))).exports;
const gif=GIFEncoder();
const w=432,n=112,rgba=new Uint8Array(w*w*4);
let palette;
for(let frame=0;frame<n;frame++){
 const t=(frame/n+.03)%1;
 const rgb=new Uint16Array(memory.buffer,render(3,t,.12+.8*Math.abs(Math.sin(25*Math.PI*t)*Math.cos(10*Math.PI*t))),144*144);
 for(let i=0;i<rgb.length;i++){
  const k=4*(3*Math.floor(i/144)*w+3*(i%144)),v=rgb[i];
  for(let y=0;y<3;y++)for(let x=0;x<3;x++){
   const j=k+4*(w*y+x);
   rgba[j]=(v>>11)*255/31;rgba[j+1]=(v>>5&63)*255/63;rgba[j+2]=(v&31)*255/31;rgba[j+3]=255;
  }
 }
 if(!palette)palette=quantize(rgba,256);
 gif.writeFrame(applyPalette(rgba,palette),w,w,{palette:frame===0?palette:undefined,repeat:0,delay:70});
}
gif.finish();
fs.writeFileSync('cloud.gif',gif.bytes());
