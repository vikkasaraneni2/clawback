const $=id=>document.getElementById(id);
const make=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(parent)parent.append(node);return node};
const button=(text,parent,fn)=>{const b=make('button',text,parent);b.onclick=fn;return b};
const money=c=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(c/100);
const files=[null,null];let engine,views=[],answers={},sample=false,busy=false;
const status=text=>{$('status').textContent=text};
for(const [i,title] of ['Medical bill','Insurance statement'].entries()){
 const row=make('div',undefined,$('files'));row.className='row';
 const label=make('label',undefined,row);label.htmlFor='file'+i;
 const words=make('span',undefined,label);make('strong',title,words);
 const desc=make('small',i?'Explanation of benefits (EOB)':'Itemized bill from your provider',words);
 const input=make('input',undefined,row);input.type='file';input.id=label.htmlFor;input.accept='application/pdf,.pdf';
 const pick=make('label','Choose PDF',row);pick.className='choose';pick.htmlFor=input.id;
 input.onchange=()=>{let f=input.files[0];status('');if(f&&(!f.size||f.size>10*1024*1024)){status('Choose a nonempty PDF under 10 MB.');input.value='';f=null}files[i]=f;desc.textContent=f?.name||(i?'Explanation of benefits (EOB)':'Itemized bill from your provider');pick.textContent=f?'Replace':'Choose PDF';$('review').disabled=!files.every(Boolean)};
}
$('privacy').onclick=()=>document.querySelector('dialog').showModal();$('close').onclick=()=>document.querySelector('dialog').close();
function lock(value){busy=value;for(const node of document.querySelectorAll('#start input,#start button'))node.disabled=value;$('review').disabled=value||!files.every(Boolean)}
function calculate(payload){return new Promise((resolve,reject)=>{engine.onmessage=e=>e.data.report?resolve(e.data.report):reject(Error(e.data.error));engine.onerror=()=>reject(Error('The document reader could not start. Refresh and try again.'));engine.postMessage(payload)})}
const tracker=$('tracker'), events=$('events');
async function runReview(isSample, updating=false){
 if(busy)return;
 lock(true);sample=isSample;
 tracker.hidden=false;events.replaceChildren();$('mode').textContent='Agent review';
 tracker.scrollIntoView({block:'start'});status('');
 let local=false, report, inputs, selected, draft;
 let phase=updating?'read':'start';
 let sourceFiles=files;
 function log(title){const row=make('li',title,events);return row}
 try{
  if(!updating){
   log('Starting document review');
   answers={};engine?.terminate();engine=new Worker('engine.js');
   if(isSample)sourceFiles=await Promise.all(['bill','eob'].map(async kind=>{
    const response=await fetch('sample/difference_'+kind+'.pdf');
    if(!response.ok)throw Error('Sample files unavailable.');
    return new File([await response.blob()],'sample_'+kind+'.pdf',{type:'application/pdf'})
   }));
  }else log('Using previously read pages');
  for(let turn=0;turn<6;turn++){
   const keys=report?.questions.map(q=>q.key)||[];
   const required={start:'inspect_documents',read:'reconcile_documents',checked:keys.length?'select_question':'prepare_request',clarified:'prepare_request',draft_first:'select_question',prepared:'finish_review'}[phase];
   let action={name:required,key:keys[0]};
   if(!local){
    try{
     const response=await fetch('https://clawback-review-agent.bsmilen.chatgpt.site/step',{method:'POST',credentials:'omit',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(13000),body:JSON.stringify({phase,status:report?.status||'unknown',questions:keys})});
     if(!response.ok)throw Error();
     const choice=await response.json();
     const draftFirst=phase==='checked' && keys.length && choice.name==='prepare_request';
     if((choice.name!==required&&!draftFirst) || (choice.name==='select_question'&&!keys.includes(choice.key)))throw Error();
     action=choice;
    }catch{local=true;$('mode').textContent='Built-in review';log('Using the built-in checks for the remaining steps')}
   }
   if(action.name==='inspect_documents'){
    const row=log('Reading document pages…');const {read}=await import('./read.js');
    const output=await read(sourceFiles,text=>row.textContent=text);
    inputs=output.inputs;views=output.sources;row.textContent='Read '+views.reduce((n,p)=>n+p.length,0)+' pages from two PDFs';phase='read';
   }else if(action.name==='reconcile_documents'){
    const row=log('Matching claims and checking balances…');
    report=await calculate(inputs?{inputs,answers}:{answers});
    draft=report.letter;report.letter='';
    row.textContent='Checked documents · '+report.checks.length+' comparison checks';phase='checked';
   }else if(action.name==='select_question'){
    selected=report.questions.find(q=>q.key===action.key);
    report.questions=[selected,...report.questions.filter(q=>q!==selected)];
    log('Clarification needed · '+selected.title);phase=phase==='draft_first'?'prepared':'clarified';
   }else if(action.name==='prepare_request'){
    report.letter=draft;
    log(report.letter&&report.amount!=null?'Billing draft ready for review':'No billing draft needed');phase=phase==='checked' && keys.length?'draft_first':'prepared';
   }else{
    log('Review complete');show(report);tracker.scrollIntoView({block:'start'});return;
   }
  }
  throw Error('Review step limit reached.');
 }catch(e){log('Review stopped · '+(/password/i.test(e.message||'')?'This PDF is password-protected. Save an unlocked copy and try again.':/Invalid PDF|InvalidPDF|Missing PDF/i.test(e.message||'')?'This file could not be read as a PDF. Try downloading it again.':(e.message?.length<160?e.message:'Try clearer, unlocked PDFs.')));if(!updating)engine?.terminate()}
 finally{lock(false);for(const b of $('result').querySelectorAll('button'))b.disabled=false}
}
$('review').onclick=()=>runReview(false);
$('example').onclick=()=>runReview(true);
function balanceChart(parent, amounts) {
 const bill = amounts.bill_balance;
 const share = amounts.remaining;
 const gap = amounts.difference;
 const limit = Math.max(Math.abs(bill), share, 1);
 const figure = make('figure', undefined, parent);
 figure.className = 'balance-chart';
 make('figcaption', gap === 0 ? 'No difference found' : 'Difference to ask about', figure);
 make('div', money(gap), figure).className = 'big-number';
 for (const [label, value, name] of [['Bill balance', bill, 'bill'], ['Remaining patient share', share, 'share']]) {
  const caption = make('div', undefined, figure);
  caption.className = 'bar-label';
  make('span', label, caption);
  make('strong', money(value), caption);
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox','0 0 1000 20');
  svg.setAttribute('preserveAspectRatio','none');
  svg.setAttribute('aria-hidden','true');
  svg.classList.add('track',name);
  const rect = document.createElementNS(svg.namespaceURI,'rect');
  rect.setAttribute('width',String(1000 * Math.max(0,value) / limit));
  rect.setAttribute('height','20');
  svg.append(rect);
  figure.append(svg);
 }
}
fetch('example.json').then(response => response.json()).then(example => balanceChart($('sample-chart'), example.reconciliation)).catch(() => {});
function nextStep(root, report) {
 const panel = make('section', undefined, root);
 panel.className = 'next-step';
 make('div', 'Next step', panel).className = 'tag';
 if (report.amount === null && /credit in your favor/.test(report.title)) {
  make('h2', 'Ask billing for your credit', panel);
  make('p', report.next_action, panel);
  return;
 }
 if (report.amount === null) {
  make('h2', report.questions.length ? 'Confirm the missing details' : 'Check your statements', panel);
  const pending = report.checks.some(c => c.status !== 'passed' && /not confirmed a final paid claim/i.test(c.detail));
  const guidance = pending ? 'Ask your insurer when it will issue the final explanation of benefits. Then review the bill again.' : report.questions.length ? 'Answer the questions below using your original documents.' : report.next_action || 'Find a current, complete bill and matching insurance statement, then start a new review.';
  make('p', guidance, panel);
  return;
 }
 if (report.amount === 0) {
  make('h2', 'Keep this review', panel);
  make('p', 'There is no excess balance to query. Keep both statements for your records.', panel);
  if (!report.letter) return;
  make('p', 'If you have a separate question about a service, you can use the draft below.', panel);
 } else {
  make('h2', 'Ask your provider’s billing office', panel);
  make('p', 'Check the figures, then add your name and account number to the draft. Send it through the patient portal listed on your bill, or call the billing number and use it as a script.', panel);
 }
 if (!report.letter) return;
 const draft = make('details', undefined, panel);
 make('summary', sample ? 'View example message' : 'Review billing message', draft);
 const message = make('pre', report.letter, draft);
 if (!sample) {
  const feedback = make('p', '', draft);
  feedback.setAttribute('role', 'status');
  button('Copy message', draft, async () => {
   try { await navigator.clipboard.writeText(message.textContent); feedback.textContent = 'Copied. Paste it into your patient portal and fill in the brackets.'; }
   catch { feedback.textContent = 'Select the message to copy it, or download it below.'; }
  });
  button('Download letter', draft, () => {
   const url = URL.createObjectURL(new Blob([report.letter], {type:'text/plain'}));
   const link = make('a'); link.href = url; link.download = 'billing-inquiry.txt'; link.click();
   setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
 }
 make('small', sample ? 'Sample message for preview.' : 'You decide whether to send it. Clawback sends nothing.', panel);
}
function show(r){
 $('start').hidden=true;const root=$('result');root.hidden=false;root.replaceChildren();
 button('Start a new review',root,()=>location.assign(location.pathname)).className='plain back';
 if(sample)make('div','Sample review',root).className='tag';
 make('h1',r.amount===null?r.title:r.amount===0?(r.reconciliation.bill_balance===r.reconciliation.remaining?'Balances match.':'No excess balance.'):'Your bill review',root);
 make('p',r.summary,root);
 if(r.reconciliation){const visual=make('div',undefined,root);visual.className='review-chart';balanceChart(visual,r.reconciliation)}
 nextStep(root,r);

 if(r.reconciliation){const card=make('div',undefined,root);card.className='paper';make('h2','Balance breakdown',card);for(const [label,key] of [['Your share on the EOB','eob_responsibility'],['Already paid','patient_paid'],['Remaining share','remaining'],['Bill balance','bill_balance'],['Difference','difference']]){const row=make('div',undefined,card);row.className='sum';make('span',label,row);make('span',money(r.reconciliation[key]),row)}}
 const details=(title)=>{const el=make('details',undefined,root);make('summary',title,el);return el};
 if(sample){const sources=make('nav',undefined,root);sources.className='sample-docs';sources.setAttribute('aria-label','Sample documents');for(const [name,kind] of [['Medical bill (PDF)','bill'],['Insurance statement (PDF)','eob']]){const link=make('a',name,sources);link.href='sample/difference_'+kind+'.pdf';link.target='_blank';link.rel='noopener'}}
 if(!sample&&views.length){const d=details('Review original pages');for(const [i,pages] of views.entries()){const doc=r.documents.find(item=>item.id===String(i));const kind={eob:'Insurance statement',bill:'Medical bill',gfe:'Estimate'}[doc?.kind]||'Document';make('h3',kind,d);make('small',files[i].name,d);pages.forEach((src,n)=>{const img=make('img',undefined,d);img.src=src;img.className='source';img.alt='Page '+(n+1);img.loading='lazy'})}}
 if(r.reconciliation){const notes=details('Payments, refunds and due dates');make('p','This review counts '+money(r.reconciliation.patient_paid)+' in recorded payments. If your receipts show another amount, ask billing for an updated ledger before using the draft.',notes);make('p','A difference is a reason to ask billing for an explanation. Refund eligibility and payment deadlines need confirmation from the billing office. Check the due date on your bill.',notes);}
 if(r.questions?.length){const d=make('div',undefined,root);d.className='paper';make('h2','Check your documents',d);
 for(const q of r.questions){make('p',q.title,d);make('small',q.detail,d);
 const apply=async(changes)=>{for(const b of root.querySelectorAll('button'))b.disabled=true;try{Object.assign(answers,changes);await runReview(sample,true)}catch{show(r);make('p','Could not update this review. Start again.',root)}};
 if(q.key==='patient_paid'){const inp=make('input',undefined,d);inp.inputMode='decimal';inp.placeholder='0.00';inp.setAttribute('aria-label','Payment in dollars');button('Confirm payment',d,()=>{const cleaned=inp.value.replace(/[\s$,]/g,'');if(/^\d{1,7}(\.\d{1,2})?$/.test(cleaned))apply({payments_confirmed:true,patient_paid:Math.round(Number(cleaned)*100)});else{inp.setCustomValidity('Enter a dollar amount such as 20.00 or $1,000');inp.reportValidity();inp.setCustomValidity('')}})}
 else for(const c of q.choices){button(c.label,d,(ev)=>{if(q.key==='amounts_reviewed'&&c.value==='false'){for(const b of d.querySelectorAll('button'))b.disabled=true;make('p','Ask your provider or insurer for a sharper copy of the unclear pages (a PDF saved from their portal reads best), then start a new review.',d);button('Start a new review',d,()=>location.assign(location.pathname));return}apply({[q.key]:c.value==='true'?true:c.value==='false'?false:c.value})})}
 }}
 const checks=details('Comparison checks');for(const c of r.checks){make('h3',c.label,checks);make('p',c.detail,checks)}
 button('Print review',root,()=>window.print()).className='plain';root.focus();window.scrollTo(0,0)
}

if(new URLSearchParams(location.search).get('view')==='sample'){
 fetch('example.json').then(response=>{if(!response.ok)throw Error();return response.json()}).then(report=>{
  sample=true;tracker.hidden=true;show(report);
 }).catch(()=>status('The sample could not load. Try Run sample review.'));
}
