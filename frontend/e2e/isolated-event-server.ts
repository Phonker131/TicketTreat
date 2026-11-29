import {spawn,type ChildProcess} from "node:child_process";
import {copyFileSync,cpSync,mkdtempSync,rmSync,symlinkSync} from "node:fs";
import {createServer,type Server} from "node:http";
import {once} from "node:events";
import {tmpdir} from "node:os";
import {join,resolve} from "node:path";

async function freePort():Promise<number>{
  const probe=createServer();
  probe.listen(0,"127.0.0.1");
  await once(probe,"listening");
  const address=probe.address();
  if(!address || typeof address==="string")throw new Error("Unable to reserve test port");
  const port=address.port;
  probe.close();
  await once(probe,"close");
  return port;
}

/**
 * Keep SSR test fixtures isolated from CI's real FastAPI server on port 8000.
 * Browser request routing cannot mock a Next.js server-side event fetch.
 */
export async function isolatedEventServer(event:{id:number}):Promise<{origin:string;close:()=>Promise<void>}>{
  const api:Server=createServer((req,res)=>{
    res.setHeader("Content-Type","application/json");
    res.end(JSON.stringify(req.url===`/events/${event.id}`?event:[]));
  });
  api.listen(0,"127.0.0.1");
  await once(api,"listening");
  const address=api.address();
  if(!address || typeof address==="string")throw new Error("Mock API failed to bind");
  const port=await freePort();
  const origin=`http://127.0.0.1:${port}`;
  // Chromium CI already runs one Next dev server, without a production build.
  // Copy only the lightweight app source into an OS-owned temporary directory;
  // a second dev server must not share .next/dev/lock or rewrite the primary
  // app's tsconfig/next-env while browser tests are still running.
  const testRoot=mkdtempSync(join(tmpdir(),"tickettreat-event-ssr-"));
  for(const dir of ["app","components","lib","public"]){
    cpSync(resolve(dir),join(testRoot,dir),{recursive:true});
  }
  for(const file of ["next.config.mjs","package.json","tsconfig.json","next-env.d.ts"]){
    copyFileSync(resolve(file),join(testRoot,file));
  }
  symlinkSync(resolve("node_modules"),join(testRoot,"node_modules"),"dir");
  const next:ChildProcess=spawn(process.execPath,[resolve("node_modules/next/dist/bin/next"),"dev","-H","127.0.0.1","-p",String(port)],{
    cwd:testRoot,env:{...process.env,BACKEND_API_URL:`http://127.0.0.1:${address.port}`},stdio:["ignore","ignore","pipe"],
  });
  let diagnostics="";
  next.stderr?.on("data",(chunk:Buffer)=>{diagnostics=(diagnostics+chunk.toString()).slice(-3000);});
  try{
    let ready=false;
    for(let attempt=0;attempt<140;attempt++){
      if(next.exitCode!==null)throw new Error(`Isolated Next server stopped (${next.exitCode}): ${diagnostics}`);
      try{
        const response=await fetch(`${origin}/events/${event.id}`,{signal:AbortSignal.timeout(2000)});
        if(response.ok){ready=true;break;}
      }catch{/* Still starting. */}
      await new Promise<void>(done=>setTimeout(done,250));
    }
    if(!ready)throw new Error(`Isolated Next server did not start: ${diagnostics}`);
  }catch(error){
    next.kill("SIGTERM");
    api.closeAllConnections();api.close();
    rmSync(testRoot,{recursive:true,force:true});
    throw error;
  }
  return {origin,close:async()=>{
    next.kill("SIGTERM");
    if(next.exitCode===null)await Promise.race([once(next,"exit"),new Promise<void>(done=>setTimeout(done,5000))]);
    api.closeAllConnections();
    await new Promise<void>(done=>api.close(()=>done()));
    rmSync(testRoot,{recursive:true,force:true});
  }};
}
