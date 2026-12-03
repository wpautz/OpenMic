const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
class Element{
 constructor(tag='div'){this.tag=tag;this.children=[];this.listeners={};this.style={};this.dataset={};this.value='';this.currentTime=0;this.paused=true;}
 append(...items){this.children.push(...items);}
 replaceChildren(...items){this.children=items;}
 setAttribute(k,v){this[k]=v;}
 addEventListener(k,fn){this.listeners[k]=fn;}
 querySelector(){return new Element('button');}
}
const segments=[{id:1,start:1,end:4,text:'Hello wrong world',words:[{text:'Hello ',start:1,end:2},{text:'wrong ',start:2.2,end:3},{text:'world',start:3.2,end:4}]}];
const ids=Object.fromEntries(['player','lyric-data','karaoke','vocals','active-line','previous-line','next-line','lyric-form','segments','editor-message','restart','reload-lyrics','revision'].map(id=>['#'+id,new Element()]));
ids['#lyric-data'].textContent=JSON.stringify({revision:1,segments});
const document={querySelector:s=>ids[s],createElement:t=>new Element(t)};
vm.runInNewContext(fs.readFileSync('app/static/js/player.js','utf8'),{document,requestAnimationFrame(){},cancelAnimationFrame(){}});
const all=(node)=>[node,...node.children.filter(x=>x instanceof Element).flatMap(all)];
let row=ids['#segments'].children[0];
const line=row.children[1].children[0];
line.value='Hello ri world';line.listeners.input();
line.value='Hello right world';line.listeners.input();
let timeline=all(row).find(x=>x.className==='word-timeline');
assert.equal(timeline.children.length,3);
timeline.children[1].onclick();
let slider=all(row).find(x=>x['aria-label']==='right start time');
slider.value='2.4';slider.listeners.input();
assert(all(row).some(x=>x.tag==='output'&&x.textContent.includes('2.40–3.00')));
assert(Math.abs(parseFloat(all(row).find(x=>x.className==='word-window selected').style.width)-20)<1e-8);
const word=all(row).find(x=>x.tag==='input'&&x.value==='right');
word.value='correct';word.listeners.input();
assert.equal(line.value,'Hello correct world');
console.log('Editor rendering, incremental correction, word selection and slider updates passed');
