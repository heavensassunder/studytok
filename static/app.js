/* StudyTok — dependency-free mobile UI */
'use strict';
const $ = id => document.getElementById(id);
const state = {unit: null, quiz: null, busy: false, savedMode: false, demoMode: false, historyOrigin: false, askCard: null, askToken: 0};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Per-browser preferences: silent by default; respect system reduced-motion by default.
const motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
const pref = key => {try{return localStorage.getItem(key);}catch{return null;}};
const savePref = (key, value) => {try{localStorage.setItem(key,value);}catch{/* private browsing */}};
const soundOn = () => pref('studytok-sounds') === 'on';
const motionOn = () => pref('studytok-motion') === 'on' || (pref('studytok-motion') === null && !motionQuery.matches);
let audioContext = null;
function playSound(kind) {
  if (!soundOn() || document.hidden) return;
  const Audio = window.AudioContext || window.webkitAudioContext;
  if (!Audio) return;
  try {
    audioContext ||= new Audio();
    if (audioContext.state === 'suspended') audioContext.resume().catch(() => {});
    const now = audioContext.currentTime;
    const tones = kind === 'correct' ? [510,760] : kind === 'wrong' ? [290,220] :
                  kind === 'reveal' ? [360,480,650] : kind === 'pop' ? [570] :
                  kind === 'flip' ? [420,620] : [350,470];
    tones.forEach((frequency,i) => {
      const osc = audioContext.createOscillator();
      const gain = audioContext.createGain();
      osc.type = 'sine'; osc.frequency.setValueAtTime(frequency,now+i*.055);
      gain.gain.setValueAtTime(.0001,now+i*.055);
      gain.gain.exponentialRampToValueAtTime(.028,now+i*.065);
      gain.gain.exponentialRampToValueAtTime(.0001,now+i*.16);
      osc.connect(gain); gain.connect(audioContext.destination);
      osc.start(now+i*.055); osc.stop(now+i*.17);
    });
  } catch { /* no audio support: study content still works */ }
}
function syncExperience(){
  document.body.classList.toggle('reduce-motion', !motionOn());
  $('enableMotion').checked = motionOn();
  $('enableSounds').checked = soundOn();
  $('enableMusic').checked = pref('studytok-music') === 'on';
  $('musicStyle').value = pref('studytok-music-style') === 'pulse' ? 'pulse' : 'calm';
  $('musicVolume').value = pref('studytok-music-volume') ?? '30';
  $('feedSound').textContent = soundOn() ? '🔊' : '🔇';
  $('feedSound').setAttribute('aria-label',soundOn() ? 'Turn off sound effects' : 'Turn on sound effects');
  $('feedSound').setAttribute('title',soundOn() ? 'Sound effects on' : 'Sound effects off');
  $('feedSound').setAttribute('aria-pressed',String(soundOn()));
  $('feedMusic').textContent = pref('studytok-music') === 'on' ? '♫' : '♪';
  $('feedMusic').setAttribute('aria-pressed',String(pref('studytok-music') === 'on'));
  $('feedMusic').setAttribute('aria-label',pref('studytok-music') === 'on' ? 'Turn off ambient music' : 'Turn on ambient music');
  $('feedMusic').setAttribute('title',pref('studytok-music') === 'on' ? 'Music on' : 'Music off');
}
function toggleSounds(){savePref('studytok-sounds',soundOn()?'off':'on');syncExperience();if(soundOn())playSound('flip');}
function toggleMusic(){savePref('studytok-music',pref('studytok-music')==='on'?'off':'on');syncExperience();updateMusic();}
$('enableMotion').addEventListener('change',e=>{savePref('studytok-motion',e.target.checked?'on':'off');syncExperience();refreshScenePlayback();});
$('enableSounds').addEventListener('change',e=>{savePref('studytok-sounds',e.target.checked?'on':'off');syncExperience();if(soundOn())playSound('flip');});
motionQuery.addEventListener?.('change',()=>{syncExperience();refreshScenePlayback();});
document.addEventListener('visibilitychange',()=>{document.body.classList.toggle('tab-hidden',document.hidden);refreshScenePlayback();updateMusic();});
syncExperience();

