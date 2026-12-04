// Vercel serverless port of agent-server/dist/server/index.js.
// The browser calls this same-origin at /api/step. Set OPENAI_API_KEY in Vercel.
// A Parley key (sk-parley-...) routes to MIT's Parley gateway automatically.
import { client, limiter, sameOrigin, TOKEN_TTL_MS, verify } from './_auth.js';
const questions = ['same_claim','final_eob','network','amounts_reviewed','patient_paid','typed_confirmed'];
const descriptions = {
 inspect_documents:'Read the visible pages of the bill and insurer statement.',
 reconcile_documents:'Match claims, check completeness and calculate any supported difference.',
 select_question:'Choose the most important unresolved clarification for the user.',
 prepare_request:'Prepare the available inquiry for user review, or record that none is needed.',
 finish_review:'Present the completed review and any unresolved question.'
};
const budget = {minute:0,count:0};
const clients = new Map();
function allow(id,minute){
 if(clients.size>5000)clients.clear();
 const c=clients.get(id);
 if(!c||c.minute!==minute){clients.set(id,{minute,count:1});return true}
 return ++c.count<=20;
}

// A review makes about six step calls; a token allows 40 over its life. 3000 calls per day per instance.
const perToken = limiter(40, TOKEN_TTL_MS), daily = limiter(3000, 24 * 60 * 60 * 1000);

export async function POST(request){
 const headers={'Cache-Control':'no-store'};
 // The Origin header is required (a missing one was accepted before), and so is a token from /api/session.
 if(!sameOrigin(request)) return new Response(null,{status:403,headers});
 if(!process.env.OPENAI_API_KEY) return Response.json({error:'Model unavailable'},{status:503,headers});
 const session=await verify(request);
 if(!session) return new Response(null,{status:403,headers});
 const raw=await request.text();
 if(raw.length>512)return new Response(null,{status:400,headers});
 let state;
 try{state=JSON.parse(raw)}catch{return new Response(null,{status:400,headers})}
 const phases={start:['inspect_documents'],read:['reconcile_documents'],checked:['prepare_request'],clarified:['prepare_request'],draft_first:['select_question'],prepared:['finish_review']};
 if(!state || !Object.hasOwn(phases,state.phase)||!Array.isArray(state.questions)||state.questions.length>6||!state.questions.every(k=>questions.includes(k))||!['unknown','ready','blocked','needs_review','incomplete'].includes(state.status))return new Response(null,{status:400,headers});
 const choices=state.phase==='checked'&&state.questions.length?['select_question','prepare_request']:phases[state.phase];
 const minute=Math.floor(Date.now()/60000);
 if(minute!==budget.minute){budget.minute=minute;budget.count=0}
 if(!allow(client(request),minute)||++budget.count>300||!perToken(session)||!daily('all'))return new Response(null,{status:429,headers});
 const tools=choices.map(name=>({type:'function',function:{name,description:descriptions[name],strict:true,parameters:{type:'object',properties:name==='select_question'?{key:{type:'string',enum:state.questions}}:{},required:name==='select_question'?['key']:[],additionalProperties:false}}}));
 try{
  const key=process.env.OPENAI_API_KEY;
  const parley=key.startsWith('sk-parley');
  const base=process.env.OPENAI_BASE_URL||(parley?'https://parley.api.mit.edu/v1':'https://api.openai.com/v1');
  const model=process.env.CLAWBACK_AGENT_MODEL||(parley?'gpt-5.4-mini':'gpt-4.1-mini');
  const response=await fetch(base+'/chat/completions',{method:'POST',signal:AbortSignal.timeout(10000),headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:JSON.stringify({model,messages:[{role:'system',content:'Direct this medical billing review using tool calls. Respect the workflow prerequisites. When several clarification questions are available prioritize claim identity, then eligibility, then amounts. All financial decisions are made by the reconciliation tool.'},{role:'user',content:JSON.stringify({phase:state.phase,status:state.status,questions:state.questions})}],tools,tool_choice:'required',parallel_tool_calls:false,max_completion_tokens:120})});
  if(!response.ok)throw Error();
  const call=(await response.json()).choices[0].message.tool_calls[0].function;
  const args=JSON.parse(call.arguments);
  if(!choices.includes(call.name)||(call.name==='select_question'&&!state.questions.includes(args.key)))throw Error();
  return Response.json({name:call.name,key:call.name==='select_question'?args.key:null},{headers});
 }catch{return Response.json({error:'Model unavailable'},{status:503,headers})}
}
