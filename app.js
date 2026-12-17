'use strict';
const $ = id => document.getElementById(id);
const dt = new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
const date = n => dt.format(n*1000);
let working=false, initialized=false;
function message(s, error=false){ $('notice').textContent=s; $('notice').dataset.error=String(error); }
async function api(path,body){
  const options=body===undefined ? {cache:'no-store'} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};
  const res=await fetch(path,options);
  const x=await res.json();
  if(!res.ok)throw Error(x.error||'请求失败');
  return x;
}
function row(i, summary){
  const li=document.createElement('li');
  const a=document.createElement('a');a.href=i.link;a.target='_blank';a.rel='noopener noreferrer';a.textContent=i.title;li.append(a);
  const small=document.createElement('p');
  small.textContent=i.sources.join(' / ')+' · '+date(i.published)+' 北京时间'+(i.matches.length?' · '+i.matches.join('、'):'');li.append(small);
  if(summary&&i.summary){const p=document.createElement('p');p.textContent=i.summary.slice(0,170)+(i.summary.length>170?'…':'');li.append(p);}
  return li;
}
function render(d, fill=false){
  if(fill||!initialized){
    const c=d.config;
    $('sources').value=c.sources.map(s=>s.name+' | '+s.url).join('\n');
    for(const k of ['include','exclude','priority','minutes'])$(''+k).value=c[k];
    initialized=true;
  }
  $('version').textContent='v'+d.version;
  const ok=d.sources.filter(s=>s.status==='ok').length;
  $('matches').textContent=d.matches;
  $('fresh').textContent=d.last_scan?.new_recent??'—';
  $('feeds').textContent=ok+'/'+d.sources.length;
  $('allcount').textContent='('+d.matches+')';
  const list=$('source-status'); list.replaceChildren();
  for(const s of d.sources){
    const li=document.createElement('li');
    li.textContent=s.name+' · '+(s.status==='ok'?'正常｜24 小时 '+s.recent+' 条，缺日期 '+s.unknown_date+' 条':s.status==='error'?'扫描失败｜'+s.error:'尚未扫描')
      +(s.at?' · '+date(s.at)+' 北京时间':'');
    list.append(li);
  }
  const top=$('top');top.replaceChildren(...d.items.slice(0,3).map(i=>row(i,true)));
  if (!d.items.length) {
    const li=document.createElement('li');li.className='empty';
    li.textContent=d.last_scan?(ok?'最近 24 小时没有符合条件的文章。':'本轮未读到可用来源。请查看订阅源状态后重试。'):'点「立即扫描」，或等待首次后台扫描。';
    top.append(li);
  }
  const items=d.latest;
  $('all').replaceChildren(...items.map(i=>row(i,false)));
  if(!d.last_scan) message('等待首次扫描。');
  else if(ok<d.sources.length) message('有来源尚未成功。本页可能包含之前的有效结果。',true);
  else message('最近扫描：'+date(d.last_scan.at)+'（北京时间）');
}
async function refresh(){if(!working){try {render(await api('/api/state'));} catch(e){message(e.message,true);}}}
$('scan').addEventListener('click',async()=>{ if(working)return;working=true;$('scan').disabled=true;
  message('正在扫描，遇到网络超时会显示来源错误…');
  try{render(await api('/api/scan',{}));}catch(e){message(e.message,true);}
  finally{working=false;$('scan').disabled=false;}
});
$('config').addEventListener('submit',async ev=>{
  ev.preventDefault();if(working)return;working=true;
  try{
    const sources=$('sources').value.split('\n').map(s=>s.trim()).filter(Boolean).map(s=>{
      const i=s.indexOf('|');if(i<1)throw Error('每行请使用「名称 | HTTPS 地址」');
      return {name:s.slice(0,i).trim(),url:s.slice(i+1).trim()};
    });
    await api('/api/config',{sources,include:$('include').value,exclude:$('exclude').value,priority:$('priority').value,minutes:Number($('minutes').value)});
    render(await api('/api/state'),true); message('已保存。添加了新订阅的话，点「立即扫描」。');
  }catch(e){message(e.message,true);}finally{working=false;}
});
refresh();setInterval(refresh,20000);
