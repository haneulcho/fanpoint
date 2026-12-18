const el = id => document.getElementById(id);
const base = 'http://127.0.0.1:8765';
async function request(path, data) {
  let response;
  try {
    response = await fetch(base + path, {
      method: data ? 'POST' : 'GET',
      headers: data ? {'Content-Type':'application/json'} : {},
      body: data ? JSON.stringify(data) : undefined,
      signal: AbortSignal.timeout(100000)
    });
  } catch (err) {
    throw new Error(err.name === 'TimeoutError' ? '응답 시간이 길어졌습니다. 다시 시도하세요.' :
      '분석 서버를 열어 주세요. 터미널에서 python -m backend.server 를 실행합니다.');
  }
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : '입력 형식을 확인해 주세요.');
  return result;
}
function status(text, error=false) {
  el('status').textContent = text;
  el('status').classList.toggle('error',error);
}

import {activeVideo} from './read.js';

async function showMode(){
  try {
    const info=await request('/health');
    if(info.live){
      el('source').value='';
      el('source').replaceChildren(new Option('현재 YouTube 영상',''));
      el('engine').textContent='OpenAI';
      document.querySelector('#empty .note').textContent='계정명과 프로필은 가져오지 않아요. 분석할 때 댓글 본문을 OpenAI로 보냅니다.';
      status(info.ai?'실시간 분석 전용 · '+info.model:'서버에서 API 키를 설정해 주세요.', !info.ai);
    }
  } catch(err) {status(err.message,true);}
}
showMode();

const colors = {긍정:'#314d60',부정:'#ba0a3c',중립:'#9aabb3',복합:'#a07842'};
const stamp = n => String(Math.floor(n/60)).padStart(2,'0') + ':' + String(n%60).padStart(2,'0');
let session, mode, videoId, source;
let busy=false;
function node(tag,text,cls) {
  const item=document.createElement(tag);
  if (text !== undefined) item.textContent=text;
  if (cls) item.className=cls;
  return item;
}
function evidence(rows) {
  const box=node('details');
  box.append(node('summary',(mode?.live?'한국어 요약 ':'댓글 ')+rows.length+'개 보기'));
  for (const r of rows) {
    const quote=node('blockquote', mode?.live ? (r.meaning||'해석 없음') : r.text);
    quote.append(node('br'),node('small',r.sentiment+' · '+r.topic+(!mode?.live && r.meaning?' — '+r.meaning:'')));
    box.append(quote);
  }
  return box;
}
async function seek(seconds) {
  try {
    if(source) {
      await chrome.tabs.create({url:'https://www.youtube.com/watch?v='+videoId+'&t='+seconds+'s'});
    } else {
      const result=await activeVideo(videoId,seconds);
      if (result.error) throw new Error(result.error);
      status(stamp(seconds)+'부터 다시 보세요.');
    }
  } catch(err) {status(err.message,true);}
}
function render(data) {
  records=data.rows;
  session=data.session;
  videoId=data.id;
  el('engine').textContent=data.model?'OpenAI · '+data.model:data.engine;
  el('song').textContent=data.title;
  el('meta').textContent=(source?'예시 댓글 · ':'현재 탭 · ')+data.received+'개 중 외국어 '+data.total+'개 분석';
  for (const key of ['bars','key','moments','topics','answer']) el(key).replaceChildren();
  for(const [label,value] of Object.entries(data.counts)){
    const pct=value/data.total*100;
    const bar=node('span');
    bar.style.width=pct+'%';
    bar.style.background=colors[label];
    el('bars').append(bar);
    const item=node('span',label+' '+Number(pct.toFixed(1))+'%');
    item.title=value+'개';
    const swatch=node('b');
    swatch.style.background=colors[label];
    item.prepend(swatch);
    el('key').append(item);
  }
  for(const m of data.moments) {
    const row=node('div',undefined,'chapter');
    const jump=node('button',stamp(m.time),'time');
    jump.setAttribute('aria-label',stamp(m.time)+' 영상으로 이동');
    jump.onclick=()=>seek(m.time);
    const info=node('div');
    info.append(node('h3',m.topic+' · '+m.count+'개'),
      node('p',Object.entries(m.counts).filter(([,v])=>v).map(([k,v])=>k+' '+v).join('   ')),
      evidence(data.rows.filter(r=>m.refs.includes(r.index))));
    row.append(jump,info);
    el('moments').append(row);
  }
  if(!data.moments.length) el('moments').append(node('p','시간을 적은 댓글이 없습니다.','note'));
  for(const [topic,count] of data.topics) {
    const row=node('div',undefined,'topic');
    const track=node('div',undefined,'track');
    const line=node('i');
    line.style.width=(100*count/data.topics[0][1])+'%';
    track.append(line);
    row.append(node('span',topic),track,node('span',count+'개'));
    el('topics').append(row);
  }
  if(!data.topics.length) el('topics').append(node('p','분류된 주제가 없습니다.','note'));
  el('topics').append(evidence(data.rows));
  el('empty').hidden=true;
  el('report').hidden=false;
  status(source?'직접 만든 예제로 분석했습니다. 시간 선택 시 원본 영상이 열립니다.':data.model?'YouTube 댓글 분석 완료 · '+data.elapsed.toFixed(1)+'초':'현재 불러온 댓글만 반영했습니다.');
}
function reset() {
  records=[];
  if(session) request('/clear',{session}).catch(()=>status('서버에서 삭제를 확인하지 못했습니다.',true));
  session=null;
  el('report').hidden=true;
  el('empty').hidden=false;
  el('question').value='';
  for (const key of ['moments','topics','answer']) el(key).replaceChildren();
  status('');
}
el('reset').onclick=reset;
el('source').onchange=reset;
el('analyze').onclick=async()=>{
  if(busy) return;
  busy=true;
  reset();
  el('source').disabled=el('analyze').disabled=true;
  source=el('source').value;
  try {
    mode=await request('/health');
    if(!source && !mode.ai) throw new Error('실제 댓글은 OpenAI 전용입니다. Start-FanPoint.command를 실행하세요.');
    if(mode.ai && !window.confirm('연락처와 계정 표시를 걸러 낸 댓글 본문 및 후속 질문을 OpenAI로 보냅니다. 개인정보와 이용 권한을 확인하셨나요?')) return;
    const payload=source ? {sample:source} : await activeVideo();
    await submitVideo(payload);
  } catch(err) {status(err.message,true);}
  finally {busy=false; el('source').disabled=el('analyze').disabled=false;}
};

