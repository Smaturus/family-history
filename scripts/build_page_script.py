"""Inlined page script (routing, search, tree pan/zoom) plus assets/search.js."""
from __future__ import annotations

import html
import json
import math
import random
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from parse_data import (
    Family,
    Person,
    canonical_place,
    counted,
    direct_lines,
    format_date,
    genitive_given_name,
    load_family,
    plural,
    stats,
    year_only,
)

from build_common import ROOT, DATA_PATH, CONTENT_PATH, OUTPUT_PATH, CSS, SEARCH_JS, esc


def render_page_script() -> str:
    """Hash routing, scoped public search and independent SVG pan/zoom."""
    search_js = SEARCH_JS.read_text(encoding="utf-8").rstrip() + "\n"
    return """<script>
var cachedNavH = 56;
var treeViews = {};
var pendingTreeFocus = null;
var currentRouteHash = window.location.hash || '#top';
var pendingPersonSearchReturn = null;
var activePersonSearchReturn = null;
var personReturnContexts = {};
var navSearchRestore = null;

function measureNavHeight() {
  var nav = document.querySelector('nav');
  if (!nav) return cachedNavH;
  var h = Math.ceil(nav.getBoundingClientRect().height);
  if (h > 0 && h !== cachedNavH) {
    cachedNavH = h;
    document.documentElement.style.setProperty('--navh', cachedNavH + 'px');
  }
  return cachedNavH;
}

function syncOverHero() {
  var heroEl = document.querySelector('#page1 .hero');
  var home = document.getElementById('page1');
  if (!heroEl || !home || !home.classList.contains('visible')) {
    document.body.classList.remove('over-hero');
    return;
  }
  var rect = heroEl.getBoundingClientRect();
  document.body.classList.toggle('over-hero', rect.bottom > cachedNavH + 8);
}

function treeDetailLevel(scale) {
  if (scale < 0.18) return 'compact';
  if (scale < 0.55) return 'names';
  return 'full';
}

function applyTreeScale(view, requested) {
  var next = Math.max(0.05, Math.min(4, requested));
  view.scale = next;
  view.svg.style.width = (view.baseWidth * next) + 'px';
  view.svg.style.height = (view.baseHeight * next) + 'px';
  view.wrap.setAttribute('data-scale', next.toFixed(3));
  view.wrap.setAttribute('data-detail', treeDetailLevel(next));
  var output = document.querySelector('[data-controls-tree="' + view.key + '"] [data-zoom-value]');
  if (output) output.textContent = Math.round(next * 100) + '%';
}

function zoomTree(view, factor, clientX, clientY) {
  if (!view.wrap.closest('.page').classList.contains('visible')) return;
  var next = Math.max(0.05, Math.min(4, view.scale * factor));
  if (next === view.scale) return;
  var rect = view.wrap.getBoundingClientRect();
  var px = clientX == null ? view.wrap.clientWidth / 2 : clientX - rect.left;
  var py = clientY == null ? view.wrap.clientHeight / 2 : clientY - rect.top;
  var treeX = (view.wrap.scrollLeft + px - view.svg.offsetLeft) / view.scale;
  var treeY = (view.wrap.scrollTop + py - view.svg.offsetTop) / view.scale;
  applyTreeScale(view, next);
  view.wrap.scrollLeft = view.svg.offsetLeft + treeX * next - px;
  view.wrap.scrollTop = view.svg.offsetTop + treeY * next - py;
}

function fitTree(view) {
  if (!view.wrap.closest('.page').classList.contains('visible')) return;
  view.stage.style.paddingLeft = '';
  view.stage.style.paddingRight = '';
  view.stage.style.paddingTop = '';
  view.stage.style.paddingBottom = '';
  var style = getComputedStyle(view.stage);
  var horizontal = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
  var vertical = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
  var next = Math.min(
    (view.wrap.clientWidth - horizontal) / view.baseWidth,
    (view.wrap.clientHeight - vertical) / view.baseHeight
  );
  applyTreeScale(view, next);
  view.wrap.scrollLeft = Math.max(0, (view.wrap.scrollWidth - view.wrap.clientWidth) / 2);
  view.wrap.scrollTop = Math.max(0, (view.wrap.scrollHeight - view.wrap.clientHeight) / 2);
}

function resetTree(view) {
  view.stage.style.paddingLeft = '';
  view.stage.style.paddingRight = '';
  view.stage.style.paddingTop = '';
  view.stage.style.paddingBottom = '';
  applyTreeScale(view, 1);
  view.wrap.scrollLeft = 0;
  view.wrap.scrollTop = 0;
}

function setTreeFullscreen(view, open) {
  var active = Boolean(open && view);
  document.body.classList.toggle('tree-fullscreen', active);
  document.querySelectorAll('[data-tree-action="fullscreen"]').forEach(function(button) {
    var pressed = active && button.closest('[data-controls-tree]').getAttribute('data-controls-tree') === view.key;
    var label = button.getAttribute(pressed ? 'data-label-exit' : 'data-label-enter');
    button.setAttribute('aria-pressed', pressed ? 'true' : 'false');
    button.setAttribute('aria-label', label);
    button.setAttribute('title', label);
  });
  if (active) {
    window.scrollTo(0, 0);
    view.wrap.focus({preventScroll: true});
  } else {
    measureNavHeight();
  }
}

function clearTreeHighlight() {
  document.querySelectorAll('.pedigree .search-hit').forEach(function(card) {
    card.classList.remove('search-hit');
  });
}

function selectTreeCard(card) {
  document.querySelectorAll('.pedigree .selected').forEach(function(selected) {
    selected.classList.remove('selected');
  });
  if (card) card.classList.add('selected');
}

function focusTreeCard(focus) {
  var view = treeViews[focus.tree];
  var card = document.getElementById(focus.cardId);
  if (!view || !card) return;
  clearTreeHighlight();
  var gutterX = Math.ceil(view.wrap.clientWidth / 2);
  var gutterY = Math.ceil(view.wrap.clientHeight / 2);
  view.stage.style.paddingLeft = gutterX + 'px';
  view.stage.style.paddingRight = gutterX + 'px';
  view.stage.style.paddingTop = gutterY + 'px';
  view.stage.style.paddingBottom = gutterY + 'px';
  applyTreeScale(view, 1);
  requestAnimationFrame(function() {
    requestAnimationFrame(function() {
      var wrapRect = view.wrap.getBoundingClientRect();
      var cardRect = card.getBoundingClientRect();
      view.wrap.scrollLeft += cardRect.left + cardRect.width / 2 - wrapRect.left - view.wrap.clientWidth / 2;
      view.wrap.scrollTop += cardRect.top + cardRect.height / 2 - wrapRect.top - view.wrap.clientHeight / 2;
      card.classList.add('search-hit');
      view.wrap.focus({preventScroll: true});
    });
  });
}

function openPerson(id, card) {
  if (!id) return;
  selectTreeCard(card);
  setTreeFullscreen(null, false);
  if (window.location.hash === '#person-' + id) resolveRoute();
  else window.location.hash = 'person-' + id;
}

function showPersonInTree(tree, cardId) {
  var focus = {tree: tree, cardId: cardId};
  document.querySelectorAll('.search-results').forEach(function(node) { node.hidden = true; });
  document.querySelectorAll('input[aria-expanded="true"]').forEach(function(input) {
    input.setAttribute('aria-expanded', 'false');
  });
  if (window.location.hash === '#' + tree + '-tree') {
    pendingTreeFocus = null;
    requestAnimationFrame(function() { focusTreeCard(focus); });
  } else {
    pendingTreeFocus = focus;
    window.location.hash = tree + '-tree';
  }
}

function initTree(wrap) {
  var svg = wrap.querySelector('.pedigree');
  if (!svg) return;
  var box = svg.viewBox.baseVal;
  var view = {
    key: wrap.getAttribute('data-tree'),
    wrap: wrap,
    stage: wrap.querySelector('.tree-stage'),
    svg: svg,
    baseWidth: box.width,
    baseHeight: box.height,
    scale: 1
  };
  treeViews[view.key] = view;
  applyTreeScale(view, 1);
  svg.querySelectorAll('a.bx[data-person-id]').forEach(function(card) {
    card.addEventListener('click', function() { selectTreeCard(card); });
  });

  var controls = document.querySelector('[data-controls-tree="' + view.key + '"]');
  if (controls) {
    controls.querySelectorAll('[data-tree-action]').forEach(function(button) {
      button.addEventListener('click', function() {
        var action = button.getAttribute('data-tree-action');
        if (action === 'zoom-in') zoomTree(view, 1.25);
        if (action === 'zoom-out') zoomTree(view, 0.8);
        if (action === 'fit') fitTree(view);
        if (action === 'reset') resetTree(view);
        if (action === 'fullscreen') setTreeFullscreen(view, !document.body.classList.contains('tree-fullscreen'));
      });
    });
  }

  var pointers = new Map();
  var drag = null;
  var pinch = null;
  var tap = null;

  function pointerPair() {
    return Array.from(pointers.values()).slice(0, 2);
  }

  function startPinch() {
    var pair = pointerPair();
    if (pair.length < 2) return;
    var rect = wrap.getBoundingClientRect();
    var mx = (pair[0].x + pair[1].x) / 2 - rect.left;
    var my = (pair[0].y + pair[1].y) / 2 - rect.top;
    pinch = {
      distance: Math.max(1, Math.hypot(pair[0].x - pair[1].x, pair[0].y - pair[1].y)),
      scale: view.scale,
      treeX: (wrap.scrollLeft + mx - svg.offsetLeft) / view.scale,
      treeY: (wrap.scrollTop + my - svg.offsetTop) / view.scale
    };
    drag = null;
  }

  wrap.addEventListener('pointerdown', function(event) {
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    pointers.set(event.pointerId, {id: event.pointerId, x: event.clientX, y: event.clientY});
    wrap.setPointerCapture(event.pointerId);
    wrap.classList.add('is-panning');
    if (pointers.size === 1) {
      drag = {id: event.pointerId, x: event.clientX, y: event.clientY, left: wrap.scrollLeft, top: wrap.scrollTop};
      tap = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
      pinch = null;
    } else if (pointers.size === 2) {
      tap = null;
      startPinch();
    }
    event.preventDefault();
  });

  wrap.addEventListener('pointermove', function(event) {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, {id: event.pointerId, x: event.clientX, y: event.clientY});
    if (tap && tap.id === event.pointerId && Math.hypot(event.clientX - tap.x, event.clientY - tap.y) > 8) {
      tap.moved = true;
    }
    if (pointers.size >= 2) tap = null;
    if (pointers.size >= 2) {
      if (!pinch) startPinch();
      var pair = pointerPair();
      var distance = Math.max(1, Math.hypot(pair[0].x - pair[1].x, pair[0].y - pair[1].y));
      var rect = wrap.getBoundingClientRect();
      var mx = (pair[0].x + pair[1].x) / 2 - rect.left;
      var my = (pair[0].y + pair[1].y) / 2 - rect.top;
      applyTreeScale(view, pinch.scale * distance / pinch.distance);
      wrap.scrollLeft = svg.offsetLeft + pinch.treeX * view.scale - mx;
      wrap.scrollTop = svg.offsetTop + pinch.treeY * view.scale - my;
    } else if (drag && drag.id === event.pointerId) {
      wrap.scrollLeft = drag.left - (event.clientX - drag.x);
      wrap.scrollTop = drag.top - (event.clientY - drag.y);
    }
    event.preventDefault();
  });

  function endPointer(event) {
    if (!pointers.has(event.pointerId)) return;
    if (tap && event.pointerId === tap.id && !tap.moved && pointers.size === 1) {
      var hit = document.elementFromPoint(event.clientX, event.clientY);
      var node = hit && hit.closest && hit.closest('a.bx[data-person-id]');
      if (node) openPerson(node.getAttribute('data-person-id'), node);
    }
    if (tap && event.pointerId === tap.id) tap = null;
    pointers.delete(event.pointerId);
    pinch = null;
    drag = null;
    if (pointers.size === 1) {
      var remaining = pointerPair()[0];
      drag = {id: remaining.id, x: remaining.x, y: remaining.y, left: wrap.scrollLeft, top: wrap.scrollTop};
    }
    if (pointers.size === 0) wrap.classList.remove('is-panning');
  }
  wrap.addEventListener('pointerup', endPointer);
  wrap.addEventListener('pointercancel', endPointer);
  wrap.addEventListener('lostpointercapture', endPointer);
  wrap.addEventListener('dragstart', function(event) { event.preventDefault(); });
}

""" + search_js + """
function configurePersonBack(card, previousHash) {
  var link = card.querySelector('[data-person-back]');
  if (!link) return;
  link.href = link.getAttribute('data-default-href');
  link.textContent = link.getAttribute('data-default-label');
  link.removeAttribute('data-return-search');
  link.removeAttribute('data-return-history');
  link.removeAttribute('data-show-tree');
  link.removeAttribute('data-card-id');
  activePersonSearchReturn = null;

  var context = personReturnContexts[card.id];
  if (pendingPersonSearchReturn) {
    context = {type: 'search', hash: pendingPersonSearchReturn.hash, query: pendingPersonSearchReturn.query};
    personReturnContexts[card.id] = context;
    pendingPersonSearchReturn = null;
  } else if (!context && previousHash && previousHash !== '#' + card.id && previousHash !== '#top') {
    var type = previousHash.indexOf('#person-') === 0 ? 'person' : 'other';
    if (/^#(matyukhiny|skiba)-tree$/.test(previousHash)) type = 'tree';
    context = {type: type, hash: previousHash};
    personReturnContexts[card.id] = context;
  }
  if (!context) return;

  link.href = context.hash;
  if (context.type === 'search') {
    activePersonSearchReturn = context;
    link.textContent = '← К результатам поиска';
    link.setAttribute('data-return-search', 'true');
  } else if (context.type === 'person') {
    link.textContent = '← Назад';
    link.setAttribute('data-return-history', 'true');
  } else if (context.type === 'tree') {
    var tree = context.hash.slice(1, -5);
    var wrap = document.querySelector('[data-tree="' + tree + '"]');
    var personId = card.getAttribute('data-person-id');
    var treeCard = wrap && Array.from(wrap.querySelectorAll('a.bx[data-person-id]')).find(function(node) {
      return node.getAttribute('data-person-id') === personId;
    });
    link.textContent = '← К древу';
    if (treeCard) {
      link.setAttribute('data-show-tree', tree);
      link.setAttribute('data-card-id', treeCard.id);
    }
  } else {
    link.textContent = '← Назад';
  }
}

function restoreNavSearchResults(context) {
  var search = document.querySelector('[data-person-search]');
  if (!search) return;
  var input = search.querySelector('input');
  setNavSearchOpen(search, true);
  input.value = context.query;
  renderNavResults(search);
  input.focus();
}

function resolveRoute() {
  var previousHash = currentRouteHash;
  var hash = window.location.hash.slice(1) || 'top';
  var target = document.getElementById(hash);
  if (!target) {
    hash = 'top';
    target = document.getElementById('top');
  }
  var page = target.closest('.page');
  if (!page) return;
  document.querySelectorAll('.page').forEach(function(candidate) {
    candidate.classList.toggle('visible', candidate === page);
  });
  if (hash.indexOf('person-') === 0) configurePersonBack(target, previousHash);
  currentRouteHash = '#' + hash;
  if (navSearchRestore) {
    var searchContext = navSearchRestore;
    navSearchRestore = null;
    requestAnimationFrame(function() { restoreNavSearchResults(searchContext); });
  }
  var current = 'top';
  if (hash.indexOf('person-') === 0) current = '';
  if (hash.indexOf('matyukhiny') === 0) current = 'matyukhiny';
  if (hash.indexOf('skiba') === 0) current = 'skiba';
  document.querySelectorAll('nav .navbtn').forEach(function(link) {
    var isActive = link.getAttribute('data-section') === current;
    link.classList.toggle('active', isActive);
    if (isActive) {
      link.setAttribute('aria-current', 'true');
    } else {
      link.removeAttribute('aria-current');
    }
  });
  syncOverHero();
  function alignRoute() {
    if (page.querySelector('.treewrap')) window.scrollTo(0, 0);
    else target.scrollIntoView({block:'start'});
  }
  function clearNavOverlap() {
    var navEl = document.querySelector('nav');
    var sectionNav = page.querySelector('.section-nav');
    if (!navEl || !sectionNav) return;
    var navBottom = navEl.getBoundingClientRect().bottom;
    var sectionRect = sectionNav.getBoundingClientRect();
    if (sectionRect.top < navBottom - 1 && sectionRect.bottom > 0) {
      window.scrollBy(0, sectionRect.top - navBottom);
    }
  }
  requestAnimationFrame(function() {
    alignRoute();
    requestAnimationFrame(function() { clearNavOverlap(); });
    setTimeout(clearNavOverlap, 60);
    syncOverHero();
    if (pendingTreeFocus) {
      var focus = pendingTreeFocus;
      pendingTreeFocus = null;
      focusTreeCard(focus);
    }
  });
}

document.querySelectorAll('.treewrap').forEach(initTree);
document.querySelectorAll('.tree-search').forEach(initSearch);
document.querySelectorAll('[data-person-search]').forEach(initPersonSearch);
document.addEventListener('keydown', function(event) {
  if (event.key === 'Escape' && document.body.classList.contains('tree-fullscreen')) {
    setTreeFullscreen(null, false);
  }
});
document.addEventListener('click', function(event) {
  var homeLink = event.target.closest('nav .navbtn[data-section="top"]');
  if (homeLink) {
    event.preventDefault();
    if (window.location.hash === '#top') resolveRoute();
    else window.location.hash = 'top';
    return;
  }
  var historyReturn = event.target.closest('[data-return-history]');
  if (historyReturn && window.history.length > 1) {
    event.preventDefault();
    window.history.back();
    return;
  }
  var searchReturn = event.target.closest('[data-return-search]');
  if (searchReturn && activePersonSearchReturn) {
    event.preventDefault();
    navSearchRestore = activePersonSearchReturn;
    if (window.location.hash === activePersonSearchReturn.hash) resolveRoute();
    else window.location.hash = activePersonSearchReturn.hash;
    return;
  }
  var link = event.target.closest('[data-show-tree]');
  if (!link) return;
  event.preventDefault();
  showPersonInTree(link.getAttribute('data-show-tree'), link.getAttribute('data-card-id'));
});
window.addEventListener('hashchange', resolveRoute);
var heroEl = document.querySelector('#page1 .hero');
if (heroEl && 'IntersectionObserver' in window) {
  new IntersectionObserver(syncOverHero, {threshold: [0, 0.01, 0.1, 0.25, 0.5, 1]}).observe(heroEl);
}
window.addEventListener('scroll', syncOverHero, {passive: true});
window.addEventListener('resize', function() {
  measureNavHeight();
  syncOverHero();
});
measureNavHeight();
resolveRoute();
requestAnimationFrame(function() {
  measureNavHeight();
  syncOverHero();
});
if (document.fonts && document.fonts.ready) {
  document.fonts.ready.then(function() {
    measureNavHeight();
    syncOverHero();
  });
}
</script>
</body>
</html>"""
