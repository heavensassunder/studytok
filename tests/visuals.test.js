// Developer-only tests: node --test tests/visuals.test.js. Node is NOT needed to run StudyTok.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('static/visuals.js', 'utf8');
function render(card) { return vm.runInNewContext(source + '\nrenderVisual(' + JSON.stringify(card) + ')'); }
test('renders each supported diagram without any external asset', () => {
  for (const kind of ['flow','cycle','compare','orbit','cell_division','character','graph','abstract']) {
    const html = render({visual:{kind, labels:['source','destination']}});
    assert.match(html, new RegExp('visual-' + kind));
    assert.doesNotMatch(html, /<img|<script|<iframe/i);
  }
});
test('escapes AI-controlled strings instead of injecting markup or attributes', () => {
  const html = render({visual:{kind:'flow',labels:['<img src=x onerror=alert(1)>','" onmouseover="evil'],caption:'<svg/onload=evil()>'}});
  assert.doesNotMatch(html, /<img|<svg|onmouseover="evil|<script/i);
  assert.match(html, /&lt;img/);
  assert.match(html, /&lt;svg/);
});
test('scene scripts draw fixed SVG stick figure and escape model text', () => {
  const card = {visual:{kind:'flow',labels:['input','result']},scene:[
    {action:'enter',text:'Ohm law'}, {action:'draw',text:'circuit'},
    {action:'point',text:'V = <img src=x onerror=evil()>'},
    {action:'caption',text:'Voltage = current × resistance'}]};
  const html = vm.runInNewContext(source + '\nrenderScene(' + JSON.stringify(card) + ')');
  assert.match(html, /script-stage/);
  assert.match(html, /<svg/); // fixed, built-in stick figure
  assert.match(html, /V = &lt;img/);
  assert.doesNotMatch(html, /<img|onerror=evil\(\)>/);
});
test('hook and sticker are escaped and drawn from a fixed palette', () => {
  const card = {visual:{kind:'flow',labels:['input','output'],icon:'atom'},
    hook:'Why does <img src=x onerror=evil()> work?',scene:[
      {action:'enter',text:'Intro'}, {action:'draw',text:'Diagram'},
      {action:'point',text:'Label'}, {action:'caption',text:'Answer'}]};
  const html = vm.runInNewContext(source+'\nrenderScene('+JSON.stringify(card)+')');
  assert.match(html, /scene-sticker/);
  assert.match(html, /prof-glasses/);
  assert.match(html, /script-hook/);
  assert.match(html, /&lt;img/);
  assert.doesNotMatch(html, /<img/);
  const evil = vm.runInNewContext(source+'\nrenderSticker("<script>")');
  assert.equal(evil, '');
});
test('Professor Stick chalkboard can use a prediction as its hook safely', () => {
  const card={visual:{kind:'flow',labels:['input','output']},prediction:{question:'What <h1>next?</h1>'},
    scene:['enter','draw','point','caption'].map(action=>({action,text:'Beat'}))};
  const html=vm.runInNewContext(source+'\nrenderScene('+JSON.stringify(card)+')');
  assert.match(html,/show-stage/);
  assert.match(html,/PROFESSOR STICK/);
  assert.match(html,/&lt;h1&gt;next\?/);
  assert.doesNotMatch(html,/<h1>/);
});
test('invalid scenes fall back to the original visual', () => {
  const html = vm.runInNewContext(source + '\nrenderScene({visual:{kind:"abstract"},scene:[{action:"eval",text:"x"}]})');
  assert.match(html, /visual-abstract/);
  assert.doesNotMatch(html, /script-stage/);
});
test('old cards and unknown diagrams render abstract art', () => {
  assert.match(render({}), /visual-abstract/);
  assert.match(render({visual:{kind:'raw_html', labels:['evil']}}), /visual-abstract/);
  assert.match(render({visual:{kind:'graph', labels:['one']}}), /visual-abstract/);
});
