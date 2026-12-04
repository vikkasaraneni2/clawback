import * as pdfjs from './pdf/pdf.mjs';
pdfjs.GlobalWorkerOptions.workerSrc=new URL('./pdf/pdf.worker.mjs',import.meta.url).href;
const within=(p,ms,msg)=>{let t;return Promise.race([p,new Promise((_,rej)=>{t=setTimeout(()=>rej(Error(msg)),ms)})]).finally(()=>clearTimeout(t))};
export async function read(files,status){
 const deadline=Date.now()+120000;
 await import('./ocr/tesseract.min.js');
 const base=new URL('./ocr/',import.meta.url).href;
 const worker=await Tesseract.createWorker('eng',1,{workerPath:base+'worker.min.js',corePath:base+'tesseract-core-lstm.wasm.js',langPath:base,workerBlobURL:false,cacheMethod:'none'});
 await worker.setParameters({tessedit_pageseg_mode:'4',preserve_interword_spaces:'1'});
 const sources=[],inputs=[];
 try{
 for(const [index,file] of files.entries()){
 const buffer=await file.arrayBuffer();
 if(new TextDecoder().decode(buffer.slice(0,5))!=='%PDF-')throw Error('Choose a PDF for each document.');
 const pdf=await within(pdfjs.getDocument({data:buffer,isEvalSupported:false,useSystemFonts:true,maxImageSize:10000000,stopAtErrors:true}).promise,20000,'Reading took too long. Try a smaller or clearer PDF.');
 try{
 if(pdf.numPages>6)throw Error('Choose documents with six pages or fewer.');
 const lines=[],pages=[];
 for(let n=1;n<=pdf.numPages;n++){
 status('Reading '+(index?'insurance statement':'medical bill')+' · page '+n+' of '+pdf.numPages);
 const page=await pdf.getPage(n),v=page.getViewport({scale:1});
 const view=page.getViewport({scale:Math.min(2.8,2300/Math.max(v.width,v.height))});
 const canvas=document.createElement('canvas');canvas.width=Math.ceil(view.width);canvas.height=Math.ceil(view.height);
 await page.render({canvasContext:canvas.getContext('2d'),viewport:view}).promise;
 if(Date.now()>deadline)throw Error('Reading took too long. Try fewer or clearer pages.');
 const {data}=await within(worker.recognize(canvas,{}, {blocks:true,text:false}),30000,'Reading a page took more than 30 seconds. Try a smaller or clearer copy.');
 for(const block of data.blocks||[])for(const para of block.paragraphs)for(const line of para.lines){
 const words=line.words||[], heights=words.map(w=>w.bbox.y1-w.bbox.y0).sort((a,b)=>a-b);
 const gap=1.25*(heights[Math.floor(heights.length/2)]||1);
 const text=words.map((w,i)=>(i?(w.bbox.x0-words[i-1].bbox.x1>gap?'   ':' '):'')+w.text).join('');
 const b=line.bbox;lines.push({page:n-1,text:(text||line.text).trim(),conf:line.confidence,bbox:[b.x0/canvas.width,b.y0/canvas.height,b.x1/canvas.width,b.y1/canvas.height]});
 }
 pages.push(canvas.toDataURL('image/jpeg',.68));canvas.width=canvas.height=0;page.cleanup();
 }
 sources.push(pages);inputs.push({name:file.name,pages:pdf.numPages,lines});
 }finally{await pdf.destroy()}
 }
 return {sources,inputs};
 }finally{await worker.terminate()}
}
