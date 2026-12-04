const defaultOrigins = ['https://clawback-bill-review.bsmilen.chatgpt.site'];
const questions = ['same_claim','final_eob','network','amounts_reviewed','patient_paid'];
const descriptions = {
 inspect_documents:'Read the visible pages of the bill and insurer statement.',
 reconcile_documents:'Match claims, check completeness and calculate any supported difference.',
 select_question:'Choose the most important unresolved clarification for the user.',
 prepare_request:'Prepare the available inquiry for user review, or record that none is needed.',
 finish_review:'Present the completed review and any unresolved question.'
};
const budget = {minute:0,count:0};
const clients = new Map();
// Durable counters: an Upstash/Vercel-KV style REST store when configured (shared across instances);
// otherwise the in-memory fallback above (per instance only). A configured store that fails closes the route.
async function durable(env,keys){
 const url=env.UPSTASH_REDIS_REST_URL||env.KV_REST_API_URL,token=env.UPSTASH_REDIS_REST_TOKEN||env.KV_REST_API_TOKEN;
 if(!url||!token)return null;
 const body=keys.flatMap(([k,ttl])=>[['INCR',k],['EXPIRE',k,String(ttl)]]);
 const r=await fetch(url.replace(/\/$/,'')+'/pipeline',{method:'POST',signal:AbortSignal.timeout(2000),headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(body)});
 if(!r.ok)throw Error('store');
 const out=await r.json();
 return keys.map((_,i)=>Number(out[i*2].result));
}
function allow(id,minute){
 if(clients.size>5000)clients.clear();
 const c=clients.get(id);
 if(!c||c.minute!==minute){clients.set(id,{minute,count:1});return true}
 return ++c.count<=20;
}
export default {
 async fetch(request,env){
  const origins=(env.CLAWBACK_ORIGINS?env.CLAWBACK_ORIGINS.split(',').map(x=>x.trim()).filter(Boolean):defaultOrigins);
  const origin=request.headers.get('Origin');
  const headers={'Access-Control-Allow-Origin':origins.includes(origin)?origin:origins[0],Vary:'Origin','Cache-Control':'no-store'};
  const url=new URL(request.url);
  if(!['/step','/api/step'].includes(url.pathname) || request.method!=='POST' || !origins.includes(origin)) return new Response(null,{status:404,headers});
  const raw=await request.text();
  if(raw.length>512)return new Response(null,{status:400,headers});
  let state;
  try{state=JSON.parse(raw)}catch{return new Response(null,{status:400,headers})}
  const phases={start:['inspect_documents'],read:['reconcile_documents'],checked:['prepare_request'],clarified:['prepare_request'],draft_first:['select_question'],prepared:['finish_review']};
  if(!state || !Object.hasOwn(phases,state.phase)||!Array.isArray(state.questions)||state.questions.length>5||!state.questions.every(k=>questions.includes(k))||!['unknown','ready','blocked','needs_review','incomplete'].includes(state.status))return new Response(null,{status:400,headers});
  const choices=state.phase==='checked'&&state.questions.length?['select_question','prepare_request']:phases[state.phase];
  const minute=Math.floor(Date.now()/60000);
  if(minute!==budget.minute){budget.minute=minute;budget.count=0}
  const who=request.headers.get('CF-Connecting-IP')||request.headers.get('X-Forwarded-For')||'anon';
  const dailyCap=Number(env.CLAWBACK_DAILY_CAP)||20000;
  try{
   const counts=await durable(env,[['cb:c:'+who+':'+minute,90],['cb:g:'+minute,90],['cb:d:'+new Date().toISOString().slice(0,10),90000]]);
   if(counts){if(counts[0]>20||counts[1]>300||counts[2]>dailyCap)return new Response(null,{status:429,headers})}
   else if(!allow(who,minute)||++budget.count>300)return new Response(null,{status:429,headers});
  }catch{return new Response(null,{status:503,headers})}
  const tools=choices.map(name=>({type:'function',function:{name,description:descriptions[name],strict:true,parameters:{type:'object',properties:name==='select_question'?{key:{type:'string',enum:state.questions}}:{},required:name==='select_question'?['key']:[],additionalProperties:false}}}));
  try{
   const response=await fetch('https://api.openai.com/v1/chat/completions',{method:'POST',signal:AbortSignal.timeout(10000),headers:{Authorization:'Bearer '+env.OPENAI_API_KEY,'Content-Type':'application/json'},body:JSON.stringify({model:env.CLAWBACK_AGENT_MODEL,messages:[{role:'system',content:'Direct this medical billing review using tool calls. Respect the workflow prerequisites. When several clarification questions are available prioritize claim identity, then eligibility, then amounts. All financial decisions are made by the reconciliation tool.'},{role:'user',content:JSON.stringify({phase:state.phase,status:state.status,questions:state.questions})}],tools,tool_choice:'required',parallel_tool_calls:false,max_completion_tokens:120})});
   if(!response.ok)throw Error();
   const call=(await response.json()).choices[0].message.tool_calls[0].function;
   const args=JSON.parse(call.arguments);
   if(!choices.includes(call.name)||(call.name==='select_question'&&!state.questions.includes(args.key)))throw Error();
   return Response.json({name:call.name,key:call.name==='select_question'?args.key:null},{headers});
  }catch{return Response.json({error:'Model unavailable'},{status:503,headers})}
 }
};
