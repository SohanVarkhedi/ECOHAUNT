/* net.js: the ONLY place the frontend talks to the backend. Owner: Frontend.
   Real mode: same-origin HTTP + WebSocket. Mock mode (?mock=1): reads /contracts-fixtures via the
   backend static mount OR, with no backend running, from ../contracts/fixtures when opened via a local server.
   Shapes: contracts/CONTRACTS.md. */
(function(){
  const MOCK=new URLSearchParams(location.search).has('mock');
  const FIX={'/api/zones':'zones.json','/api/levels':'levels.json','/api/readings':'readings_lab_energy.json','/api/anomalies':'anomalies.json',
    '/api/recommendations':'recommendations.json','/api/assumptions':'assumptions.json','/api/summary':'summary.json',
    '/api/analytics/scorecard':'scorecard.json','/api/analytics/montecarlo':'montecarlo.json','/api/analytics/rl':'rl.json',
    '/api/leaderboard':'leaderboard.json','/api/join':'join.json'};
  const fixBase=location.pathname.includes('/frontend/')?'../contracts/fixtures/':'/fixtures/';
  async function fix(name){const r=await fetch(fixBase+name);if(!r.ok)throw new Error('fixture '+name);return r.json()}
  async function get(path){
    if(MOCK){const base=path.split('?')[0];const f=FIX[base]||(base.startsWith('/api/ghost/')?'ghost_level5_seed42.json':null);if(!f)throw new Error('no fixture for '+path);return fix(f)}
    const r=await fetch(path);if(!r.ok)throw new Error(path+' '+r.status);return r.json();
  }
  async function post(path,body){
    if(MOCK&&path==='/api/sessions')return fix('session_created.json');
    const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();
  }
  function emitter(){const h={};return{on:(t,f)=>((h[t]=h[t]||[]).push(f)),emit:(t,m)=>(h[t]||[]).forEach(f=>f(m)),h}}
  /* startSession({level_id|seed, mode, player}) -> {night, on(type,fn), act(device_id, action), speed(s), pause(), resume()} */
  async function startSession(opts){
    const created=await post('/api/sessions',opts);const em=emitter();
    const api={night:created.night,session_id:created.session_id,on:em.on};
    if(MOCK){
      const [tick,alert,outcome,report]=await Promise.all(['ws_tick.json','ws_alert.json','ws_outcome.json','ws_report.json'].map(fix));
      let step=0,paused=false,sec=2;const clock=s=>{const m=(18*60+s*15)%1440;return String(m/60|0).padStart(2,'0')+':'+String(m%60).padStart(2,'0')};
      const loop=()=>{if(!paused){em.emit('tick',{...tick,clock:clock(step),step});if(step===8&&opts.mode!=='rookie')em.emit('alert',{...alert,clock:clock(step)});
        if(step>=48){em.emit('report',report);return}step++}setTimeout(loop,sec*1000)};setTimeout(loop,300);
      api.act=(device_id,action)=>em.emit('outcome',{...outcome,device_id,action,clock:clock(step)});
      api.speed=s=>{sec=s};api.pause=()=>{paused=true};api.resume=()=>{paused=false};return api;
    }
    const ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws/session/'+created.session_id);
    ws.onmessage=e=>{const m=JSON.parse(e.data);em.emit(m.type,m)};
    const send=m=>ws.readyState===1?ws.send(JSON.stringify(m)):ws.addEventListener('open',()=>ws.send(JSON.stringify(m)),{once:true});
    api.act=(device_id,action)=>send({type:'action',device_id,action});
    api.speed=s=>send({type:'speed',seconds_per_step:s});api.pause=()=>send({type:'pause'});api.resume=()=>send({type:'resume'});
    return api;
  }
  /* console feed: onConsole(fn) receives {type:'feed'|'zone_update', ...} */
  function onConsole(fn){
    if(MOCK){fix('ws_feed.json').then(m=>setInterval(()=>fn({...m}),8000));return}
    const ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws/console');ws.onmessage=e=>fn(JSON.parse(e.data));
  }
  window.Net={MOCK,get,post,startSession,onConsole};
})();
