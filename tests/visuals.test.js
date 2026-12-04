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
test('old cards and unknown diagrams render abstract art', () => {
  assert.match(render({}), /visual-abstract/);
  assert.match(render({visual:{kind:'raw_html', labels:['evil']}}), /visual-abstract/);
  assert.match(render({visual:{kind:'graph', labels:['one']}}), /visual-abstract/);
});
