'use strict';
// Optional test dependency: install jsdom@26.1.0, then run node tests/ui_dom.cjs.
const {JSDOM}=require('jsdom');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const readline=require('node:readline');
const {setTimeout:delay}=require('node:timers/promises');

async function until(check,label){
  for(let i=0;i<150;i++){
    if(check())return;
    await delay(20);
  }
  throw Error('UI timeout: '+label);
}
async function test(){
  const p=spawn(process.env.RADAR_TEST_PYTHON||'python',['-m','tests.serve_fixture'],{stdio:['ignore','pipe','inherit']});
  let doc;
  try{
    const base=await new Promise((resolve,reject)=>{
      p.on('error',reject);p.on('exit',n=>reject(Error('fixture server exited: '+n)));
      const lines=readline.createInterface({input:p.stdout});lines.once('line',line=>{lines.close();resolve(line);});
    });
    const source=await(await fetch(base)).text();
    const javascript=await(await fetch(base+'/app.js')).text();
    doc=new JSDOM(source,{url:base,runScripts:'outside-only'});
    const w=doc.window;
    w.fetch=(path,opts)=>fetch(new URL(path,base),opts);
    const $=id=>w.document.getElementById(id);
    w.eval(javascript);
    await until(()=>$('matches').textContent==='0','initial state');
    $('scan').click();
    await until(()=>$('fresh').textContent==='1'&&!$('scan').disabled,'first scan');
    assert.match($('top').textContent,/Launch: open model/);
    assert.equal($('top').querySelector('a').href,'https://example.org/demo');
    $('scan').click();
    await until(()=>$('fresh').textContent==='0'&&!$('scan').disabled,'dedupe');
    $('exclude').value='launch';
    $('sources').value='UI 测试源 | https://example.org/good\n离线源 | https://example.org/bad';
    $('config').dispatchEvent(new w.Event('submit',{cancelable:true,bubbles:true}));
    await until(()=>$('notice').textContent.includes('已保存'),'config saved');
    assert.equal($('matches').textContent,'0');
    $('scan').click();
    await until(()=>$('source-status').textContent.includes('扫描失败')&&!$('scan').disabled,'source failure');
    assert.match($('top').textContent,/没有符合条件/);
    console.log('DOM integration PASS: initial load, scan, link, repeat scan, save filters, source failure');
  }finally{
    if(doc)doc.window.close();
    p.kill();
  }
}
test().catch(e=>{console.error(e);process.exitCode=1;});
