import * as pdfjs from './pdf/pdf.mjs';
pdfjs.GlobalWorkerOptions.workerSrc=new URL('./pdf/pdf.worker.mjs',import.meta.url).href;
const within=(p,ms,msg)=>{let t;return Promise.race([p,new Promise((_,rej)=>{t=setTimeout(()=>rej(Error(msg)),ms)})]).finally(()=>clearTimeout(t))};
// One hard deadline covers every stage: loading the reader, starting its worker,
// opening each PDF, drawing each page and reading its text. Per-stage limits still apply,
// but no stage may run past the overall deadline.
export const TOTAL_MS=120000;
export async function read(files,status){
 const deadline=Date.now()+TOTAL_MS;
 const tooLong='Reading took longer than 2 minutes. Try fewer or clearer pages.';
 const step=(p,ms,msg)=>{const left=deadline-Date.now();if(left<=0)return Promise.reject(Error(tooLong));return left<ms?within(p,left,tooLong):within(p,ms,msg)};
 let worker,finished=false;
 try{
 await step(import('./ocr/tesseract.min.js'),20000,'The text reader could not load. Refresh and try again.');
 const base=new URL('./ocr/',import.meta.url).href;
 const starting=Tesseract.createWorker('eng',1,{workerPath:base+'worker.min.js',corePath:base+'tesseract-core-lstm.wasm.js',langPath:base,workerBlobURL:false,cacheMethod:'none'});
 starting.then(w=>{if(finished)w.terminate().catch(()=>{})}).catch(()=>{}); // a worker that starts after a timeout is shut down
 worker=await step(starting,30000,'The text reader could not start. Refresh and try again.');
 await step(worker.setParameters({tessedit_pageseg_mode:'4',preserve_interword_spaces:'1'}),10000,'The text reader could not start. Refresh and try again.');
 const sources=[],inputs=[];
 for(const [index,file] of files.entries()){
 const buffer=await step(file.arrayBuffer(),10000,'This file could not be opened.');
 if(new TextDecoder().decode(buffer.slice(0,5))!=='%PDF-')throw Error('Choose a PDF for each document.');
 const task=pdfjs.getDocument({data:buffer,isEvalSupported:false,useSystemFonts:true,maxImageSize:10000000,stopAtErrors:true});
 let pdf;
 try{pdf=await step(task.promise,20000,'Opening the PDF took too long. Try a smaller or clearer PDF.')}catch(e){task.destroy().catch(()=>{});throw e}
 try{
 if(pdf.numPages>6)throw Error('Choose documents with six pages or fewer.');
 const lines=[],pages=[];
 for(let n=1;n<=pdf.numPages;n++){
 status('Reading '+(index?'insurance statement':'medical bill')+' · page '+n+' of '+pdf.numPages);
 const page=await step(pdf.getPage(n),10000,'A page took too long to open. Try a smaller or clearer PDF.'),v=page.getViewport({scale:1});
 const view=page.getViewport({scale:Math.min(2.8,2300/Math.max(v.width,v.height))});
 const canvas=document.createElement('canvas');canvas.width=Math.ceil(view.width);canvas.height=Math.ceil(view.height);
 const drawing=page.render({canvasContext:canvas.getContext('2d'),viewport:view});
 try{await step(drawing.promise,20000,'Drawing a page took too long. Try a smaller or clearer PDF.')}catch(e){drawing.cancel();throw e}
 const {data}=await step(worker.recognize(canvas,{}, {blocks:true,text:false}),40000,'Reading a page took more than 40 seconds. Try a smaller or clearer copy.');
 for(const block of data.blocks||[])for(const para of block.paragraphs)for(const line of para.lines){
 const words=line.words||[], heights=words.map(w=>w.bbox.y1-w.bbox.y0).sort((a,b)=>a-b);
 const gap=1.25*(heights[Math.floor(heights.length/2)]||1);
 const text=words.map((w,i)=>(i?(w.bbox.x0-words[i-1].bbox.x1>gap?'   ':' '):'')+w.text).join('');
 const b=line.bbox;lines.push({page:n-1,text:(text||line.text).trim(),conf:line.confidence,bbox:[b.x0/canvas.width,b.y0/canvas.height,b.x1/canvas.width,b.y1/canvas.height]});
 }
 pages.push(canvas.toDataURL('image/jpeg',.68));canvas.width=canvas.height=0;page.cleanup();
 }
 sources.push(pages);inputs.push({name:file.name,pages:pdf.numPages,lines});
 }finally{pdf.destroy().catch(()=>{})}
 }
 return {sources,inputs};
 }finally{finished=true;if(worker)worker.terminate().catch(()=>{})}
}