// 현재 영상과 녹화 도구가 같은 요청, 검증, 화면 표시 경로를 사용한다.
export async function submitVideo(payload) {
    if (!mode?.ai && !source) {
      mode=await request('/health');
      if(!mode.ai||!mode.live||payload.sample) throw new Error('실시간 서버를 확인하세요.');
    }
    if(payload.error) throw new Error(payload.error);
    if(!source && !payload.comments.length) throw new Error('불러온 댓글이 없습니다. 댓글 영역까지 내려 보세요.');
    status(source?'예제 분류 중…':'현재 영상의 댓글 '+payload.comments.length+'개를 읽었습니다. OpenAI 분석 중…');
    const report=await request('/analyze',{...payload,ai:mode.ai});
    if (!source && (report.engine!=='OpenAI'||report.source!=='youtube'||report.id!==payload.id)) throw new Error('현재 영상의 OpenAI 결과를 확인할 수 없습니다.');
    if (!report.total) throw new Error('분석 가능한 외국어 댓글이 없습니다.');
    render(report);
}

let records=[];
el('ask').onsubmit=async e=>{
  e.preventDefault();
  const id=session;
  const button=el('ask').querySelector('button');
  const question=el('question').value.trim();
  if(!id || !question || button.disabled) return;
  button.disabled=true;
  el('answer').textContent='댓글을 찾는 중…';
  try {
    const a=await request('/ask',{session:id,question});
    if(id!==session) return;
    el('answer').textContent=a.text;
    if(a.refs.length) {
      const details=evidence(records.filter(r=>a.refs.includes(r.index)));
      details.open=true;
      el('answer').append(details);
    }
  } catch (err) {
    if (id===session) el('answer').textContent=err.message;
  } finally {button.disabled=false;}
};