async function api(path, options = {}) {
  let response;
  try { response = await fetch('/api' + path, options); }
  catch { throw new Error('Could not connect to StudyTok. Check that the server is running.'); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${response.status})`);
  return data;
}
const jsonOptions = (method, body) => ({method, headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
function status(id, message, kind='') {const el=$(id); el.textContent=message; el.className='status '+kind;}
let toastTimer;
function toast(message) { const el=$('toast'); el.textContent=message; el.classList.remove('hidden'); clearTimeout(toastTimer); toastTimer=setTimeout(()=>el.classList.add('hidden'),3500); }
function showView(view) {
  if(view!=='feed'&&document.body.classList.contains('in-feed'))saveHistoryPosition(feedIndex);
  document.querySelectorAll('.view').forEach(el=>el.classList.toggle('active',el.id==='view-'+view));
  document.querySelectorAll('[data-nav]').forEach(el=>el.classList.toggle('active',el.dataset.nav===(view==='feed'?(state.savedMode?'saved':state.historyOrigin?'history':'feed'):view) || (view==='unit'&&el.dataset.nav==='home')));
  document.body.classList.toggle('in-feed',view==='feed');
  if (view!=='feed') stopScene();
  updateMusic();
  window.scrollTo(0,0);
  if (view==='home') loadUnits();
  if (view==='settings') loadSettings();
  if (view==='saved') loadSaved();
  if (view==='history') loadHistory();
}
function navTo(view){
  if (view==='feed') {if (!state.unit) {toast('Open a unit first to see its feed.');return;} openFeed();return;}
  if (view==='quiz') {if (!state.unit) {toast('Open a unit first to take a quiz.');return;} openQuiz();return;}
  showView(view);
}
async function refreshKeyStatus(){try{const keys=await api('/keys'); const active=keys.filter(k=>k.status==='active').length; $('keyStatus').textContent=active?`✦ ${active} AI key${active>1?'s':''}`:'◇ No AI key';}catch{$('keyStatus').textContent='Offline';}}
async function loadUnits(){
 try {const units=await api('/units'); $('unitsEmpty').classList.toggle('hidden',units.length>0);
 $('unitsList').innerHTML=units.map(u=>`<div class="unit-tile" role="button" tabindex="0" data-unit="${u.id}"><div class="unit-icon">📚</div><div class="unit-info"><strong>${esc(u.name)}</strong><small>${u.doc_count} PDF${u.doc_count!==1?'s':''} · ${u.card_count} cards${u.description?' · '+esc(u.description):''}</small></div><span class="unit-arrow">›</span></div>`).join('');
 document.querySelectorAll('[data-unit]').forEach(el=>{el.onclick=()=>openUnit(Number(el.dataset.unit),units);el.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();el.click();}};});
 }catch(e){toast(e.message);}
}
async function createUnit(){const name=$('unitName').value.trim();if(!name){toast('Give your unit a name.');return;}try{const u=await api('/units',jsonOptions('POST',{name,description:$('unitDesc').value.trim()}));$('unitName').value='';$('unitDesc').value='';state.unit=u;await openUnit(u.id,[u]);toast('Unit created! Upload a PDF to get started.');}catch(e){toast(e.message);}}
async function openUnit(id,units){
 const u=(units||await api('/units')).find(x=>x.id===id);if(!u){toast('Unit not found.');return;}state.unit=u;state.quiz=null;
 $('unitTitle').textContent=u.name;$('unitDescText').textContent=u.description||'Your study space';
 status('aiStatus','');status('uploadStatus','');showView('unit');await loadDocs();
}
async function loadDocs(){if(!state.unit)return;try{const docs=await api(`/units/${state.unit.id}/documents`);$('docsList').innerHTML=docs.map(d=>`<div class="doc-item"><span>📄</span><div class="doc-info"><strong>${esc(d.filename)}</strong><small>${d.pages} page${d.pages!==1?'s':''} · ${Math.round(d.size/1024)} KB · ${d.char_count.toLocaleString()} characters</small></div><button class="icon-btn" title="Delete PDF" data-doc="${d.id}">✕</button></div>`).join('')||'<p class="muted small">No PDFs yet. Upload one below.</p>';document.querySelectorAll('[data-doc]').forEach(el=>el.onclick=()=>deleteDoc(Number(el.dataset.doc)));}catch(e){toast(e.message);}}
$('pdfInput').addEventListener('change',async e=>{const file=e.target.files[0];if(!file||!state.unit)return;if(!file.name.toLowerCase().endsWith('.pdf')){status('uploadStatus','Please select a PDF.','error');return;} const fd=new FormData();fd.append('file',file);status('uploadStatus',`Reading ${file.name}…`,'busy');try{const d=await api(`/units/${state.unit.id}/documents`,{method:'POST',body:fd});status('uploadStatus',`✓ Uploaded ${d.filename} (${d.pages} pages)`,'success');await loadDocs();}catch(err){status('uploadStatus',err.message,'error');}e.target.value='';});
async function deleteDoc(id){if(!confirm('Delete this PDF? Existing AI cards and quizzes will remain until regenerated.'))return;try{await api(`/documents/${id}`,{method:'DELETE'});await loadDocs();toast('PDF removed.');}catch(e){toast(e.message);}}
async function deleteCurrentUnit(){if(!state.unit||!confirm(`Delete "${state.unit.name}" and all its PDFs, cards and quizzes? This cannot be undone.`))return;try{await api(`/units/${state.unit.id}`,{method:'DELETE'});state.unit=null;state.quiz=null;showView('home');toast('Unit deleted.');}catch(e){toast(e.message);}}
async function generateFeed(inFeed=false){
 if(!state.unit||state.busy)return;
 state.busy=true;
 status('aiStatus','✨ Finding new concepts in your PDF pages…','busy');
 try{
   const r=await api(`/units/${state.unit.id}/generate-feed`,{method:'POST'});
   if(!r.count){
     const message=`No new cards found in this section (${r.duplicates_skipped} repeats skipped). Try another PDF or review your history.`;
     status('aiStatus',message,'success');toast(message);
     return;
   }
   status('aiStatus',`✓ Added ${r.count} new cards. ${r.total} total in history.`,'success');
   toast(`✨ ${r.count} new cards added!`);
   if(document.body.classList.contains('in-feed'))saveHistoryPosition(feedIndex);
   await openFeed(state.historyOrigin);
 }catch(e){status('aiStatus',e.message,'error');toast(e.message);}
 finally{state.busy=false;}
}
async function loadHistory(){
 try{
   await progressQueue;
   const units=await api('/history');
   $('historyEmpty').classList.toggle('hidden',!!units.length);
   $('historyList').innerHTML=units.map(u=>`<article class="history-unit"><h3>📚 ${esc(u.name)}</h3><p>${u.count} card${u.count===1?'':'s'} · ${!u.count?'No cards yet':u.next_index>=u.count?'All caught up':`Next: ${u.next_index+1} of ${u.count}`}</p><div class="row"><button class="btn primary" type="button" data-history-unit="${u.id}" ${u.count?'':'disabled'}>${u.next_index>=u.count&&u.count?'View finished history':'▶ Continue'}</button></div></article>`).join('');
   document.querySelectorAll('[data-history-unit]').forEach(button=>button.onclick=()=>openHistoryUnit(Number(button.dataset.historyUnit)));
 }catch(e){toast(e.message);}
}
async function openHistoryUnit(id){
 try{
   const units=await api('/units');
   const unit=units.find(u=>u.id===id);
   if(!unit)throw new Error('Unit not found');
   state.unit=unit;state.quiz=null;
   await openFeed(true);
 }catch(e){toast(e.message);}
}
let progressQueue=Promise.resolve();
let historySaveWarned=false;
function saveHistoryPosition(index){
 if(state.savedMode||state.demoMode||!state.unit||index<0||index>=feedCards.length)return;
 const card=feedCards[index], unitId=state.unit.id;
 // Serialize writes so quick swipes cannot let an older request overwrite the latest position.
 progressQueue=progressQueue.catch(()=>{}).then(()=>api(`/units/${unitId}/history`,jsonOptions('PUT',{last_viewed_id:card.id}))).then(()=>{historySaveWarned=false;}).catch(()=>{if(!historySaveWarned){toast('Could not save your history position. Check the server.');historySaveWarned=true;}});
}
let feedIndex = -1;
let feedFrame = 0;
let feedCards = [];
let sceneTimer = null;
let showState = null;
let showXP = Number(pref('studytok-show-xp')) || 0;
let showStreak = Number(pref('studytok-show-streak')) || 0;
let demoXP=0, demoStreak=0, demoRewards=new Set();
let showRewards = {};
try {showRewards=JSON.parse(pref('studytok-show-rewards')||'{}')||{};}catch{showRewards={};}
function stopScene(){clearTimeout(sceneTimer);sceneTimer=null;}
function reward(card,kind,points){
  if(state.demoMode){if(demoRewards.has(kind))return false;demoRewards.add(kind);demoXP+=points;return true;}
  const key=`${card.unit_id}:${card.front.slice(0,100)}:${card.back.slice(0,100)}:${kind}`;
  if(showRewards[key])return false;
  showRewards[key]=true;
  // Limit localStorage use; rewards are light motivation, not a high-stakes record.
  const keys=Object.keys(showRewards);
  if(keys.length>500)delete showRewards[keys[0]];
  savePref('studytok-show-rewards',JSON.stringify(showRewards));
  showXP+=points;savePref('studytok-show-xp',String(showXP));
  return true;
}
function updateShowHud(){
  document.querySelectorAll('.show-xp').forEach(el=>el.textContent=`⚡ ${state.demoMode?demoXP:showXP}`);
  document.querySelectorAll('.show-streak').forEach(el=>el.textContent=`🔥 ${state.demoMode?demoStreak:showStreak}`);
}
function isCurrent(session){return showState===session && session.slide.isConnected && session.slide.classList.contains('is-active') && !document.hidden && document.body.classList.contains('in-feed') && $('askOverlay').classList.contains('hidden');}
function showCaption(session,text){session.slide.querySelector('.show-caption').textContent=text;}
function beginExplanation(session){
  if(!isCurrent(session))return;
  stopScene();session.phase='play';
  const stage=session.slide.querySelector('.show-stage');
  stage.dataset.phase='play';
  session.slide.querySelector('.show-predict').classList.add('hidden');
  session.slide.querySelector('.show-end').classList.add('hidden');
  const beats=session.card.scene;
  function beat(i){
    if(!isCurrent(session))return;
    stage.dataset.beat=String(i);
    stage.querySelector('.script-cue').textContent=beats[i].text;
    stage.querySelectorAll('.script-steps i').forEach((bar,j)=>bar.classList.toggle('done',j<=i));
    showCaption(session,beats[i].text);
    if(i===1)playSound('pop');
    if(i===2)playSound('reveal');
    if(!motionOn()){if(i===0)beat(3);else finishExplanation(session);return;}
    sceneTimer=setTimeout(()=>i===3?finishExplanation(session):beat(i+1),1800);
  }
  beat(0);
}
function finishExplanation(session){
  if(!isCurrent(session))return;
  stopScene();session.phase='done';
  session.slide.querySelector('.show-stage').dataset.phase='done';
  showCaption(session,session.card.front);
  session.slide.querySelector('.show-end').classList.remove('hidden');
}
function enterPrediction(session){
  if(!isCurrent(session))return;
  const prediction=session.card.prediction;
  if(!prediction){beginExplanation(session);return;}
  session.phase='predict';
  session.slide.querySelector('.show-stage').dataset.phase='predict';
  session.slide.querySelector('.show-predict').classList.remove('hidden');
  showCaption(session,prediction.question);
}
function playScene(slide){
  stopScene();
  if(!slide || document.hidden || !document.body.classList.contains('in-feed') || !$('askOverlay').classList.contains('hidden'))return;
  if(!slide.classList.contains('show-slide'))return;
  if(showState?.slide===slide){
    if(showState.phase==='done'||showState.phase==='predict')return;
    if(showState.phase==='play'){beginExplanation(showState);return;}
  }
  const card=feedCards[feedIndex];
  if(!card)return;
  const session={slide,card,phase:'hook'};
  showState=session;
  const stage=slide.querySelector('.show-stage');
  stage.dataset.phase='hook';stage.dataset.beat='-1';
  stage.querySelectorAll('.script-steps i').forEach(bar=>bar.classList.remove('done'));
  slide.querySelector('.show-end').classList.add('hidden');
  slide.querySelector('.show-predict').classList.add('hidden');
  slide.querySelectorAll('.show-choice').forEach(button=>{button.disabled=false;button.classList.remove('correct','wrong');});
  showCaption(session,card.hook||card.prediction?.question||'Take a guess, then watch Professor Stick explain.');
  updateShowHud();
  sceneTimer=setTimeout(()=>enterPrediction(session),motionOn()?1300:0);
}
function refreshScenePlayback(){
  stopScene();
  if(document.body.classList.contains('in-feed')&&!document.hidden&&$('askOverlay').classList.contains('hidden'))
    playScene($('feedContainer').querySelector('.feed-slide.is-active'));
}
function selectPrediction(button){
  const session=showState, slide=button.closest('.feed-slide');
  if(!session||session.slide!==slide||!isCurrent(session)||session.phase!=='predict')return;
  const correct=session.card.prediction.correct_index;
  const chosen=Number(button.dataset.choice);
  slide.querySelectorAll('.show-choice').forEach((btn,i)=>{btn.disabled=true;if(i===correct)btn.classList.add('correct');else if(i===chosen)btn.classList.add('wrong');});
  session.phase='feedback';
  if(chosen===correct){
    if(reward(session.card,'guess',5)){
      if(state.demoMode)demoStreak++;
      else{showStreak++;savePref('studytok-show-streak',String(showStreak));}
    }
    playSound('correct');showCaption(session,'Exactly! Watch why.');
  }else{
    if(state.demoMode)demoStreak=0;
    else{showStreak=0;savePref('studytok-show-streak','0');}
    playSound('wrong');showCaption(session,'Not quite. Let’s draw the answer.');
  }
  updateShowHud();
  sceneTimer=setTimeout(()=>beginExplanation(session),motionOn()?750:0);
}
function replayShow(button){
  const session=showState;
  if(session?.slide!==button.closest('.feed-slide')||!isCurrent(session)||session.phase!=='done')return;
  beginExplanation(session); // No repeat XP, no extra Gemini call.
}
function gotIt(button){
  const session=showState;
  if(session?.slide!==button.closest('.feed-slide')||!isCurrent(session)||session.phase!=='done')return;
  if(reward(session.card,'learned',10)){playSound('correct');updateShowHud();}
  nextShowCard();
}
function nextShowCard(){
  stopScene();
  const feed=$('feedContainer');
  if(state.demoMode&&feedIndex>=feedCards.length-1){
    toast(`Class dismissed! ⚡ ${demoXP} XP · 🔥 ${demoStreak} streak`);return;
  }
  if(state.savedMode&&feedIndex>=feedCards.length-1){toast('End of saved concepts. Swipe back to review.');return;}
  if(feedIndex<0||feedIndex>=feedCards.length)return;
  saveHistoryPosition(feedIndex);
  showState=null;
  feed.scrollTo({top:(feedIndex+1)*feed.clientHeight,behavior:motionOn()?'smooth':'instant'});
}
async function restartHistory(){
 if(!state.unit||state.savedMode||state.demoMode)return;
 try{
   await progressQueue;
   await api(`/units/${state.unit.id}/history`,jsonOptions('PUT',{last_viewed_id:null}));
   await renderFeed(feedCards,0);
 }catch(e){toast(e.message);}
}
function updateFeedPosition(){
  feedFrame=0;
  const feed=$('feedContainer');
  const slides=feed.querySelectorAll('.feed-slide');
  if(!slides.length||!feed.clientHeight)return;
  const next=Math.min(slides.length-1,Math.max(0,Math.round(feed.scrollTop/feed.clientHeight)));
  if(next===feedIndex)return;
  if(feedIndex>=0)saveHistoryPosition(feedIndex);
  slides.forEach((slide,i)=>slide.classList.toggle('is-active',i===next));
  $('feedProgressFill').style.width=`${((next+1)/slides.length)*100}%`;
  document.querySelector('.feed-progress').setAttribute('aria-valuenow',String(Math.round(((next+1)/slides.length)*100)));
  if(feedIndex>=0&&document.body.classList.contains('in-feed'))playSound('swipe');
  feedIndex=next;showState=null;playScene(slides[next]);
}
$('feedContainer').addEventListener('scroll',()=>{if(!feedFrame)feedFrame=requestAnimationFrame(updateFeedPosition);},{passive:true});
function backFromFeed(){showView(state.demoMode?'home':state.savedMode?'saved':state.historyOrigin?'history':'unit');}
function openDemo(){
  state.demoMode=true;state.savedMode=false;
  demoXP=0;demoStreak=0;demoRewards=new Set();
  showView('feed');$('feedTitle').textContent='Sample lesson';
  $('feedRegenerate').classList.add('hidden');
  renderFeed([{id:0,unit_id:0,type:'key_point',front:'Mitosis creates two identical daughter cells',
    back:'A parent cell divides into two matching daughter cells.',extra:'',
    hook:'How can one cell become two?',
    visual:{kind:'cell_division',labels:['Parent cell','Daughter cells'],caption:'Simplified sketch',icon:'cell'},
    scene:[{action:'enter',text:'Start with one parent cell.'},{action:'draw',text:'The cell divides.'},
           {action:'point',text:'Two daughter cells'},{action:'caption',text:'Two matching daughter cells are formed.'}],
    prediction:{question:'How many daughter cells form?',options:['Two','Four'],correct_index:0}}]);
}
async function openFeed(fromHistory=false){
 if(!state.unit)return;
 state.savedMode=false;state.demoMode=false;state.historyOrigin=fromHistory;
 showView('feed');$('feedTitle').textContent=state.unit.name;
 $('feedRegenerate').classList.remove('hidden');
 try{
   await progressQueue;
   const [cards, progress]=await Promise.all([api(`/units/${state.unit.id}/feed`),api(`/units/${state.unit.id}/history`)]);
   await renderFeed(cards,progress.next_index);
 }catch(e){toast(e.message);}
}
async function openSavedFeed(start=0){
 state.savedMode=true;state.demoMode=false;
 showView('feed');$('feedTitle').textContent='Saved concepts';
 $('feedRegenerate').classList.add('hidden');
 try{await renderFeed(await api('/bookmarks'),start);}catch(e){toast(e.message);}
}
function showCardMarkup(c,i,count){
 const prediction=c.prediction;
 const question=prediction ? `<div class="show-predict hidden"><strong>${esc(prediction.question)}</strong><div class="show-choices">${prediction.options.map((option,j)=>`<button type="button" class="show-choice" data-choice="${j}">${esc(option)}</button>`).join('')}</div><button class="show-watch" type="button" data-watch="true">Skip guess · Watch explanation →</button></div>` : '<div class="show-predict hidden"></div>';
 const topic=state.demoMode?'Sample lesson · no PDF or AI needed':state.savedMode?c.unit_name:state.unit?.name||'Study lesson';
 return `<div class="study-card show-card"><div class="show-head"><span class="show-topic">✦ ${esc(topic)}</span><div class="show-scores"><span class="show-xp">⚡ ${showXP}</span><span class="show-streak">🔥 ${showStreak}</span></div></div>${renderScene(c)}<p class="show-caption" aria-live="polite"></p>${question}<div class="show-end hidden"><strong>✦ The takeaway</strong><p>${esc(c.front)}${c.back?' — '+esc(c.back):''}</p><div class="row"><button class="btn" type="button" data-replay-show="true">↻ Again</button><button class="btn show-got" type="button" data-got-it="true">Got it · Next ›</button></div></div><button class="show-skip" type="button" data-next-show="true">Skip card ›</button></div>`;
}
function legacyCardMarkup(c){
 const flip=c.type==='flashcard';
 const art=flip?`<div class="visual-cover">${renderVisual({visual:{kind:'abstract'}})}</div><div class="visual-reveal">${renderVisual(c)}</div>`:renderVisual(c);
 const tag=({flashcard:'↔ Flashcard',key_point:'✦ Key point',definition:'◈ Definition',did_you_know:'⚡ Did you know?'})[c.type]||'✦ Study note';
 return `<div class="study-card ${flip?'flippable':''}" role="${flip?'button':'group'}" tabindex="${flip?'0':'-1'}" ${flip?'aria-label="Flashcard: tap to reveal answer" aria-expanded="false"':''}><span class="card-tag">${tag}${state.savedMode?' · '+esc(c.unit_name):''}</span>${art}<div class="card-front">${esc(c.front)}</div><div class="card-back">${esc(c.back)}</div>${c.extra?`<div class="card-extra">${esc(c.extra)}</div>`:''}${flip?'<div class="flip-hint">TAP TO REVEAL ANSWER ↗</div>':''}</div>`;
}
async function renderFeed(cards,start=0){
 stopScene();showState=null;feedCards=cards;
 $('feedEmpty').classList.toggle('hidden',cards.length>0);
 $('feedEmpty').innerHTML=state.savedMode?'No saved concepts yet. Bookmark a card from a unit feed.':'No cards yet. Go back and tap <b>Generate Feed</b>.';
 document.querySelector('.feed-hint').classList.toggle('hidden',!cards.length);
 document.querySelector('.feed-hint').textContent=cards.some(c=>Array.isArray(c.scene)&&c.scene.length===4)?'👆 Swipe • Guess first • Or tap Skip':'👆 Swipe up / down • Tap a flashcard to flip';
 $('feedContainer').innerHTML=cards.map((c,i)=>{
   const show=Array.isArray(c.scene)&&c.scene.length===4&&c.visual?.kind!=='abstract';
   const saved=state.savedMode||!!c.bookmark_id;
   return `<div class="feed-slide ${show?'show-slide':''}">${show?showCardMarkup(c,i,cards.length):legacyCardMarkup(c)}${state.demoMode?'':`<button class="ask-card-btn" type="button" data-ask-card="${i}" aria-label="Ask about this concept">✦ Ask</button><button class="bookmark-toggle" type="button" data-bookmark="${i}" aria-label="${saved?'Remove bookmark':'Bookmark concept'}" aria-pressed="${saved}">${saved?'🔖 Saved':'🔖 Save'}</button>`}<div class="slide-count">${i+1} / ${cards.length}</div></div>`;
 }).join('')+(cards.length&&!state.savedMode&&!state.demoMode?`<div class="feed-slide history-end-slide"><div class="history-end-panel"><div class="graduate">🎓</div><h2>You're all caught up!</h2><p>You've reached the end of this unit's ${cards.length} cards. Your place is saved. Come back after generating more, or start again whenever you like.</p><button class="btn restart" type="button" onclick="restartHistory()">↻ Restart history</button><button class="btn" type="button" onclick="generateFeed(true)">＋ Generate more cards</button></div></div>`:'');
 document.querySelectorAll('.flippable').forEach(el=>{
   el.onclick=()=>{el.classList.toggle('flipped');const revealed=el.classList.contains('flipped');el.setAttribute('aria-expanded',String(revealed));el.setAttribute('aria-label',revealed?'Flashcard: answer shown, tap to hide':'Flashcard: tap to reveal answer');playSound('flip');};
   el.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();el.click();}};
 });
 document.querySelectorAll('[data-bookmark]').forEach(button=>button.onclick=()=>toggleBookmark(button));
 document.querySelectorAll('[data-ask-card]').forEach(button=>button.onclick=()=>openAsk(Number(button.dataset.askCard)));
 document.querySelectorAll('.show-choice').forEach(button=>button.onclick=()=>selectPrediction(button));
 document.querySelectorAll('[data-watch]').forEach(button=>button.onclick=()=>{const session=showState;if(session?.slide===button.closest('.feed-slide')&&session.phase==='predict')beginExplanation(session);});
 document.querySelectorAll('[data-replay-show],.script-replay').forEach(button=>button.onclick=e=>{e.stopPropagation();replayShow(button);});
 document.querySelectorAll('[data-got-it]').forEach(button=>button.onclick=()=>gotIt(button));
 document.querySelectorAll('[data-next-show]').forEach(button=>button.onclick=nextShowCard);
 $('feedContainer').scrollTop=$('feedContainer').clientHeight*Math.min(Math.max(0,start),Math.max(0,cards.length-(state.savedMode||state.demoMode?1:0)));feedIndex=-1;
 $('feedProgressFill').style.width='0';document.querySelector('.feed-progress').setAttribute('aria-valuenow','0');
 updateFeedPosition();
}
async function toggleBookmark(button){
 const card=feedCards[Number(button.dataset.bookmark)];
 if (!card || button.disabled) return;
 button.disabled=true;
 try{
   if (state.savedMode){
     await api(`/bookmarks/${card.id}`,{method:'DELETE'});
     toast('Removed from saved concepts.');
     await openSavedFeed(Number(button.dataset.bookmark));
   } else {
     const saved=!card.bookmark_id;
     const result=await api(`/cards/${card.id}/bookmark`,jsonOptions('PUT',{saved}));
     card.bookmark_id=result.bookmark_id;
     button.textContent=result.saved?'🔖 Saved':'🔖 Save';
     button.setAttribute('aria-pressed',String(result.saved));
     button.setAttribute('aria-label',result.saved?'Remove bookmark':'Bookmark concept');
     toast(result.saved?'Concept saved!':'Bookmark removed.');
   }
 }catch(e){toast(e.message);}finally{button.disabled=false;}
}
async function loadSaved(){
 try{
   const cards=await api('/bookmarks');
   $('savedEmpty').classList.toggle('hidden',!!cards.length);
   $('studySavedButton').classList.toggle('hidden',!cards.length);
   $('savedList').innerHTML=cards.map((c,i)=>`<article class="saved-tile"><span class="saved-unit">${esc(c.unit_name)}</span><h3>${esc(c.front)}</h3><p>${esc(c.back)}</p><div class="row"><button class="btn" type="button" data-study-saved="${i}">▶ Study</button><button class="btn danger" type="button" data-remove-saved="${c.id}" aria-label="Remove saved concept">Remove</button></div></article>`).join('');
   document.querySelectorAll('[data-study-saved]').forEach(b=>b.onclick=()=>openSavedFeed(Number(b.dataset.studySaved)));
   document.querySelectorAll('[data-remove-saved]').forEach(b=>b.onclick=async()=>{try{await api(`/bookmarks/${b.dataset.removeSaved}`,{method:'DELETE'});await loadSaved();}catch(e){toast(e.message);}});
 }catch(e){toast(e.message);}
}
async function generateQuiz(){if(!state.unit||state.busy)return;state.busy=true;status('aiStatus','📝 Creating questions from your PDF…','busy');try{const r=await api(`/units/${state.unit.id}/generate-quiz`,{method:'POST'});state.quiz=r.quiz_id;status('aiStatus',`✓ Created ${r.count} questions!`,'success');await openQuiz();}catch(e){status('aiStatus',e.message,'error');toast(e.message);}finally{state.busy=false;}}
async function openQuiz(){if(!state.unit)return;showView('quiz');try{if(!state.quiz){const qs=await api(`/units/${state.unit.id}/quizzes`);state.quiz=qs[0]?.id||null;}if(!state.quiz){$('quizEmpty').classList.remove('hidden');$('quizList').innerHTML='';$('quizMeta').textContent='';$('quizScore').classList.add('hidden');return;}const quiz=await api(`/quizzes/${state.quiz}`);$('quizEmpty').classList.add('hidden');$('quizMeta').textContent=`${state.unit.name} · ${quiz.questions.length} questions · MCQ + written`;renderQuiz(quiz);}catch(e){toast(e.message);}}
function renderQuiz(quiz){
 $('quizList').innerHTML=quiz.questions.map((q,i)=>{const answered=!!q.answer;return `<div class="question-card" id="question-${q.id}"><div class="q-meta">Question ${i+1} of ${quiz.questions.length} · ${q.type==='mcq'?'Multiple choice':'Written answer'}</div><h3>${esc(q.question)}</h3>${q.type==='mcq'?q.options.map((opt,j)=>`<button class="option ${answered?(opt===q.answer.user_answer?'chosen ':'')+(opt===q.correct_answer?'correct':(opt===q.answer.user_answer?'wrong':'')):''}" data-option="${j}" data-qid="${q.id}" ${answered?'disabled':''}>${'ABCD'[j]||'•'}. ${esc(opt)}</button>`).join(''):`<textarea id="answer-${q.id}" placeholder="Type your answer here…" ${answered?'disabled':''}>${answered?esc(q.answer.user_answer):''}</textarea>${!answered?`<button class="btn secondary" data-submit="${q.id}">Submit Answer →</button>`:''}`}${answered?`<div class="feedback ${q.answer.is_correct?'good':'bad'}"><strong>${q.answer.score}% · ${q.answer.is_correct?'Well done!':'Keep learning'}</strong>${esc(q.answer.feedback)}${q.correct_answer?`<br><br><b>Model answer:</b> ${esc(q.correct_answer)}`:''}</div>`:''}</div>`;}).join('');
 document.querySelectorAll('[data-option]').forEach(el=>el.onclick=()=>submitAnswer(Number(el.dataset.qid),quiz.questions.find(q=>q.id===Number(el.dataset.qid)).options[Number(el.dataset.option)]));
 document.querySelectorAll('[data-submit]').forEach(el=>el.onclick=()=>submitAnswer(Number(el.dataset.submit),$('answer-'+el.dataset.submit).value));
 const done=quiz.questions.filter(q=>q.answer);$('quizScore').classList.toggle('hidden',done.length===0);if(done.length)$('quizScore').textContent=`Progress: ${done.length}/${quiz.questions.length} answered · ${Math.round(done.reduce((s,q)=>s+q.answer.score,0)/done.length)}% average${done.length===quiz.questions.length?' · Quiz complete! 🎉':''}`;
}
async function submitAnswer(id,text){if(state.busy)return;if(!text.trim()){toast('Enter an answer first.');return;}state.busy=true;try{const result=await api(`/quizzes/${state.quiz}/questions/${id}/answer`,jsonOptions('POST',{user_answer:text}));playSound(result.is_correct?'correct':'wrong');await openQuiz();$('question-'+id)?.scrollIntoView({behavior:'smooth',block:'center'});}catch(e){toast(e.message);}finally{state.busy=false;}}
async function loadSettings(){try{const [keys,s]=await Promise.all([api('/keys'),api('/settings')]);$('keysEmpty').classList.toggle('hidden',keys.length>0);$('keysList').innerHTML=keys.map(k=>`<div class="key-item"><span>🔑</span><div class="key-info"><strong>${esc(k.label)}</strong><small>${esc(k.masked)} · ${k.usage_count} calls ${k.last_error?' · '+esc(k.last_error):''}</small><span class="badge ${esc(k.status)}">${esc(k.status)}</span></div><button class="icon-btn" title="Test key" data-test="${k.id}">⚡</button><button class="icon-btn" title="Reset key" data-reset="${k.id}">↻</button><button class="icon-btn" title="Delete key" data-delete-key="${k.id}">✕</button></div>`).join('');document.querySelectorAll('[data-test]').forEach(el=>el.onclick=()=>testKey(Number(el.dataset.test)));document.querySelectorAll('[data-reset]').forEach(el=>el.onclick=()=>resetKey(Number(el.dataset.reset)));document.querySelectorAll('[data-delete-key]').forEach(el=>el.onclick=()=>deleteKey(Number(el.dataset.deleteKey)));$('modelSelect').value=s.model;$('autoRotate').checked=s.auto_rotate;await refreshKeyStatus();}catch(e){toast(e.message);}}
async function addKey(){const key=$('keyInput').value.trim();if(!key){status('keyStatusMsg','Paste a key first.','error');return;}try{await api('/keys',jsonOptions('POST',{api_key:key,label:$('keyLabel').value.trim()}));$('keyInput').value='';$('keyLabel').value='';status('keyStatusMsg','Key added. Tap ⚡ to test it.','success');await loadSettings();}catch(e){status('keyStatusMsg',e.message,'error');}}
async function deleteKey(id){if(!confirm('Remove this Gemini key?'))return;try{await api(`/keys/${id}`,{method:'DELETE'});await loadSettings();}catch(e){toast(e.message);}}
async function testKey(id){toast('Testing key…');try{const r=await api(`/keys/${id}/test`,{method:'POST'});toast(r.message);await loadSettings();}catch(e){toast(e.message);}}
async function resetKey(id){try{await api(`/keys/${id}/reset`,{method:'POST'});await loadSettings();toast('Key reset.');}catch(e){toast(e.message);}}
async function resetAllKeys(){try{await api('/keys/reset-all',{method:'POST'});await loadSettings();toast('Exhausted keys reset.');}catch(e){toast(e.message);}}
async function saveSettings(){try{await api('/settings',jsonOptions('PUT',{model:$('modelSelect').value,auto_rotate:$('autoRotate').checked}));status('settingsStatus','Settings saved!','success');}catch(e){status('settingsStatus',e.message,'error');}}
// Lightweight procedural ambient music; independent of short SFX and off by default.
let musicTimer=null;
let musicStep=0;
function stopMusic(){clearInterval(musicTimer);musicTimer=null;}
function musicNote(){
  const style=pref('studytok-music-style')==='pulse'?'pulse':'calm';
  const Audio=window.AudioContext || window.webkitAudioContext;
  if (!Audio) return;
  try{
    audioContext ||= new Audio();
    if (audioContext.state==='suspended') audioContext.resume().catch(()=>{});
    const now=audioContext.currentTime;
    const volume=Math.max(0,Math.min(100,Number(pref('studytok-music-volume')??30)))/100;
    if (!volume) return;
    const chord=style==='pulse'?[110,165]:[196,246.94,293.66];
    const frequency=chord[musicStep++%chord.length];
    const osc=audioContext.createOscillator(), gain=audioContext.createGain();
    osc.type='sine';osc.frequency.value=frequency;
    gain.gain.setValueAtTime(.0001,now);
    gain.gain.linearRampToValueAtTime(volume*.014,now+.25);
    gain.gain.exponentialRampToValueAtTime(.0001,now+(style==='pulse'?1.1:2.8));
    osc.connect(gain);gain.connect(audioContext.destination);
    osc.start(now);osc.stop(now+(style==='pulse'?1.12:2.82));
  }catch{/* unsupported browser */}
}
function updateMusic(){
  const shouldPlay=pref('studytok-music')==='on' && !document.hidden &&
      document.body.classList.contains('in-feed') && $('askOverlay').classList.contains('hidden');
  if (!shouldPlay){stopMusic();return;}
  if (musicTimer) return;
  musicNote();musicTimer=setInterval(musicNote,1700);
}
$('enableMusic').addEventListener('change',e=>{savePref('studytok-music',e.target.checked?'on':'off');syncExperience();updateMusic();});
$('musicStyle').addEventListener('change',e=>{savePref('studytok-music-style',e.target.value);stopMusic();updateMusic();});
$('musicVolume').addEventListener('input',e=>{savePref('studytok-music-volume',e.target.value);});

