/* StudyTok's small, fixed visual vocabulary. AI supplies labels only — never markup. */
'use strict';
const visualEsc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const visualKinds = new Set(['abstract','flow','cycle','compare','orbit','cell_division','character','graph']);
const visualLabel = label => visualEsc(String(label ?? '').slice(0, 36));
// Tiny original SVG sticker sprites, bundled in code: no downloads or licence ambiguity.
const stickerPaths = {
  atom: '<circle cx="32" cy="32" r="5"/><ellipse cx="32" cy="32" rx="25" ry="10"/><ellipse cx="32" cy="32" rx="25" ry="10" transform="rotate(60 32 32)"/><ellipse cx="32" cy="32" rx="25" ry="10" transform="rotate(120 32 32)"/>',
  flask: '<path d="M25 7h14M28 7v20L13 52q-2 5 4 5h30q6 0 4-5L36 27V7M19 44h26"/><circle cx="27" cy="49" r="2"/>',
  cell: '<circle cx="32" cy="32" r="25"/><path d="M19 23q4-10 12-6m14 19q-3 12-14 14"/><circle cx="32" cy="32" r="9"/><circle cx="28" cy="30" r="2"/>',
  bolt: '<path d="M37 5L15 35h17l-5 24 23-33H33z"/>',
  book: '<path d="M32 13Q17 5 8 11v40q12-5 24 3 12-8 24-3V11q-9-6-24 2zm0 0v41M15 22q8-3 13 1m9 0q5-4 12-1"/>',
  planet: '<circle cx="32" cy="31" r="17"/><path d="M12 42Q2 52 24 48q28-5 36-18 4-8-6-8"/><circle cx="25" cy="25" r="2"/>',
  spark: '<path d="M32 5l5 20 20 7-20 6-5 20-7-20-19-6 19-7z"/>'
};
function renderSticker(icon){
  if (!Object.hasOwn(stickerPaths, icon)) return '';
  return `<span class="scene-sticker" aria-hidden="true"><svg viewBox="0 0 64 64" focusable="false">${stickerPaths[icon]}</svg></span>`;
}

const node = (label, i) => `<div class="scene-step" style="--step:${i}"><div class="scene-bubble">${i+1}</div><span>${visualLabel(label)}</span></div>`;
function renderVisual(card) {
  const raw = card?.visual || {};
  const labels = Array.isArray(raw.labels) ? raw.labels.filter(x => typeof x === 'string').slice(0, 4) : [];
  let kind = visualKinds.has(raw.kind) ? raw.kind : 'abstract';
  const needs = {flow:2, cycle:2, compare:2, orbit:2, cell_division:2, character:1, graph:2};
  if (labels.length < (needs[kind] || 0)) kind = 'abstract';
  let scene = '';
  switch (kind) {
    case 'flow':
      scene = `<div class="scene-flow"><div class="flow-rail"></div>${labels.map(node).join('')}</div>`;
      break;
    case 'cycle':
      scene = `<div class="scene-cycle"><div class="cycle-ring">↻</div>${labels.map(node).join('')}</div>`;
      break;
    case 'compare':
      scene = `<div class="scene-compare"><div class="compare-half"><span class="compare-shape">◯</span><b>${visualLabel(labels[0])}</b></div><span class="compare-vs">vs</span><div class="compare-half"><span class="compare-shape second">◇</span><b>${visualLabel(labels[1])}</b></div></div>`;
      break;
    case 'orbit':
      scene = `<div class="scene-orbit"><div class="orbit-core">${visualLabel(labels[0])}</div>${labels.slice(1).map((label,i)=>`<div class="orbit-part orbit-${i}">${visualLabel(label)}</div>`).join('')}</div>`;
      break;
    case 'cell_division':
      scene = `<div class="scene-cells"><div class="mother-cell"><i></i><i></i></div><div class="cell-arrow">➜</div><div class="daughter-cells"><div class="daughter"><i></i></div><div class="daughter"><i></i></div></div><div class="cell-labels"><span>${visualLabel(labels[0])}</span><span>${visualLabel(labels[1])}</span></div></div>`;
      break;
    case 'character':
      scene = `<div class="scene-character"><svg viewBox="0 0 150 135" aria-hidden="true" focusable="false"><circle class="person-head" cx="45" cy="26" r="14"/><path class="person-body" d="M45 41 L45 89 M45 89 L24 123 M45 89 L69 122 M45 54 L22 78"/><path class="person-arm" d="M45 55 L75 65 L102 40"/><circle class="person-spark" cx="107" cy="35" r="6"/></svg><div class="character-board">${visualLabel(labels[0])}</div></div>`;
      break;
    case 'graph':
      scene = `<div class="scene-graph"><svg viewBox="0 0 260 130" preserveAspectRatio="none" aria-hidden="true" focusable="false"><path class="graph-axis" d="M15 10 V112 H250"/><path class="graph-line" d="M25 95 C75 91 78 85 115 72 S180 70 235 20"/><circle class="graph-dot" cx="235" cy="20" r="7"/></svg><div class="graph-labels"><span>${visualLabel(labels[0])}</span><span>${visualLabel(labels[1])}</span></div></div>`;
      break;
    default:
      scene = `<div class="scene-abstract"><span class="abstract-ring"></span><span class="abstract-a">✦</span><span class="abstract-b">✦</span><span class="abstract-c"></span></div>`;
  }
  const caption = kind !== 'abstract' && raw.caption ? `<small class="scene-caption">${visualEsc(String(raw.caption).slice(0,90))}</small>` : '';
  const description = kind === 'abstract' ? 'Decorative animated shapes' : `Simplified concept sketch: ${labels.join(', ')}`;
  return `<div class="visual-stage visual-${kind}" role="img" aria-label="${visualEsc(description)}"><div class="scene-backdrop"></div>${scene}${renderSticker(raw.icon)}${caption}</div>`;
}

