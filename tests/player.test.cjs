const assert=require('node:assert/strict');
const {lyricState}=require('../app/static/js/player.js');
const segments=[{start:1,end:3,words:[{start:1,end:2},{start:2,end:3}]},{start:5,end:6,words:[]}];
assert.deepEqual(lyricState(segments,0),{index:-1,word:-1});
assert.deepEqual(lyricState(segments,1),{index:0,word:0});
assert.deepEqual(lyricState(segments,2),{index:0,word:1});
assert.deepEqual(lyricState(segments,3),{index:-1,word:-1});
assert.deepEqual(lyricState(segments,5),{index:1,word:-1});
assert.deepEqual(lyricState(segments,6),{index:-1,word:-1});
console.log('6 player boundary assertions passed');
const {alignEditedWords,wordBounds}=require('../app/static/js/player.js');
const original=[{text:'Hello ',start:1,end:2,probability:.9},{text:'wrong ',start:2.2,end:3,probability:.8},{text:'world',start:3.2,end:4,probability:.9}];
const corrected=alignEditedWords(original,'Hello right world');
assert.deepEqual(corrected.map(w=>[w.start,w.end]),[[1,2],[2.2,3],[3.2,4]]);
assert.equal(corrected[1].probability,null);
assert.equal(corrected[0].probability,.9);
assert.deepEqual(original[1],{text:'wrong ',start:2.2,end:3,probability:.8});
const expanded=alignEditedWords(original,'Hello two new world');
assert.deepEqual(expanded.map(w=>[w.start,w.end]),[[1,2],[2.2,2.6],[2.6,3],[3.2,4]]);
assert.deepEqual(alignEditedWords(original,'Hello world').map(w=>[w.start,w.end]),[[1,2],[3.2,4]]);
assert.equal(alignEditedWords(original,'').length,0);
assert.deepEqual(alignEditedWords([], 'new words'),[]);
for(const text of ['new Hello wrong world','Hello wrong world added','all replaced','Hello wrong world']){
 const edited=alignEditedWords(original,text);
 assert.equal(edited.map(w=>w.text).join(''),text);
 edited.forEach((w,i)=>{assert(w.start<=w.end);if(i)assert(w.start>=edited[i-1].start&&w.end>=edited[i-1].end);});
}
assert.deepEqual(wordBounds({start:0,end:5,words:corrected},1),{startMin:1,startMax:3,endMin:2.2,endMax:4});
console.log('Lyric correction, insertion, deletion and timing bounds passed');
const {editPhrase,validateDraft,DraftHistory,IntervalPreview}=require('../app/static/js/player.js');
const word=(text,start,end)=>({text,start,end,probability:.9});
const fixture={duration:60,language:'en',revision:1,segments:[
 {id:1,start:18.88,end:22.68,text:'First phrase',words:[word('First ',18.88,20),word('phrase',21,22.68)]},
 {id:2,start:22.68,end:39.16,text:'error Thought ends Next thought',words:[word('error ',22.68,22.84),word('Thought ',27.64,30),word('ends ',30,31.22),word('Next ',36.52,38),word('thought',38,39.16)]},
 {id:3,start:39.16,end:43,text:'continues here New verse',words:[word('continues ',39.16,40),word('here ',40,40.6),word('New ',42,42.5),word('verse',42.5,43)]}
]};
let edited=editPhrase(fixture,'deleteWords',1,0);
assert.equal(edited.segments[1].start,27.64);
edited=editPhrase(edited,'split',1,2);
assert.deepEqual(edited.segments.slice(1,3).map(s=>[s.start,s.end]),[[27.64,31.22],[36.52,39.16]]);
edited=editPhrase(edited,'previous',3,0,1);
assert.equal(edited.segments[2].text,'Next thought continues here');
assert.equal(edited.segments[2].end,40.6);
assert.equal(edited.segments[3].start,42);
assert.deepEqual(fixture.segments[1].words[0],word('error ',22.68,22.84));
const retained=edited.segments.flatMap(s=>s.words);
for(const w of retained){const old=fixture.segments.flatMap(s=>s.words).find(x=>x.text.trim()===w.text.trim());assert.equal(w.start,old.start);assert.equal(w.end,old.end);}
assert.equal(new Set(edited.segments.map(s=>s.id)).size,4);
assert.equal(editPhrase(edited,'merge',1).segments.length,3);
assert.throws(()=>editPhrase(edited,'previous',2,1,2),/edge/);
assert.throws(()=>editPhrase(edited,'split',1,0),/first word/);
assert.throws(()=>editPhrase(edited,'insert',2,1,0,{text:'added'}),/positive interval/);
const inserted=editPhrase(edited,'insert',0,1,0,{text:'new extra'});
assert.deepEqual(inserted.segments[0].words.slice(1,3).map(w=>[w.start,w.end]),[[20,20.5],[20.5,21]]);
assert.equal(inserted.segments[0].words[1].probability,null);
const empty=editPhrase({duration:10,language:'en',revision:1,segments:[]},'addPhrase',-1);
assert.equal(editPhrase(empty,'insert',0,0,0,{text:'hello world'}).segments[0].text,'hello world');
assert.equal(editPhrase(empty,'deletePhrase',0).segments.length,0);
const hist=new DraftHistory(fixture);hist.commit(edited);assert(hist.dirty);hist.undo();assert(!hist.dirty);hist.redo();assert(hist.dirty);
hist.accept({...hist.document,revision:2});hist.undo();assert.equal(hist.document.revision,2);assert(hist.dirty);hist.redo();assert(!hist.dirty);
assert.throws(()=>validateDraft({...fixture,segments:[{...fixture.segments[0],start:22}]}),/contained/);
const overlap=structuredClone(fixture);overlap.segments[1].words[2].end=37;
assert.throws(()=>editPhrase(overlap,'split',1,3),/overlap/);
console.log('Phrase structure, retained timing, insertion, validation and revision-safe history passed');
class Media extends EventTarget{constructor(){super();this.readyState=1;this.currentTime=0;this.paused=true;}pause(){this.paused=true;}async play(){this.paused=false;}}
(async()=>{
 const a=new Media(),b=new Media(),p=new IntervalPreview([a,b]);
 await p.play(a,2,3);assert.equal(a.currentTime,2);assert(!a.paused);a.currentTime=3;a.dispatchEvent(new Event('timeupdate'));assert(a.paused);assert.equal(p.current,null);
 await p.play(a,1,2);await p.play(b,4,5);assert(a.paused);assert(!b.paused);assert.equal(p.current.audio,b);
 b.dispatchEvent(new Event('error'));assert(b.paused);assert.equal(p.current,null);
 await assert.rejects(p.play(a,3,2),/positive/);
 a.play=async()=>{throw Error('blocked');};await assert.rejects(p.play(a,1,2),/blocked/);assert.equal(p.current,null);
 console.log('Bounded preview, source replacement and playback failures passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
const {adjustPhraseBoundary,phraseBoundaryBounds}=require('../app/static/js/player.js');
const boundaryDoc={duration:30,language:'en',revision:1,segments:[
 {id:1,start:1,end:6,text:'First',words:[word('First',2,5)]},
 {id:2,start:10,end:16,text:'Second',words:[word('Second',11,15)]},
 {id:3,start:20,end:28,text:'Third',words:[word('Third',21,27)]}
]};
let boundaries=adjustPhraseBoundary(boundaryDoc,0,'end',8);
boundaries=adjustPhraseBoundary(boundaries,1,'start',9);
boundaries=adjustPhraseBoundary(boundaries,1,'end',18);
boundaries=adjustPhraseBoundary(boundaries,2,'start',19);
assert.deepEqual(boundaries.segments.map(s=>[s.start,s.end]),[[1,8],[9,18],[19,28]]);
assert.deepEqual(boundaries.segments.flatMap(s=>s.words),boundaryDoc.segments.flatMap(s=>s.words));
assert.equal(adjustPhraseBoundary(boundaries,1,'start',0).segments[1].start,8);
assert.equal(adjustPhraseBoundary(boundaries,1,'end',99).segments[1].end,19);
assert.equal(adjustPhraseBoundary(boundaries,1,'start',14).segments[1].start,11);
assert.equal(adjustPhraseBoundary(boundaries,1,'end',12).segments[1].end,15);
assert.equal(adjustPhraseBoundary(boundaries,0,'start',-5).segments[0].start,0);
assert.equal(adjustPhraseBoundary(boundaries,2,'end',99).segments[2].end,30);
const stacked=new DraftHistory(boundaryDoc);stacked.commit(boundaries);stacked.commit(editPhrase(stacked.document,'insert',1,0,0,{text:'Added',start:9,end:10}));
assert.equal(stacked.document.segments[0].end,8);assert.equal(stacked.document.segments[1].text,'Added Second');assert(stacked.dirty);
console.log('Adjacent boundary handles clamp safely, preserve word timing and accumulate with text edits');