// Ask a card from the PDF pages, not from the card text alone.
function openAsk(index){
  const card=feedCards[index];if(!card)return;
  state.askCard={id:card.id, source:state.savedMode?'saved':'feed'};
  state.askTrigger=document.activeElement;
  state.askToken++;
  $('askConcept').textContent=card.front;
  $('askQuestion').value='';$('askResult').replaceChildren();$('askSubmit').disabled=false;
  $('askOverlay').classList.remove('hidden');
  stopScene();updateMusic();
  setDifficulty(pref('studytok-difficulty')||'normal');
  $('askQuestion').focus();
}
function closeAsk(){
  state.askToken++;state.askCard=null;
  $('askOverlay').classList.add('hidden');
  if(state.askTrigger?.isConnected)state.askTrigger.focus();
  refreshScenePlayback();updateMusic();
}
function setDifficulty(level){
  const selected=['eli5','normal','exam'].includes(level)?level:'normal';
  savePref('studytok-difficulty',selected);
  document.querySelectorAll('[data-difficulty]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.difficulty===selected)));
}
document.querySelectorAll('[data-difficulty]').forEach(button=>button.onclick=()=>setDifficulty(button.dataset.difficulty));
$('askOverlay').addEventListener('click',e=>{if(e.target===$('askOverlay'))closeAsk();});
document.addEventListener('keydown',e=>{
  if($('askOverlay').classList.contains('hidden'))return;
  if(e.key==='Escape'){closeAsk();return;}
  if(e.key!=='Tab')return;
  const focusable=[...$('askOverlay').querySelectorAll('button:not(:disabled),textarea:not(:disabled)')];
  if(!focusable.length)return;
  if(e.shiftKey&&document.activeElement===focusable[0]){e.preventDefault();focusable.at(-1).focus();}
  else if(!e.shiftKey&&document.activeElement===focusable.at(-1)){e.preventDefault();focusable[0].focus();}
});
async function askFollowup(quickQuestion){
  if (!state.askCard || $('askSubmit').disabled) return;
  const question=(quickQuestion||$('askQuestion').value).trim();
  if (!question){$('askQuestion').focus();toast('Ask a question first.');return;}
  const token=++state.askToken;
  $('askSubmit').disabled=true;
  $('askResult').textContent='Finding relevant PDF pages and asking Gemini…';
  try{
    const difficulty=document.querySelector('[data-difficulty][aria-pressed="true"]').dataset.difficulty;
    const result=await api('/ask',jsonOptions('POST',{source:state.askCard.source,card_id:state.askCard.id,question,difficulty}));
    if (token!==state.askToken)return;
    const sources=result.sources.map(src=>`<li>📄 <a href="/api/documents/${Number(src.document_id)}/file#page=${Number(src.page)}" target="_blank" rel="noopener">${esc(src.filename)} · page ${Number(src.page)}</a></li>`).join('');
    $('askResult').innerHTML=`<p>${esc(result.answer)}</p>${sources?`<strong>From your PDF:</strong><ul>${sources}</ul>`:''}`;
  }catch(e){if(token===state.askToken)$('askResult').textContent=e.message;}
  finally{if(token===state.askToken)$('askSubmit').disabled=false;}
}
$('unitName').addEventListener('keydown',e=>{if(e.key==='Enter')createUnit();});
refreshKeyStatus();loadUnits();
