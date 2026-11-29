// TicketTreat pilot monitor: no credentials, session tokens or personal data in logs.
// Railway Function (Bun); public smoke checks and private-network auth regression.
type ProbeResult={name:string;ok:boolean;status:number|null;attempts:number;latencyMs:number;reason:string};
type ProbeSpec={name:string;url:string;expectedStatus?:number};

const services:ProbeSpec[]=[
  {name:"Frontend",url:"https://tickettreat.eu/"},
  // Confirms the browser-facing gateway can reach FastAPI over Railway's
  // private network; direct public API exposure is not necessary.
  {name:"Frontend API gateway",url:"https://tickettreat.eu/api/gateway/demo/events"},
  {name:"TicketTreat API",url:"http://demo-api.railway.internal:8080/demo/health/ready"},
  // The legacy /users collection MUST remain inaccessible without credentials.
  // Treat an accidental 200/redirect as a production security incident.
  {name:"Legacy API anonymous access",url:"http://demo-api.railway.internal:8080/users",expectedStatus:401},
  {name:"Backend",url:"http://backend.railway.internal:8080/"},
  {name:"Telegram Bot webhook",url:"https://bot-production-38a9.up.railway.app/health"},
  {name:"Email forwarding",url:"https://tickettreat-email-forwarding-production.up.railway.app/health"},
  {name:"Incident receiver",url:"https://production-incident-alerts-production.up.railway.app/health"}
];
const timeoutMs=8000;
const maxAttempts=3;

function safeError(error:unknown):string {
  if(error instanceof Error){
    if(error.name==="TimeoutError"||error.name==="AbortError")return "timeout";
    if(error.name==="TypeError")return "network_error";
  }
  return "request_error";
}

async function probe(s:ProbeSpec):Promise<ProbeResult>{
  let status:number|null=null;
  let reason="unknown";
  let latencyMs=0;
  let lastAttempt=0;
  for(let attempt=1;attempt<=maxAttempts;attempt++){
    lastAttempt=attempt;
    const started=performance.now();
    try{
      const response=await fetch(s.url,{
        method:"GET",headers:{"cache-control":"no-cache"},
        signal:AbortSignal.timeout(timeoutMs),redirect:"manual"
      });
      latencyMs=Math.round(performance.now()-started);
      status=response.status;
      const expected=s.expectedStatus;
      if(expected===undefined?response.ok:status===expected){
        return {name:s.name,ok:true,status,attempts:attempt,latencyMs,reason:attempt===1?"ok":"recovered"};
      }
      reason=expected===undefined?"http_"+status:"expected_"+expected+"_got_"+status;
      if(status>=400&&status<500&&status!==408&&status!==429)break;
    }catch(error){
      latencyMs=Math.round(performance.now()-started);
      status=null;
      reason=safeError(error);
    }
    if(attempt<maxAttempts)await Bun.sleep(800*attempt);
  }
  return {name:s.name,ok:false,status,attempts:lastAttempt,latencyMs,reason};
}

if(Bun.env.HEALTH_MONITOR_ENABLED!=="true"){
  console.log(JSON.stringify({event:"health_monitor_disabled"}));
}else{
  const checks=await Promise.all(services.map(probe));
  for(const result of checks){
    // Logs deliberately contain neither URLs nor request bodies or headers.
    console.log(JSON.stringify({event:"health_probe",...result}));
  }
  const failed=checks.filter(check=>!check.ok);
  if(failed.length){
    console.error(JSON.stringify({event:"health_monitor_failed",failed:failed.map(x=>({name:x.name,status:x.status,reason:x.reason,attempts:x.attempts}))}));
    throw new Error("TicketTreat health monitor: "+failed.length+" of "+checks.length+" probes failed");
  }
  console.log(JSON.stringify({event:"health_monitor_ok",total:checks.length,recovered:checks.filter(x=>x.attempts>1).length}));
}
