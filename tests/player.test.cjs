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
