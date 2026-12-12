(function () {
  'use strict';

  var startedAt = Date.now();
  var MAX_NODES = 2000;
  var MAX_NODE_LENGTH = 480;
  var nodes = [];
  var texts = [];
  var skipped = 0;

  function pageState() {
    return {
      readyState: document.readyState || 'unknown',
      url: String(location && location.href || ''),
      title: String(document.title || ''),
      bodyPresent: !!document.body,
      bodyTextLength: document.body ? String(document.body.innerText || '').length : 0
    };
  }

  try {
    var root = document.body || document.documentElement;
    if (!root) {
      return {
        ok: false,
        error: 'document_root_missing',
        diagnostics: pageState()
      };
    }

    var excludedSelector = [
      'script', 'style', 'noscript', 'svg', 'canvas',
      'textarea', 'input', 'select', 'option',
      '[contenteditable="true"]',
      '[aria-hidden="true"]',
      '#__nqv_video_tools',
      '#__nqv_youtube_native_mini_retry',
      '[data-nqv-ignore-translation="true"]'
    ].join(',');

    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    var node;
    while ((node = walker.nextNode()) && nodes.length < MAX_NODES) {
      var original = String(node.nodeValue || '');
      var normalized = original.replace(/\s+/g, ' ').trim();
      if (normalized.length < 3 || normalized.length > MAX_NODE_LENGTH) {
        skipped++;
        continue;
      }

      var parent = node.parentElement;
      if (!parent) {
        skipped++;
        continue;
      }

      if (parent.closest && parent.closest(excludedSelector)) {
        skipped++;
        continue;
      }

      var style = window.getComputedStyle ? window.getComputedStyle(parent) : null;
      if (style && (style.display === 'none' || style.visibility === 'hidden')) {
        skipped++;
        continue;
      }

      var rects = parent.getClientRects ? parent.getClientRects() : null;
      if (rects && rects.length === 0) {
        skipped++;
        continue;
      }

      var lower = normalized.toLowerCase();
      if (lower.indexOf('https://') === 0 ||
          lower.indexOf('http://') === 0 ||
          lower.indexOf('www.') === 0) {
        skipped++;
        continue;
      }

      nodes.push(node);
      texts.push(original);
    }

    window.__nqvTranslationNodes = nodes;
    window.__nqvTranslationOriginals = texts.slice();

    return {
      ok: nodes.length > 0,
      error: nodes.length > 0 ? null : 'no_visible_text_nodes',
      nodes: texts,
      nodeCount: nodes.length,
      characterCount: texts.reduce(function (sum, value) {
        return sum + value.length;
      }, 0),
      skippedCount: skipped,
      elapsedMs: Date.now() - startedAt,
      diagnostics: pageState()
    };
  } catch (error) {
    return {
      ok: false,
      error: String(error && error.message || error),
      errorName: String(error && error.name || 'Error'),
      stack: String(error && error.stack || ''),
      nodeCount: nodes.length,
      skippedCount: skipped,
      elapsedMs: Date.now() - startedAt,
      diagnostics: pageState()
    };
  }
})()