// A four-beat scene is *data*: fixed shapes + escaped labels, never model-authored code.
function renderScene(card) {
  const beats = card?.scene;
  if (!Array.isArray(beats) || beats.length !== 4 ||
      beats.some((beat,i) => beat?.action !== ['enter','draw','point','caption'][i] || typeof beat.text !== 'string') ||
      !visualKinds.has(card?.visual?.kind) || card.visual.kind === 'abstract') return renderVisual(card);
  const text = n => visualEsc(beats[n].text.slice(0,72));
  const diagram = card.visual.kind === 'character'
    ? `<div class="script-board">${visualLabel(card.visual.labels?.[0])}</div>`
    : renderVisual(card);
  const question = card.hook || card.prediction?.question || card.front;
  return `<div class="script-stage show-stage" data-beat="-1" data-phase="hook" data-scene="true" role="group" aria-label="Professor Stick chalkboard scene">
    <div class="script-header"><span>✎ PROFESSOR STICK</span><span>THE CHALKBOARD</span></div>
    <div class="script-actor" aria-hidden="true"><svg viewBox="0 0 90 140" focusable="false">
      <circle cx="42" cy="26" r="18"/><path d="M42 44 V98 M42 98 L17 133 M42 98 L69 133 M42 59 L19 81"/>
      <path class="script-arm" d="M42 62 L63 75 L83 50"/>
      <path class="prof-glasses" d="M28 23h11m5 0h11M39 23h5M29 24v4q3 4 8 0v-4m9 0v4q3 4 8 0v-4"/>
      <path class="prof-bow" d="M37 48l5 3 5-3v9l-5-3-5 3z"/>
      <path class="prof-mouth" d="M37 35q5 5 10 0"/>
      <path class="prof-cap" d="M12 15 L42 3 L72 15 L42 27Z M22 21v9q20 12 40 0v-9 M72 15v22"/>
    </svg></div>
    <div class="script-diagram">${diagram}</div>
    ${renderSticker(card.visual.icon)}
    <div class="script-hook">${visualEsc(String(question).slice(0,115))}</div>
    <div class="script-cue" aria-hidden="true">${text(0)}</div>
    <div class="script-label">${text(2)}</div>
    <div class="script-caption">${text(3)}</div>
    <div class="script-steps" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
    <button type="button" class="script-replay" aria-label="Replay concept explanation" title="Replay scene">↻</button>
  </div>`;
}
