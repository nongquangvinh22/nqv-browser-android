const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync(
  'app/src/main/assets/nqv-translation-extract.js',
  'utf8'
);

// The test uses a tiny DOM contract model. The real WebView DOM, visibility,
// and ML Kit pipeline are still exercised by the full emulator acceptance run.
function runExtractor(textNodes) {
  const body = {
    innerText: textNodes.map((node) => node.nodeValue).join(' '),
  };
  const window = {
    getComputedStyle(parent) {
      return parent.computedStyle || { display: 'block', visibility: 'visible' };
    },
  };
  const document = {
    body,
    documentElement: body,
    title: 'NQV translation extractor smoke test',
    readyState: 'complete',
    createTreeWalker() {
      let index = 0;
      return {
        nextNode() {
          return textNodes[index++] || null;
        },
      };
    },
  };
  const sandbox = {
    document,
    window,
    location: { href: 'https://nqv-fixture.test/translation-test.html' },
    NodeFilter: { SHOW_TEXT: 4 },
  };
  return { result: vm.runInNewContext(source, sandbox, { timeout: 1000 }), window };
}

function makeText(value, options = {}) {
  const parent = {
    computedStyle: options.hidden
      ? { display: 'none', visibility: 'visible' }
      : { display: 'block', visibility: 'visible' },
    closest(selector) {
      assert.match(selector, /script/);
      return options.excluded ? {} : null;
    },
    getClientRects() {
      return { length: options.noRect ? 0 : 1 };
    },
  };
  return { nodeValue: value, parentElement: parent, isConnected: true };
}

const visibleA = makeText('Good morning. Welcome to the translation test page.');
const visibleB = makeText('This text must be extracted for on-device translation.');
const tooShort = makeText('OK');
const hidden = makeText('This hidden text must not be translated.', { hidden: true });
const excluded = makeText('This script-like text must be skipped.', { excluded: true });
const offscreen = makeText('This text has no layout rectangle.', { noRect: true });

const { result, window } = runExtractor([
  visibleA, visibleB, tooShort, hidden, excluded, offscreen,
]);

assert.equal(result.ok, true, JSON.stringify(result));
assert.deepEqual(Array.from(result.nodes), [visibleA.nodeValue, visibleB.nodeValue]);
assert.equal(result.nodeCount, 2);
assert.equal(result.characterCount, visibleA.nodeValue.length + visibleB.nodeValue.length);
assert.equal(result.diagnostics.readyState, 'complete');
assert.equal(window.__nqvTranslationNodes.length, 2);
assert.equal(window.__nqvTranslationOriginals.length, 2);
assert.equal(window.__nqvTranslationOriginals[0], visibleA.nodeValue);

const empty = runExtractor([tooShort, hidden]).result;
assert.equal(empty.ok, false);
assert.equal(empty.error, 'no_visible_text_nodes');
assert.equal(empty.nodeCount, 0);

process.stdout.write(
  'PASS: translation extractor JavaScript parses, returns structured diagnostics, ' +
  'collects visible text nodes, and excludes short/hidden/non-content nodes.\n'
);
