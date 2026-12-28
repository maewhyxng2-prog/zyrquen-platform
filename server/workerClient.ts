export interface WorkerConfig { baseUrl: URL; token: string }
export interface WorkerHealth {
 configured: boolean;
 connected: boolean;
 isolationVerified: boolean;
 resourceLimits: { cpu: boolean; memory: boolean; pids: boolean; disk: boolean; network: boolean; readOnlyRootFs: boolean };
 runtime: string | null;
 state: 'NOT_CONFIGURED' | 'NOT_CONNECTED' | 'CONNECTED' | 'LIMITS_INCOMPLETE';
 blockers: string[];
}

export function readWorkerConfig(env:NodeJS.ProcessEnv=process.env):WorkerConfig|null {
 const raw=env.ZYRQUEN_WORKER_BASE_URL?.trim(), token=env.ZYRQUEN_WORKER_TOKEN?.trim();
 if(!raw||!token||token.length<32) return null;
 try {
  const baseUrl=new URL(raw);
  if(baseUrl.protocol!=='https:' && !(env.NODE_ENV!=='production'&&baseUrl.hostname==='localhost')) return null;
  if(baseUrl.username||baseUrl.password||baseUrl.search||baseUrl.hash) return null;
  return {baseUrl,token};
 } catch { return null; }
}

const emptyLimits={cpu:false,memory:false,pids:false,disk:false,network:false,readOnlyRootFs:false};
export async function workerHealth(env:NodeJS.ProcessEnv=process.env, fetcher:typeof fetch=fetch):Promise<WorkerHealth> {
 const config=readWorkerConfig(env);
 if(!config) return {configured:false,connected:false,isolationVerified:false,resourceLimits:emptyLimits,runtime:null,state:'NOT_CONFIGURED',blockers:['WORKER_NOT_CONFIGURED']};
 try {
  const url=new URL('/health',config.baseUrl);
  const response=await fetcher(url,{method:'GET',headers:{authorization:`Bearer ${config.token}`,'accept':'application/json'},redirect:'error',signal:AbortSignal.timeout(2500)});
  if(!response.ok || !response.headers.get('content-type')?.toLowerCase().includes('application/json')) throw new Error('WORKER_HEALTH_UNAVAILABLE');
  const raw=await response.text();
  if(raw.length>16384) throw new Error('WORKER_HEALTH_TOO_LARGE');
  const body=JSON.parse(raw) as Record<string,unknown>;
  const limits=body.resourceLimits && typeof body.resourceLimits==='object' ? body.resourceLimits as Record<string,unknown> : {};
  const resourceLimits={cpu:limits.cpu===true,memory:limits.memory===true,pids:limits.pids===true,disk:limits.disk===true,network:limits.network===true,readOnlyRootFs:limits.readOnlyRootFs===true};
  const runtime=typeof body.runtime==='string'?body.runtime:null;
  const isolationVerified=body.state==='READY' && (runtime==='runsc'||runtime==='kata') && Object.values(resourceLimits).every(Boolean);
  const blockers=Object.entries(resourceLimits).filter(([,value])=>!value).map(([key])=>`WORKER_${key.toUpperCase()}_LIMIT_NOT_VERIFIED`);
  if(body.state!=='READY') blockers.push('WORKER_NOT_READY');
  if(!isolationVerified && (!runtime || (runtime!=='runsc'&&runtime!=='kata'))) blockers.push('WORKER_HARDENED_RUNTIME_NOT_VERIFIED');
  return {configured:true,connected:true,isolationVerified,resourceLimits,runtime,state:isolationVerified?'CONNECTED':'LIMITS_INCOMPLETE',blockers};
 } catch {
  return {configured:true,connected:false,isolationVerified:false,resourceLimits:emptyLimits,runtime:null,state:'NOT_CONNECTED',blockers:['WORKER_HEALTH_UNAVAILABLE']};
 }
}
