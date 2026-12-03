'use strict';
// Pure interval lookup is shared with the boundary test; end is exclusive.
function lyricState(segments,t){const i=segments.findIndex(s=>s.start<=t&&t<s.end);return {index:i,word:i<0?-1:segments[i].words.findIndex(w=>w.start<=t&&t<w.end)};}
// Keep unchanged anchors and fit replacement words into the replaced interval.
function alignEditedWords(original,text){
 const tokens=text.match(/\S+\s*/g)||[];
 const key=t=>t.trim();
 const n=original.length,m=tokens.length;
 if(!n)return [];
 const dp=Array.from({length:n+1},()=>new Uint16Array(m+1));
 for(let i=n-1;i>=0;i--)for(let j=m-1;j>=0;j--)dp[i][j]=key(original[i].text)===key(tokens[j])?1+dp[i+1][j+1]:Math.max(dp[i+1][j],dp[i][j+1]);
 const anchors=[[-1,-1]];let i=0,j=0;
 while(i<n&&j<m){if(key(original[i].text)===key(tokens[j])){anchors.push([i++,j++]);}else if(dp[i+1][j]>=dp[i][j+1])i++;else j++;}
 anchors.push([n,m]);const result=[];
 for(let a=1;a<anchors.length;a++){
  const [pi,pj]=anchors[a-1],[ni,nj]=anchors[a];const count=nj-pj-1;
  const start=pi+1<ni?original[pi+1].start:(pi>=0?original[pi].end:original[0].start);
  const end=pi+1<ni?original[ni-1].end:(ni<n?original[ni].start:original[n-1].end);
  for(let k=0;k<count;k++)result.push({text:tokens[pj+1+k],start:start+(end-start)*k/count,end:start+(end-start)*(k+1)/count,probability:null});
  if(ni<n)result.push({...original[ni],text:tokens[nj]});
 }
 return result;
}
function wordBounds(segment,index){const words=segment.words;return {startMin:index?words[index-1].start:segment.start,startMax:words[index].end,endMin:words[index].start,endMax:index+1<words.length?words[index+1].end:segment.end};}
if(typeof module!=='undefined')module.exports={lyricState,alignEditedWords,wordBounds};
if(typeof document!=='undefined'){
const root=document.querySelector('#player');
if(root){let lyrics=JSON.parse(document.querySelector('#lyric-data').textContent);const audio=document.querySelector('#karaoke'),vocals=document.querySelector('#vocals'),active=document.querySelector('#active-line'),previous=document.querySelector('#previous-line'),next=document.querySelector('#next-line'),form=document.querySelector('#lyric-form'),rows=document.querySelector('#segments'),message=document.querySelector('#editor-message');let raf=0,last='';const url=`/api/songs/${root.dataset.songId}/lyrics`;
function paint(){const state=lyricState(lyrics.segments,audio.currentTime);const key=`${state.index}:${state.word}`;if(key!==last){last=key;active.replaceChildren();if(state.index<0){active.textContent=lyrics.segments.length?'Instrumental':'No lyrics detected';previous.textContent='';const upcoming=lyrics.segments.find(s=>s.start>audio.currentTime);next.textContent=upcoming?upcoming.text:'';}else{const s=lyrics.segments[state.index];previous.textContent=lyrics.segments[state.index-1]?.text||'';next.textContent=lyrics.segments[state.index+1]?.text||'';if(!s.words.length)active.textContent=s.text;else s.words.forEach((w,i)=>{const span=document.createElement('span');span.textContent=w.text;if(i===state.word)span.className='active-word';active.append(span);});}}}
function tick(){paint();if(!audio.paused)raf=requestAnimationFrame(tick);}
['seeked','pause','ratechange','loadedmetadata','timeupdate'].forEach(event=>audio.addEventListener(event,paint));audio.addEventListener('play',()=>{vocals.pause();cancelAnimationFrame(raf);tick();});audio.addEventListener('pause',()=>cancelAnimationFrame(raf));vocals.addEventListener('play',()=>audio.pause());document.querySelector('#restart').onclick=()=>{audio.currentTime=0;paint();};
function input(value,type,callback){const x=document.createElement('input');x.type=type;x.value=value;if(type==='number'){x.step='any';x.min='0';}x.addEventListener('input',()=>callback(type==='number'?Number(x.value):x.value));return x;}
function labeled(text,x){const l=document.createElement('label');l.textContent=text;l.append(x);return l;}
function editor(){
 rows.replaceChildren();document.querySelector('#revision').textContent=`Revision ${lyrics.revision}`;
 lyrics.segments.forEach(s=>{
  let baseline=s.words.map(w=>({...w})),selected=0;
  const row=document.createElement('div');row.className='segment';
  const times=document.createElement('div');times.className='time-fields';
  times.append(labeled('Line start (s)',input(s.start,'number',v=>{s.start=v;renderTiming();})),labeled('Line end (s)',input(s.end,'number',v=>{s.end=v;renderTiming();})));row.append(times);
  const line=input(s.text,'text',v=>{s.text=v;s.words=alignEditedWords(baseline,v);selected=Math.min(selected,Math.max(0,s.words.length-1));renderTiming();last='';paint();message.textContent='Word timing retained. Review windows for added or replaced words.';});
  row.append(labeled(`Line ${s.id}`,line));
  const timing=document.createElement('div');timing.className='word-timing';row.append(timing);
  function renderTiming(){
   timing.replaceChildren();
   if(!s.words.length){timing.textContent='No word timing available for this line.';return;}
   const axis=document.createElement('div');axis.className='timeline-axis';axis.textContent=`${s.start.toFixed(2)} s — line timeline — ${s.end.toFixed(2)} s`;timing.append(axis);
   const track=document.createElement('div');track.className='word-timeline';track.setAttribute('aria-label',`Word timeline for line ${s.id}`);
   s.words.forEach((w,i)=>{const button=document.createElement('button');button.type='button';button.className='word-window'+(i===selected?' selected':'');button.style.left=`${100*(w.start-s.start)/Math.max(.001,s.end-s.start)}%`;button.style.width=`${100*(w.end-w.start)/Math.max(.001,s.end-s.start)}%`;button.textContent=w.text.trim();button.title=`${w.text.trim()}: ${w.start.toFixed(2)}–${w.end.toFixed(2)} s`;button.setAttribute('aria-pressed',String(i===selected));button.onclick=()=>{selected=i;renderTiming();};track.append(button);});timing.append(track);
   const chooser=document.createElement('select');chooser.setAttribute('aria-label',`Select word in line ${s.id}`);s.words.forEach((w,i)=>{const option=document.createElement('option');option.value=i;option.textContent=`${i+1}. ${w.text.trim()}`;chooser.append(option);});chooser.value=selected;chooser.onchange=()=>{selected=Number(chooser.value);renderTiming();};timing.append(labeled('Selected word',chooser));
   const w=s.words[selected],bounds=wordBounds(s,selected);
   const wordText=input(w.text.trim(),'text',v=>{w.text=(w.text.match(/^\s*/)||[''])[0]+v+(w.text.match(/\s*$/)||[''])[0];w.probability=null;s.text=s.words.map(x=>x.text).join('');line.value=s.text;baseline=s.words.map(x=>({...x}));last='';paint();});wordText.addEventListener('change',renderTiming);timing.append(labeled('Word text',wordText));
   const controls=document.createElement('div');controls.className='timing-controls';
   const duration=document.createElement('output');
   function refresh(){duration.textContent=`${w.start.toFixed(2)}–${w.end.toFixed(2)} s · ${(w.end-w.start).toFixed(2)} s duration`;const window=track.children[selected];window.style.left=`${100*(w.start-s.start)/Math.max(.001,s.end-s.start)}%`;window.style.width=`${100*(w.end-w.start)/Math.max(.001,s.end-s.start)}%`;last='';paint();}
   const sliders={};const numbers={};
   for(const edge of ['start','end']){
    const min=bounds[edge+'Min'],max=bounds[edge+'Max'];
    function change(v){const lower=edge==='end'?w.start:bounds.startMin,upper=edge==='start'?w.end:bounds.endMax;w[edge]=Math.max(lower,Math.min(upper,v));sliders[edge].value=w[edge];numbers[edge].value=w[edge];sliders.start.max=w.end;sliders.end.min=w.start;baseline=s.words.map(x=>({...x}));refresh();}
    const slider=input(w[edge],'range',v=>change(Number(v)));slider.min=min;slider.max=max;slider.step='.01';slider.setAttribute('aria-label',`${w.text.trim()} ${edge} time`);sliders[edge]=slider;
    const number=input(w[edge],'number',change);number.min=min;number.max=max;number.step='.01';numbers[edge]=number;
    controls.append(labeled(`${edge==='start'?'Start':'End'} (seconds)`,slider),labeled(`Exact ${edge}`,number));
   }
   timing.append(controls,duration);refresh();
   const preview=document.createElement('button');preview.type='button';preview.className='secondary';preview.textContent='Play from word';preview.onclick=()=>{audio.currentTime=w.start;audio.play().catch(e=>message.textContent=e.message);};timing.append(preview);
  }
  rows.append(row);renderTiming();
 });
}
form.addEventListener('submit',async e=>{e.preventDefault();const button=form.querySelector('button[type=submit]');button.disabled=true;try{const r=await fetch(url,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(lyrics)});const d=await r.json();if(!r.ok)throw new Error(d.error.message+(r.status===409?' — unsaved edits retained. Use Reload to discard them.':''));lyrics=d;last='';editor();paint();message.textContent='Saved. Playback position preserved.';}catch(e){message.textContent=e.message;}finally{button.disabled=false;}});
document.querySelector('#reload-lyrics').onclick=async()=>{if(!confirm('Discard unsaved edits and reload current lyrics?'))return;try{const r=await fetch(url);if(!r.ok)throw new Error('Could not reload');lyrics=await r.json();editor();last='';paint();message.textContent='Reloaded current revision.';}catch(e){message.textContent=e.message;}};editor();paint();
}}
