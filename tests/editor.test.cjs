const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
class Element{
 constructor(tag='div'){this.tag=tag;this.children=[];this.listeners={};this.style={};this.dataset={};this.value='';this.currentTime=0;this.paused=true;this.readyState=1;this.className='';this.classList={toggle:(name,enabled)=>{if(enabled)this.className+=' '+name;}};}
 append(...items){this.children.push(...items);}
 replaceChildren(...items){this.children=items;}
 setAttribute(k,v){this[k]=v;}
 addEventListener(k,fn){(this.listeners[k]??=[]).push(fn);}
 removeEventListener(){}
 querySelector(){return new Element('button');}
 querySelectorAll(){return [];}
 pause(){this.paused=true;}
 async play(){this.paused=false;}
}
const segments=[{id:1,start:1,end:4,text:'Hello wrong world',words:[{text:'Hello ',start:1,end:2},{text:'wrong ',start:2.2,end:3},{text:'world',start:3.2,end:4}]}];
const names=['player','lyric-data','karaoke','vocals','active-line','previous-line','next-line','lyric-form','segments','editor-message','restart','reload-lyrics','revision','undo-edit','redo-edit','preview-stop','preview-source','timing-zoom'];
const ids=Object.fromEntries(names.map(id=>['#'+id,new Element()]));
ids['#lyric-data'].textContent=JSON.stringify({duration:10,language:'en',revision:1,segments});
const document={querySelector:s=>ids[s],createElement:t=>new Element(t)};
vm.runInNewContext(fs.readFileSync('app/static/js/player.js','utf8'),{document,window:{addEventListener(){}},requestAnimationFrame(){},cancelAnimationFrame(){},setInterval,clearInterval,setTimeout,clearTimeout,confirm:()=>true});
const all=node=>[node,...node.children.filter(x=>x instanceof Element).flatMap(all)];
const find=(predicate)=>all(ids['#segments']).find(predicate);
const field=label=>find(x=>x.tag==='label'&&x.textContent===label).children[0];
const button=text=>find(x=>x.tag==='button'&&x.textContent===text);
const change=(element,value)=>{element.value=value;element.onchange();};
change(field('Phrase text'),'Hello right world');
assert.equal(field('Phrase text').value,'Hello right world');
assert(ids['#revision'].textContent.includes('Unsaved'));
button('right').onclick({shiftKey:false});
let slider=find(x=>x['aria-label']==='right start time');
assert.equal(slider.min,1);assert.equal(slider.max,4);
slider.value='2.4';slider.oninput();
let track=find(x=>x.className==='word-timeline');
assert(Math.abs(parseFloat(track.children[1].style.width)-20)<1e-8);
slider.onchange();
assert.equal(field('Exact start (s)').value,'2.40');
change(field('Selected word'),'correct');
assert.equal(field('Phrase text').value,'Hello correct world');
ids['#undo-edit'].onclick();assert.equal(field('Phrase text').value,'Hello right world');
ids['#redo-edit'].onclick();assert.equal(field('Phrase text').value,'Hello correct world');
button('Delete selected words').onclick();assert.equal(field('Phrase text').value,'Hello world');
ids['#undo-edit'].onclick();
button('Split before selection').onclick();
assert.equal(all(ids['#segments']).filter(x=>x.className.startsWith('phrase-choice ' )||x.className==='phrase-choice').length,2);
assert.equal(all(ids['#segments']).filter(x=>x.tag==='h3').length,1);
button('← Previous phrase').onclick();
button('Merge with next').onclick();assert.equal(all(ids['#segments']).filter(x=>x.className==='phrase-choice current').length,1);
button('Hello').onclick({shiftKey:false});button('correct').onclick({shiftKey:true});
button('Delete selected words').onclick();assert.equal(field('Phrase text').value,'world');
change(field('Exact start (s)'),-10);assert(ids['#editor-message'].textContent.includes('contained'));
assert.equal(field('Exact start (s)').value,'3.20');
console.log('Editor correction, stable slider scale, interval rendering, range deletion, split/merge and undo/redo passed');

// First preview loads metadata before seeking; metadata events must not cancel it.
(async()=>{
 const vocals=ids['#vocals'];ids['#preview-source'].value='vocals';vocals.readyState=0;
 vocals.load=()=>{vocals.readyState=1;for(const f of vocals.listeners.loadedmetadata||[])f();};
 const normalPlay=vocals.play.bind(vocals);
 vocals.play=async()=>{await normalPlay();for(const f of vocals.listeners.play||[])f();};
 button('Play selected words').onclick();
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(vocals.currentTime,3.2);assert.equal(vocals.paused,false);
 ids['#preview-stop'].onclick();assert.equal(vocals.paused,true);
 console.log('Initial metadata loading and explicit preview interruption passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
