/* StudyTok's small, fixed visual vocabulary. AI supplies labels only — never markup. */
'use strict';
const visualEsc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const visualKinds = new Set(['abstract','flow','cycle','compare','orbit','cell_division','character','graph']);
const visualLabel = label => visualEsc(String(label ?? '').slice(0, 36));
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
  return `<div class="visual-stage visual-${kind}" role="img" aria-label="${visualEsc(description)}"><div class="scene-backdrop"></div>${scene}${caption}</div>`;
}
