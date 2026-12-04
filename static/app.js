/* StudyTok — dependency-free mobile UI */
'use strict';
const $ = id => document.getElementById(id);
const state = {unit: null, quiz: null, busy: false};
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
  $('feedSound').textContent = soundOn() ? '🔊' : '🔇';
  $('feedSound').setAttribute('aria-label',soundOn() ? 'Turn off sound effects' : 'Turn on sound effects');
  $('feedSound').setAttribute('title',soundOn() ? 'Sound effects on' : 'Sound effects off');
  $('feedSound').setAttribute('aria-pressed',String(soundOn()));
}
function toggleSounds(){savePref('studytok-sounds',soundOn()?'off':'on');syncExperience();if(soundOn())playSound('flip');}
$('enableMotion').addEventListener('change',e=>{savePref('studytok-motion',e.target.checked?'on':'off');syncExperience();});
$('enableSounds').addEventListener('change',e=>{savePref('studytok-sounds',e.target.checked?'on':'off');syncExperience();if(soundOn())playSound('flip');});
motionQuery.addEventListener?.('change',syncExperience);
document.addEventListener('visibilitychange',()=>document.body.classList.toggle('tab-hidden',document.hidden));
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
  document.querySelectorAll('.view').forEach(el=>el.classList.toggle('active',el.id==='view-'+view));
  document.querySelectorAll('[data-nav]').forEach(el=>el.classList.toggle('active',el.dataset.nav===view || (view==='unit'&&el.dataset.nav==='home')));
  document.body.classList.toggle('in-feed',view==='feed');
  window.scrollTo(0,0);
  if (view==='home') loadUnits();
  if (view==='settings') loadSettings();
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
async function generateFeed(inFeed=false){if(!state.unit||state.busy)return;state.busy=true;status('aiStatus','✨ Creating study cards from your PDF… This may take a moment.','busy');try{const r=await api(`/units/${state.unit.id}/generate-feed`,{method:'POST'});status('aiStatus',`✓ Created ${r.count} cards. Happy studying!`,'success');toast(`✨ ${r.count} study cards ready!`);await openFeed();}catch(e){status('aiStatus',e.message,'error');toast(e.message);}finally{state.busy=false;}}
let feedIndex = -1;
let feedFrame = 0;
function updateFeedPosition(){
  feedFrame = 0;
  const feed=$('feedContainer');
  const slides=feed.querySelectorAll('.feed-slide');
  if (!slides.length || !feed.clientHeight) return;
  const next=Math.min(slides.length-1,Math.max(0,Math.round(feed.scrollTop/feed.clientHeight)));
  if (next===feedIndex) return;
  slides.forEach((slide,i)=>slide.classList.toggle('is-active',i===next));
  $('feedProgressFill').style.width=`${((next+1)/slides.length)*100}%`;
  document.querySelector('.feed-progress').setAttribute('aria-valuenow',String(Math.round(((next+1)/slides.length)*100)));
  if (feedIndex>=0 && document.body.classList.contains('in-feed')) playSound('swipe');
  feedIndex=next;
}
$('feedContainer').addEventListener('scroll',()=>{
  if (!feedFrame) feedFrame=requestAnimationFrame(updateFeedPosition);
},{passive:true});
async function openFeed(){
 if(!state.unit)return;
 showView('feed');$('feedTitle').textContent=state.unit.name;
 try{
   const cards=await api(`/units/${state.unit.id}/feed`);
   $('feedEmpty').classList.toggle('hidden',cards.length>0);
   document.querySelector('.feed-hint').classList.toggle('hidden',!cards.length);
   $('feedContainer').innerHTML=cards.map((c,i)=>{
     const flip=c.type==='flashcard';
     const art=flip ? `<div class="visual-cover">${renderVisual({visual:{kind:'abstract'}})}</div><div class="visual-reveal">${renderVisual(c)}</div>` : renderVisual(c);
     const tag=({flashcard:'↔ Flashcard',key_point:'✦ Key point',definition:'◈ Definition',did_you_know:'⚡ Did you know?'})[c.type]||'✦ Study note';
     return `<div class="feed-slide"><div class="study-card ${flip?'flippable':''}" role="${flip?'button':'group'}" tabindex="${flip?'0':'-1'}" ${flip?'aria-label="Flashcard: tap to reveal answer" aria-expanded="false"':''}><span class="card-tag">${tag}</span>${art}<div class="card-front">${esc(c.front)}</div><div class="card-back">${esc(c.back)}</div>${c.extra?`<div class="card-extra">${esc(c.extra)}</div>`:''}${flip?'<div class="flip-hint">TAP TO REVEAL ANSWER ↗</div>':''}</div><div class="slide-count">${i+1} / ${cards.length}</div></div>`;
   }).join('');
   document.querySelectorAll('.flippable').forEach(el=>{
     el.onclick=()=>{el.classList.toggle('flipped');const revealed=el.classList.contains('flipped');el.setAttribute('aria-expanded',String(revealed));el.setAttribute('aria-label',revealed?'Flashcard: answer shown, tap to hide':'Flashcard: tap to reveal answer');playSound('flip');};
     el.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();el.click();}};
   });
   $('feedContainer').scrollTop=0;
   feedIndex=-1;
   $('feedProgressFill').style.width='0';
   document.querySelector('.feed-progress').setAttribute('aria-valuenow','0');
   updateFeedPosition();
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
$('unitName').addEventListener('keydown',e=>{if(e.key==='Enter')createUnit();});
refreshKeyStatus();loadUnits();
