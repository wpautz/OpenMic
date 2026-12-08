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

const clone=value=>JSON.parse(JSON.stringify(value));
function phraseText(s){s.text=s.words.map(w=>w.text.trim()).join(' ');s.words.forEach((w,i)=>{w.text=w.text.trim()+(i<s.words.length-1?' ':'');});}
function fitPhrase(s){if(s.words.length){s.start=s.words[0].start;s.end=s.words.at(-1).end;}phraseText(s);}
function validateDraft(d,baseline){
 let start=0,end=0;const ids=new Set();
 for(const s of d.segments){
  if(ids.has(s.id)||!Number.isFinite(s.start)||!Number.isFinite(s.end)||s.start<start||s.end<end||s.start<0||s.end<s.start||s.end>d.duration)throw Error('Phrase times must be ordered and within the song.');
  ids.add(s.id);start=s.start;end=s.end;let ws=s.start,we=s.start;
  for(const w of s.words){if(!w.text.trim()||!Number.isFinite(w.start)||!Number.isFinite(w.end)||w.start<ws||w.end<we||w.end<w.start||w.end>s.end)throw Error('Words must be ordered and contained in their phrase.');ws=w.start;we=w.end;}
  if(s.words.length&&s.text.trim().replace(/\s+/g,' ')!==s.words.map(w=>w.text).join('').trim().replace(/\s+/g,' '))throw Error('Phrase text must match its words.');
 }
 if(baseline)for(let i=1;i<d.segments.length;i++){
  const left=d.segments[i-1],right=d.segments[i];
  if(left.end>right.start){
   const oldLeft=baseline.segments.find(x=>x.id===left.id),oldRight=baseline.segments.find(x=>x.id===right.id);
   if(!oldLeft||!oldRight||left.end-right.start>Math.max(0,oldLeft.end-oldRight.start)+1e-6)throw Error('The resulting phrases overlap. Adjust their boundaries first.');
  }
 }
 return d;
}
function editPhrase(document,operation,index,first=0,last=first,options={}){
 const d=clone(document),ss=d.segments,s=ss[index];
 if(['split','merge','deleteWords','previous','next','insert'].includes(operation)&&s?.text.trim()&&!s.words.length)throw Error('This phrase has no word timing. Clear its text first, then add timed words.');
 const newId=()=>Math.max(0,...ss.map(x=>x.id))+1;
 if(operation==='addPhrase'){
  const start=s?s.end:0,end=ss[index+1]?.start??d.duration;
  if(end<=start)throw Error('No gap here. Split an existing phrase or adjust its boundaries first.');
  ss.splice(index+1,0,{id:newId(),start,end,text:'',words:[]});
 }else if(operation==='deletePhrase')ss.splice(index,1);
 else if(operation==='split'){
  if(first<=0||first>=s.words.length)throw Error('Select the first word of the new phrase, after at least one word.');
  if(s.words[first-1].end>s.words[first].start)throw Error('These words overlap. Adjust their timing before splitting.');
  const right={...s,id:newId(),words:s.words.splice(first)};fitPhrase(s);fitPhrase(right);ss.splice(index+1,0,right);
 }else if(operation==='merge'){
  const next=ss[index+1];if(!next)throw Error('There is no next phrase.');
  if(next.text.trim()&&!next.words.length)throw Error('The next phrase has no word timing. Add timed words before merging.');
  if(s.end>next.start)throw Error('These phrases overlap. Adjust their boundaries before merging.');
  s.words.push(...next.words);s.end=next.end;phraseText(s);ss.splice(index+1,1);
 }else if(operation==='deleteWords'){
  s.words.splice(first,last-first+1);fitPhrase(s);
 }else if(operation==='previous'||operation==='next'){
  const target=ss[index+(operation==='previous'?-1:1)];if(!target)throw Error('There is no neighboring phrase in that direction.');
  if(operation==='previous'&&first!==0||operation==='next'&&last!==s.words.length-1)throw Error('Select words at the edge of the phrase to move them.');
  if(target.text.trim()&&!target.words.length)throw Error('The destination has no word timing. Add timed words first.');
  const moved=s.words.splice(first,last-first+1);
  if(operation==='previous')target.words.push(...moved);else target.words.unshift(...moved);
  fitPhrase(target);if(s.words.length)fitPhrase(s);else ss.splice(index,1);
 }else if(operation==='insert'){
  const at=first,words=options.text?.trim().split(/\s+/).filter(Boolean)||[];
  if(!words.length)throw Error('Enter at least one word.');
  const lo=at?s.words[at-1].end:s.start,hi=at<s.words.length?s.words[at].start:s.end;
  const start=options.start??lo,end=options.end??hi;
  if(!Number.isFinite(start)||!Number.isFinite(end)||start<lo||end>hi||end<=start)throw Error('Choose a positive interval in the available gap, or adjust neighboring word and phrase times first.');
  s.words.splice(at,0,...words.map((text,i)=>({text,start:start+(end-start)*i/words.length,end:start+(end-start)*(i+1)/words.length,probability:null})));phraseText(s);
 }else throw Error('Unknown phrase operation.');
 return validateDraft(d,document);
}
function phraseBoundaryBounds(d,index,edge){
 const s=d.segments[index],previous=d.segments[index-1],next=d.segments[index+1];
 return edge==='start'
  ? {min:previous?Math.min(previous.end,s.start):0,max:s.words.length?s.words[0].start:s.end}
  : {min:s.words.length?s.words.at(-1).end:s.start,max:next?Math.max(next.start,s.end):d.duration};
}
function adjustPhraseBoundary(document,index,edge,value){
 const d=clone(document),bounds=phraseBoundaryBounds(d,index,edge);
 if(!Number.isFinite(value))throw Error('Choose a valid time.');
 d.segments[index][edge]=Math.max(bounds.min,Math.min(bounds.max,value));
 return validateDraft(d,document);
}
class DraftHistory{
 constructor(document){this.document=clone(document);this.saved=JSON.stringify(document.segments);this.undoStack=[];this.redoStack=[];}
 commit(document){validateDraft(document,this.document);if(JSON.stringify(this.document.segments)===JSON.stringify(document.segments))return;this.undoStack.push(clone(this.document.segments));this.redoStack=[];this.document=clone(document);}
 undo(){if(!this.undoStack.length)return;this.redoStack.push(clone(this.document.segments));this.document.segments=this.undoStack.pop();}
 redo(){if(!this.redoStack.length)return;this.undoStack.push(clone(this.document.segments));this.document.segments=this.redoStack.pop();}
 accept(document){this.document=clone(document);this.saved=JSON.stringify(document.segments);}
 get dirty(){return JSON.stringify(this.document.segments)!==this.saved;}
}
// The timer is checked against media time, never treated as an audio clock.
class IntervalPreview{
 constructor(media,onChange=()=>{}){this.media=media;this.onChange=onChange;this.current=null;this.serial=0;this.timer=null;for(const a of media){a.addEventListener('timeupdate',()=>this.check());a.addEventListener('ended',()=>this.stop());a.addEventListener('error',()=>{if(this.current?.audio===a){this.stop();onChange('Audio could not be loaded.');}});}}
 stop(){this.serial++;clearInterval(this.timer);this.timer=null;if(this.current)this.current.audio.pause();this.current=null;this.onChange();}
 check(){if(this.current?.ready&&this.current.audio.currentTime>=this.current.end)this.stop();}
 async play(audio,start,end){this.stop();if(!(end>start))throw Error('Choose an interval with a positive duration.');const serial=this.serial;this.media.forEach(a=>a.pause());this.current={audio,start,end,ready:false,internalSeek:true};try{if(audio.readyState<1)await new Promise((resolve,reject)=>{const done=()=>{cleanup();resolve();},fail=()=>{cleanup();reject(Error('Audio could not be loaded.'));},cleanup=()=>{audio.removeEventListener('loadedmetadata',done);audio.removeEventListener('error',fail);clearTimeout(timeout);},timeout=setTimeout(fail,15000);audio.addEventListener('loadedmetadata',done);audio.addEventListener('error',fail);audio.load();});if(serial!==this.serial)return;audio.currentTime=start;this.current.ready=true;await audio.play();if(serial!==this.serial){if(this.current?.audio!==audio)audio.pause();return;}this.timer=setInterval(()=>this.check(),10);this.onChange();}catch(e){if(serial===this.serial){this.stop();throw e;}}}
}
if(typeof module!=='undefined')module.exports={lyricState,alignEditedWords,wordBounds,phraseText,fitPhrase,validateDraft,editPhrase,DraftHistory,IntervalPreview,phraseBoundaryBounds,adjustPhraseBoundary};
if(typeof document!=='undefined'&&document.querySelector('#player')){
 const root=document.querySelector('#player'),audio=document.querySelector('#karaoke'),vocals=document.querySelector('#vocals'),rows=document.querySelector('#segments'),form=document.querySelector('#lyric-form'),message=document.querySelector('#editor-message');
 let history=new DraftHistory(JSON.parse(document.querySelector('#lyric-data').textContent)),selection={id:null,first:0,last:0},zoom=1,raf=0,saving=false,pendingInput=false,fieldKey=0,clock=audio,pointerActive=false,renderPending=false,allowUnload=false,leaveAction=null,pendingField=null,candidateDraft=null;
 const $=id=>document.querySelector('#'+id),url=`/api/songs/${root.dataset.songId}/lyrics`;
 const preview=new IntervalPreview([audio,vocals],error=>{if(error)message.textContent=error;else if(!preview.current&&(message.textContent||'').startsWith('Playing '))message.textContent='Preview stopped.';paint();});
 function paint(){const ss=history.document.segments,state=lyricState(ss,clock.currentTime);$('active-line').replaceChildren();$('previous-line').textContent=state.index>=0?ss[state.index-1]?.text||'':'';$('next-line').textContent=state.index>=0?ss[state.index+1]?.text||'':ss.find(s=>s.start>clock.currentTime)?.text||'';if(state.index<0)$('active-line').textContent=ss.length?'Instrumental':'No lyrics detected';else{const s=ss[state.index];if(!s.words.length)$('active-line').textContent=s.text;else s.words.forEach((w,i)=>{const span=document.createElement('span');span.textContent=w.text;if(i===state.word)span.className='active-word';$('active-line').append(span);});}}
 function tick(){paint();if(!audio.paused||!vocals.paused)raf=requestAnimationFrame(tick);}
 for(const a of [audio,vocals]){a.addEventListener('seeking',()=>{clock=a;if(preview.current?.audio===a&&preview.current.ready&&!preview.current.internalSeek)preview.stop();});a.addEventListener('seeked',()=>{if(preview.current?.audio===a)preview.current.internalSeek=false;});a.addEventListener('play',()=>{clock=a;if(preview.current?.audio!==a)preview.stop();(a===audio?vocals:audio).pause();cancelAnimationFrame(raf);tick();});for(const event of ['pause','seeked','timeupdate','loadedmetadata','ratechange'])a.addEventListener(event,()=>{if(preview.current?.ready&&preview.current.audio===a&&(a.paused||a.currentTime<preview.current.start||a.currentTime>=preview.current.end))preview.stop();paint();});}
 $('restart').onclick=()=>{preview.stop();clock=audio;audio.currentTime=0;paint();};
 function status(){ $('revision').textContent=`${history.dirty||pendingInput?'Unsaved changes':'Saved'}`;$('undo-edit').disabled=saving||!history.undoStack.length;$('redo-edit').disabled=saving||!history.redoStack.length;paint();}
 function button(text,action,disabled=false){const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=text;b.disabled=disabled;b.onclick=()=>{try{action();}catch(e){message.textContent=e.message;}};return b;}
 function field(label,value,type,change){
  const l=document.createElement('label');l.textContent=label;const x=document.createElement('input');x.type=type;x.value=value;x.dataset.focus=String(fieldKey++);
  if(type==='number'){x.min=0;x.step='.01';}
  const apply=()=>{pendingField=null;try{change(type==='number'?Number(x.value):x.value);}catch(e){message.textContent=e.message;pendingInput=true;pendingField=apply;status();}};
  x.oninput=()=>{preview.stop();pendingInput=true;pendingField=apply;status();stashDraft();};
  x.onchange=apply;l.append(x);return l;
 }
 function commit(d,notice=''){preview.stop();history.commit(d);pendingInput=false;candidateDraft=null;message.textContent=notice;stashDraft();render();}
 function changeWord(si,wi,edge,value){const d=clone(history.document),w=d.segments[si].words[wi];w[edge]=value;if(edge==='text'){if(!value.trim()||/\s/.test(value.trim()))throw Error('Use Add words or Delete for structural changes.');w.probability=null;phraseText(d.segments[si]);}return validateDraft(d);}
 function play(start,end){message.textContent='Loading preview…';preview.play($('preview-source').value==='vocals'?vocals:audio,start,end).then(()=>{if(preview.current)message.textContent=`Playing ${start.toFixed(2)}–${end.toFixed(2)} s. Stops automatically.`;}).catch(e=>message.textContent=e.message);}
 window.addEventListener('pointerdown',()=>{pointerActive=true;},true);
 window.addEventListener('pointerup',()=>{pointerActive=false;if(renderPending){renderPending=false;setTimeout(render,0);}},true);
 window.addEventListener('pointercancel',()=>{pointerActive=false;if(renderPending){renderPending=false;render();}},true);
 function render(){
  if(pointerActive){renderPending=true;return;}
  if(pendingField){const apply=pendingField;pendingField=null;apply();if(pendingInput)return;}
  const focus=document.activeElement?.dataset?.focus;
  const navScroll=rows.querySelector('.phrase-nav-list')?.scrollTop||0;
  const priorPhrase=rows.dataset.activePhrase;
  const openMenus=new Set(Array.from(rows.querySelectorAll('details[open]')).map(e=>e.dataset.disclosure));
  fieldKey=0;pendingInput=false;rows.replaceChildren();
  const ss=history.document.segments;
  const si=Math.max(0,ss.findIndex(s=>s.id===selection.id)),s=ss[si];
  const node=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls;if(text!==undefined)e.textContent=text;return e;};
  const menu=(title)=>{const e=node('details','editor-disclosure');e.dataset.disclosure=title;e.open=priorPhrase===String(s?.id)&&openMenus.has(title);e.append(node('summary','',title));return e;};
  const nav=node('nav','phrase-nav');nav.setAttribute('aria-label','Song phrases');
  nav.append(node('div','phrase-nav-heading',`PHRASES · ${ss.length}`));
  const list=node('div','phrase-nav-list');
  ss.forEach((phrase,i)=>{
   const item=button('',()=>{selection={id:phrase.id,first:0,last:0};render();});
   item.className='phrase-choice'+(i===si?' current':'');item.setAttribute('aria-current',i===si?'true':'false');
   item.append(node('span','phrase-number',String(i+1)),node('span','phrase-choice-text',phrase.text||'Empty phrase'),node('span','phrase-choice-time',`${phrase.start.toFixed(2)} — ${phrase.end.toFixed(2)}`));
   list.append(item);
  });
  nav.append(list);rows.append(nav);list.scrollTop=navScroll;
  if(list.scrollWidth>list.clientWidth&&list.children[si]){const active=list.children[si];list.scrollLeft=Math.max(0,active.offsetLeft-list.clientWidth/2+active.offsetWidth/2);}
  const workspace=node('section','phrase-workspace');rows.append(workspace);
  if(!s){workspace.append(node('h3','','Start with a phrase'),node('p','','Add a phrase, then add its words and timing.'),button('Add first phrase',()=>commit(editPhrase(history.document,'addPhrase',-1))));status();return;}
  const first=selection.id===s.id?Math.min(selection.first,Math.max(0,s.words.length-1)):0;
  const last=selection.id===s.id?Math.min(selection.last,Math.max(0,s.words.length-1)):first;
  const op=(name)=>commit(editPhrase(history.document,name,si,first,last));
  const head=node('div','phrase-heading');
  const title=node('div','');title.append(node('span','editor-eyebrow',`Phrase ${si+1} of ${ss.length}`),node('h3','phrase-time',`${s.start.toFixed(2)} – ${s.end.toFixed(2)} s`));
  head.append(title);workspace.append(head);
  const phraseActions=node('div','phrase-actions');
  phraseActions.append(button('Merge with next',()=>op('merge'),si===ss.length-1),button('Add phrase after',()=>{const d=editPhrase(history.document,'addPhrase',si);selection={id:d.segments[si+1].id,first:0,last:0};commit(d);}),button('Delete phrase',()=>{if(confirm('Delete this phrase?'))op('deletePhrase');}));
  workspace.append(phraseActions);
  const boundaryPanel=node('div','phrase-boundary-panel');
  const previous=ss[si-1],next=ss[si+1];
  const lo=Math.max(0,Math.min(s.start-3,previous?previous.end-2:s.start-3));
  const hi=Math.min(history.document.duration,Math.max(s.end+3,next?next.start+2:s.end+3));
  const axis=node('div','boundary-axis');
  for(let i=0;i<=4;i++)axis.append(node('span','',`${(lo+(hi-lo)*i/4).toFixed(2)} s`));
  boundaryPanel.append(axis);
  for(const [index,label,edges] of [[si-1,'Previous phrase',['end']],[si,'Current phrase',['start','end']],[si+1,'Next phrase',['start']]]){
   const phrase=ss[index];if(!phrase)continue;
   const lane=node('div','boundary-lane'+(index===si?' current':''));
   const laneHead=node('div','boundary-lane-heading');laneHead.append(node('span','',label));
   const readouts={};for(const edge of edges){const out=node('output','',`${edge==='start'?'Start':'End'} ${phrase[edge].toFixed(2)} s`);readouts[edge]=out;laneHead.append(out);}lane.append(laneHead);
   const track=node('div','boundary-track');
   const block=node('div','boundary-block');
   const draw=doc=>{const p=doc.segments[index],start=Math.max(lo,p.start),end=Math.min(hi,p.end);block.style.left=`${100*(start-lo)/(hi-lo)}%`;block.style.width=`${100*Math.max(0,end-start)/(hi-lo)}%`;};draw(history.document);track.append(block);
   for(const edge of edges){
    const handle=document.createElement('input');handle.type='range';handle.className='boundary-handle';handle.min=lo;handle.max=hi;handle.step='.01';handle.value=phrase[edge];handle.dataset.focus=`phrase-${index}-${edge}`;handle.setAttribute('aria-label',`${label} ${edge}`);
    let draft=null;
    handle.oninput=()=>{preview.stop();draft=adjustPhraseBoundary(history.document,index,edge,Number(handle.value));const time=draft.segments[index][edge];handle.value=time;readouts[edge].textContent=`${edge==='start'?'Start':'End'} ${time.toFixed(2)} s`;draw(draft);candidateDraft=draft;pendingInput=true;status();stashDraft();};
    handle.onchange=()=>{if(draft)commit(draft,'');};track.append(handle);
   }
   lane.append(track);boundaryPanel.append(lane);
  }
  workspace.append(boundaryPanel);
  const listen=node('div','phrase-listen');
  const playPhrase=button('▶ Play phrase',()=>play(s.start,s.end));playPhrase.className='primary-play';
  listen.append(playPhrase,button('Play selected words',()=>play(s.words[first].start,s.words[last].end),!s.words.length));
  workspace.append(listen);
  const strip=node('div','phrase-words');strip.setAttribute('aria-label','Words in this phrase');
  s.words.forEach((w,i)=>{
   const b=button(w.text.trim(),()=>{});b.className='lyric-token'+(i>=first&&i<=last?' selected':'');
   b.dataset.focus=`word-${s.id}-${i}`;b.setAttribute('aria-pressed',String(i>=first&&i<=last));
   b.onclick=e=>{selection={id:s.id,first:e.shiftKey?Math.min(first,i):i,last:e.shiftKey?Math.max(first,i):i};render();};
   strip.append(b);
  });
  if(!s.words.length)strip.append(node('p','',s.text||'This phrase is empty. Add its words below.'));
  workspace.append(strip);
  const textEdit=node('div','phrase-text-field');
  textEdit.append(field('Phrase text',s.text,'text',v=>{
   const d=clone(history.document),current=d.segments[si];
   if(!current.words.length){if(v.trim())throw Error('Add words below to give this phrase timed lyrics.');current.text='';}
   else{current.words=alignEditedWords(current.words,v);phraseText(current);}
   commit(d,'');
  }));
  workspace.append(textEdit);
  if(s.words.length){
   const actions=node('div','selection-actions');
   actions.append(node('span','selection-caption',last>first?`${last-first+1} words selected`:'Selected word'));
   const split=button('Split before selection',()=>{
    const d=editPhrase(history.document,'split',si,first,last);
    selection={id:d.segments[si+1].id,first:0,last:0};commit(d,'Phrase split. The gap between phrases stays instrumental.');
   },first===0);
   split.title=first===0?'Select a later word to start a new phrase here.':`Start a new phrase at “${s.words[first].text.trim()}”.`;
   actions.append(split);
   if(first===0){
    const hint=node('p','split-hint','Select a later word to split this phrase.');
    hint.id='split-hint';split.setAttribute('aria-describedby','split-hint');
    workspace.append(hint);
   }
   const more=menu('More');
   more.append(button('Move to previous phrase',()=>op('previous'),si===0||first!==0),button('Move to next phrase',()=>op('next'),si===ss.length-1||last!==s.words.length-1));
   actions.append(more,button('Delete selected words',()=>op('deleteWords')));workspace.append(actions);
   const w=s.words[first],inspector=node('div','word-inspector');
   inspector.append(field(last>first?'First selected word':'Selected word',w.text.trim(),'text',v=>commit(changeWord(si,first,'text',v))));
   for(const edge of ['start','end'])inspector.append(field(`Exact ${edge} (s)`,w[edge].toFixed(2),'number',v=>commit(changeWord(si,first,edge,v))));
   workspace.append(inspector);
   const timing=node('div','focused-timing');
   const timingHead=node('div','timing-heading');
   timingHead.append(node('span','',`${(w.end-w.start).toFixed(2)} s duration`));
   const zoomLabel=node('label','zoom-control','Zoom');const zoomSelect=document.createElement('select');zoomSelect.setAttribute('aria-label','Timing zoom');
   for(const value of [1,2,4,8]){const option=document.createElement('option');option.value=value;option.textContent=`${value}×`;zoomSelect.append(option);}zoomSelect.value=zoom;
   zoomSelect.onchange=()=>{zoom=Number(zoomSelect.value);render();};zoomLabel.append(zoomSelect);timingHead.append(zoomLabel);timing.append(timingHead);
   const viewport=node('div','timeline-viewport'),ruler=node('div','focused-ruler');ruler.style.width=`${zoom*100}%`;
   const axis=node('div','timeline-axis');
   for(let i=0;i<=4;i++)axis.append(node('span','',`${(s.start+(s.end-s.start)*i/4).toFixed(2)}`));ruler.append(axis);
   const track=node('div','word-timeline');
   s.words.forEach((word,i)=>{
    const mark=node('div','word-window'+(i>=first&&i<=last?' selected':''),word.text.trim());
    mark.style.left=`${100*(word.start-s.start)/Math.max(.001,s.end-s.start)}%`;
    mark.style.width=`${100*(word.end-word.start)/Math.max(.001,s.end-s.start)}%`;
    mark.title=`${word.text.trim()} · ${word.start.toFixed(2)}–${word.end.toFixed(2)} s`;track.append(mark);
   });ruler.append(track);
   for(const edge of ['start','end']){
    const slider=document.createElement('input');slider.type='range';slider.className=`interval-handle ${edge}-handle`;
    slider.dataset.focus=`handle-${edge}`;slider.min=s.start;slider.max=s.end;slider.step='.01';slider.value=w[edge];slider.title=`Drag word ${edge}`;slider.setAttribute('aria-label',`${w.text.trim()} ${edge} time`);
    let draft=null;
    slider.oninput=()=>{
     preview.stop();
     try{
      draft=changeWord(si,first,edge,Number(slider.value));candidateDraft=draft;pendingInput=true;status();stashDraft();
      const updated=draft.segments[si].words[first],mark=track.children[first];
      mark.style.left=`${100*(updated.start-s.start)/Math.max(.001,s.end-s.start)}%`;mark.style.width=`${100*(updated.end-updated.start)/Math.max(.001,s.end-s.start)}%`;
      message.textContent=`${w.text.trim()} · ${updated.start.toFixed(2)}–${updated.end.toFixed(2)} s`;
     }catch(e){draft=null;message.textContent=e.message;}
    };
    slider.onchange=()=>{if(draft)commit(draft);else slider.value=w[edge];};ruler.append(slider);
   }
   viewport.append(ruler);timing.append(viewport);workspace.append(timing);
  }
  const add=menu('＋ Add words');
  const addFields=node('div','add-word-fields');
  const text=document.createElement('input');text.placeholder='New words';text.setAttribute('aria-label','Words to add');
  const position=document.createElement('select');position.setAttribute('aria-label','Insert position');
  for(const [v,label] of [['before','Before selection'],['after','After selection']]){const o=document.createElement('option');o.value=v;o.textContent=label;position.append(o);}
  addFields.append(text,position);
  const st=document.createElement('input'),en=document.createElement('input');
  for(const [x,label] of [[st,'Optional start (s)'],[en,'Optional end (s)']]){x.type='number';x.step='.01';x.placeholder=label;x.setAttribute('aria-label',label);addFields.append(x);}
  add.append(addFields,button('Insert words',()=>commit(editPhrase(history.document,'insert',si,s.words.length?(position.value==='before'?first:last+1):0,0,{text:text.value,...(st.value!==''?{start:Number(st.value)}:{}),...(en.value!==''?{end:Number(en.value)}:{})}),'Words added. Listen to check their timing.')));workspace.append(add);
  const pagination=node('div','phrase-pagination');
  pagination.append(button('← Previous phrase',()=>{selection={id:ss[si-1].id,first:0,last:0};render();},si===0),node('span','',`${si+1} / ${ss.length}`),button('Next phrase →',()=>{selection={id:ss[si+1].id,first:0,last:0};render();},si===ss.length-1));workspace.append(pagination);
  rows.dataset.activePhrase=String(s.id);status();if(focus!==undefined)Array.from(rows.querySelectorAll('input,button')).find(x=>x.dataset.focus===focus)?.focus();if(saving)form.querySelectorAll('input,button,select').forEach(x=>x.disabled=true);
 }
 $('undo-edit').onclick=()=>{preview.stop();history.undo();stashDraft();render();};$('redo-edit').onclick=()=>{preview.stop();history.redo();stashDraft();render();};$('preview-stop').onclick=()=>preview.stop();$('preview-source').onchange=()=>preview.stop();
 form.addEventListener('input',()=>preview.stop());
 const draftKey=`openmic-lyrics-draft:${root.dataset.songId}`;
 function stashDraft(){
  try{
   if(history.dirty||pendingInput){
    const active=document.activeElement;
    window.sessionStorage.setItem(draftKey,JSON.stringify({document:candidateDraft||history.document,selection,pending:pendingInput&&active?.dataset?.focus?{focus:active.dataset.focus,value:active.value}:null}));
   }else window.sessionStorage.removeItem(draftKey);
  }catch(e){/* Browser storage may be unavailable; beforeunload still protects edits. */}
 }
 function flushEditor(){
  if(pendingField)pendingField();else if(pendingInput&&document.activeElement?.onchange)document.activeElement.onchange();
  if(pendingInput)throw Error('Finish the current edit before saving or leaving.');
 }
 async function saveDraft(){
  if(saving)return false;
  try{flushEditor();}catch(e){message.textContent=e.message;return false;}
  preview.stop();saving=true;form.setAttribute('aria-busy','true');
  form.querySelectorAll('input,button,select').forEach(x=>x.disabled=true);
  try{
   const r=await fetch(url,{method:'PUT',headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name="csrf-token"]').content},body:JSON.stringify(validateDraft(history.document))}),d=await r.json();
   if(!r.ok)throw Error((d.error?.message||'Could not save lyrics')+(r.status===409?' — your unsaved edits are retained.':''));
   history.accept(d);stashDraft();message.textContent='Saved.';return true;
  }catch(e){message.textContent=e.message;return false;}
  finally{saving=false;form.setAttribute('aria-busy','false');form.querySelectorAll('input,button,select').forEach(x=>x.disabled=false);render();}
 }
 const leaveDialog=$('unsaved-dialog');
 function requestLeave(action){
  if(saving)return;
  try{flushEditor();}catch(e){message.textContent=e.message;}
  if(!history.dirty&&!pendingInput){action();return;}
  preview.stop();leaveAction=action;$('leave-error').textContent='';leaveDialog.showModal();
 }
 $('leave-cancel').onclick=()=>{leaveAction=null;leaveDialog.close();};
 leaveDialog.addEventListener('cancel',()=>{leaveAction=null;});
 $('leave-discard').onclick=()=>{
  const action=leaveAction;leaveAction=null;try{window.sessionStorage.removeItem(draftKey);}catch(e){}leaveDialog.close();if(action)action();
 };
 $('leave-save').onclick=async()=>{
  for(const id of ['leave-save','leave-discard','leave-cancel'])$(id).disabled=true;
  try{
   if(await saveDraft()){const action=leaveAction;leaveAction=null;leaveDialog.close();if(action)action();}
   else $('leave-error').textContent=message.textContent;
  }finally{for(const id of ['leave-save','leave-discard','leave-cancel'])$(id).disabled=false;}
 };
 document.addEventListener('click',e=>{
  const link=e.target.closest?.('a[href]');
  if(!link||e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey||link.hasAttribute('download')||link.target==='_blank'||link.getAttribute('href').startsWith('#'))return;
  if(!history.dirty&&!pendingInput)return;
  e.preventDefault();requestLeave(()=>{allowUnload=true;window.location.assign(link.href);});
 });
 // Keep a same-page history entry so Back can offer the same three choices.
 if(window.history?.pushState){
  if(!window.history.state?.openmicEditor)window.history.pushState({openmicEditor:true},'',window.location.href);
  window.addEventListener('popstate',()=>{
   if(allowUnload)return;
   if(!history.dirty&&!pendingInput){allowUnload=true;window.history.back();return;}
   window.history.pushState({openmicEditor:true},'',window.location.href);
   requestLeave(()=>{allowUnload=true;window.history.go(-2);});
  });
 }
 window.addEventListener('beforeunload',e=>{stashDraft();if(!allowUnload&&(history.dirty||pendingInput||saving)){e.preventDefault();e.returnValue='';}});
 form.addEventListener('submit',async e=>{e.preventDefault();await saveDraft();});
 $('reload-lyrics').onclick=()=>requestLeave(async()=>{
  try{const r=await fetch(url);if(!r.ok)throw Error('Could not reload lyrics.');history=new DraftHistory(await r.json());stashDraft();render();message.textContent='';}catch(e){message.textContent=e.message;}
 });
 window.addEventListener('pageshow',event=>{if(event.persisted){allowUnload=false;render();}});
 let recovered=null;
 try{recovered=JSON.parse(window.sessionStorage.getItem(draftKey));if(recovered?.document&&recovered.document.duration===history.document.duration){validateDraft(recovered.document);history.document=clone(recovered.document);if(recovered.selection)selection=recovered.selection;}else recovered=null;}catch(e){recovered=null;}
 render();paint();
 if(recovered){
  if(recovered.pending){const input=Array.from(rows.querySelectorAll('input')).find(x=>x.dataset.focus===recovered.pending.focus);if(input){input.value=recovered.pending.value;input.onchange();}}
  message.textContent='Restored unsaved edits.';status();
 }
}
