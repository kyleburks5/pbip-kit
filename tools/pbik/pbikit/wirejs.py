"""The page scripts of the wireframe reader (wireread.py): what runs inside the wireframe, in a headless browser.

HOOK runs before the page's own scripts (it notes what is drawn on a canvas, and stops pop-ups and page changes).
SNAP runs after them: it lists every element with its place, text and look, opens what is hidden (it tries the page's
own buttons first) and lists that too. Nothing is decided here: wireread.py decides what each element is, so the same
rules also read the plain-file fallback."""

HOOK = r"""<script>(function () {
  ['alert', 'print'].forEach(function (k) { window[k] = function () {}; });
  window.confirm = function () { return false; }; window.prompt = function () { return null; };
  window.open = function () { return null; };
  document.addEventListener('submit', function (e) { e.preventDefault(); }, true);
  document.addEventListener('click', function (e) { var a = e.target.closest && e.target.closest('a[href]'); if (a) e.preventDefault(); }, true);
  var P = window.CanvasRenderingContext2D && CanvasRenderingContext2D.prototype; if (!P) return;
  function rec(c) { var k = c.canvas; return k.__pbik || (k.__pbik = {rects: [], arcs: 0, lines: 0, texts: [], strokes: {}, fills: {}}); }
  function at(c, x, y) { var m = c.getTransform(); return [m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f]; }
  function wrap(n, f) { var o = P[n]; if (!o) return; P[n] = function () { try { f.call(this, arguments); } catch (e) {} return o.apply(this, arguments); }; }
  function box(c, a, fill) { var p = at(c, +a[0], +a[1]), q = at(c, +a[0] + +a[2], +a[1] + +a[3]);
    return [Math.min(p[0], q[0]), Math.min(p[1], q[1]), Math.abs(q[0] - p[0]), Math.abs(q[1] - p[1]), fill]; }
  wrap('fillRect', function (a) { rec(this).rects.push(box(this, a, String(this.fillStyle))); });
  ['rect', 'roundRect'].forEach(function (n) { wrap(n, function (a) { (this.__r = this.__r || []).push(a); }); });
  wrap('beginPath', function () { this.__r = []; this.__l = 0; });
  ['lineTo', 'bezierCurveTo', 'quadraticCurveTo'].forEach(function (n) { wrap(n, function () { this.__l = (this.__l || 0) + 1; }); });
  wrap('arc', function () { rec(this).arcs++; });
  wrap('fill', function () { var c = this, r = rec(c); (c.__r || []).forEach(function (a) { r.rects.push(box(c, a, String(c.fillStyle))); }); if ((c.__l || 0) > 3) r.fills[String(c.fillStyle)] = c.__l; });
  wrap('stroke', function () { var r = rec(this); if ((this.__l || 0) >= 3) { r.lines++; r.strokes[String(this.strokeStyle)] = this.__l; } });
  wrap('fillText', function (a) { var p = at(this, +a[1], +a[2]); rec(this).texts.push([String(a[0]), p[0], p[1]]); });
})();</script>"""

SNAP = r"""<script>(function () {
var KEEP = ['role', 'type', 'href', 'colspan', 'rowspan', 'min', 'max', 'value', 'aria-label', 'aria-controls', 'aria-haspopup', 'aria-expanded', 'aria-selected', 'aria-pressed', 'placeholder', 'points', 'd', 'alt', 'onclick'];
var SKIP = {SCRIPT: 1, STYLE: 1, TEMPLATE: 1, NOSCRIPT: 1, HEAD: 1, META: 1, LINK: 1, TITLE: 1, title: 1, desc: 1, defs: 1, clipPath: 1, linearGradient: 1};
function r1(x) { return Math.round(x * 10) / 10; }
function rect(b) { return [r1(b.left + scrollX), r1(b.top + scrollY), r1(b.width), r1(b.height)]; }
function pseudo(el, which) { var s = getComputedStyle(el, which); if (!s || s.content === 'none' || s.content === 'normal') return null;
  return {c: s.content.replace(/^["']|["']$/g, ''), w: parseFloat(s.width) || 0, h: parseFloat(s.height) || 0, bg: s.backgroundColor, bt: s.borderTopWidth}; }
function nums(list) { return list.map(function (v) { return parseFloat(v) || 0; }); }
function look(s) { return {d: s.display, v: s.visibility, o: +s.opacity, p: s.position, co: s.color, bg: s.backgroundColor,
  bi: s.backgroundImage === 'none' ? '' : s.backgroundImage.slice(0, 300), fs: parseFloat(s.fontSize), fw: s.fontWeight, ff: s.fontFamily, lh: parseFloat(s.lineHeight) || 0, ta: s.textAlign,
  ra: nums([s.borderTopLeftRadius, s.borderTopRightRadius, s.borderBottomRightRadius, s.borderBottomLeftRadius]), rp: /%/.test(s.borderTopLeftRadius),
  bw: nums([s.borderTopWidth, s.borderRightWidth, s.borderBottomWidth, s.borderLeftWidth]), bc: [s.borderTopColor, s.borderRightColor, s.borderBottomColor, s.borderLeftColor],
  bs: [s.borderTopStyle, s.borderRightStyle, s.borderBottomStyle, s.borderLeftStyle], sh: s.boxShadow === 'none' ? '' : s.boxShadow.slice(0, 120), cu: s.cursor,
  pa: nums([s.paddingTop, s.paddingRight, s.paddingBottom, s.paddingLeft]), fi: s.fill, st: s.stroke, sw: parseFloat(s.strokeWidth) || 0,
  gt: s.gridTemplateColumns === 'none' ? '' : s.gridTemplateColumns, ml: parseFloat(s.marginLeft) || 0}; }
var ids = new Map(), next = 0;
function idOf(el) { if (!ids.has(el)) ids.set(el, next++); return ids.get(el); }
function path(el) { var out = []; for (var e = el; e && e !== document.body && e.nodeType === 1; e = e.parentElement) {
  if (e.id && document.querySelectorAll('#' + CSS.escape(e.id)).length === 1) { out.unshift('#' + CSS.escape(e.id)); return out.join(' > '); }
  var n = 1; for (var p = e.previousElementSibling; p; p = p.previousElementSibling) n++; out.unshift(e.tagName.toLowerCase() + ':nth-child(' + n + ')'); } return 'body > ' + out.join(' > '); }
function dump(root) { var out = [];
  (function walk(el, parent) { if (SKIP[el.tagName]) return;
    var s = getComputedStyle(el), b = el.getBoundingClientRect(), n = {i: idOf(el), p: parent, t: el.tagName.toLowerCase(), r: rect(b), s: look(s)};
    var c = el.getAttribute('class'); if (c) n.c = c.slice(0, 120); if (el.id) n.id = el.id;
    var a = {}; KEEP.forEach(function (k) { var v = el.getAttribute(k); if (v !== null) a[k] = v.slice(0, k === 'd' ? 1500 : 600); }); if (Object.keys(a).length) n.a = a;
    if (el.tagName === 'SELECT') n.opt = Array.prototype.map.call(el.options, function (o) { return o.textContent.trim(); }).slice(0, 40);
    if (el.tagName === 'INPUT' || el.tagName === 'SELECT') n.val = String(el.tagName === 'SELECT' && el.selectedOptions[0] ? el.selectedOptions[0].textContent.trim() : el.value).slice(0, 80);
    var txt = [], q = null; el.childNodes.forEach(function (k) { if (k.nodeType !== 3 || !k.textContent.trim()) return; txt.push(k.textContent.replace(/\s+/g, ' ').trim());
      var g = document.createRange(); g.selectNodeContents(k); var t = g.getBoundingClientRect(); if (!t.width) return;
      q = q ? {left: Math.min(q.left, t.left), top: Math.min(q.top, t.top), right: Math.max(q.right, t.right), bottom: Math.max(q.bottom, t.bottom)} : {left: t.left, top: t.top, right: t.right, bottom: t.bottom}; });
    if (txt.length) { n.x = txt.join(' ').slice(0, 400); if (q) n.xr = [r1(q.left + scrollX), r1(q.top + scrollY), r1(q.right - q.left), r1(q.bottom - q.top)]; }
    var pb = pseudo(el, '::before'), pa = pseudo(el, '::after'); if (pb) n.pb = pb; if (pa) n.pa = pa;
    if (el.tagName === 'CANVAS' && el.__pbik) { var kx = b.width / (el.width || 1), ky = b.height / (el.height || 1), k2 = el.__pbik;
      n.cv = {rects: k2.rects.slice(-600).map(function (r) { return [r1(r[0] * kx), r1(r[1] * ky), r1(r[2] * kx), r1(r[3] * ky), r[4]]; }), arcs: k2.arcs, lines: k2.lines, strokes: k2.strokes, fills: k2.fills, texts: k2.texts.slice(-80)}; }
    out.push(n); var me = n.i; Array.prototype.forEach.call(el.children, function (k) { walk(k, me); }); })(root, -1);
  return out; }
function shown(el) { var b = el.getBoundingClientRect(); if (b.width < 2 || b.height < 2) return false;
  if (el.checkVisibility && !el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) return false;
  return b.left < innerWidth - 4 && b.right > 4; }
function hiddenRoots() { var out = []; (function walk(el) { Array.prototype.forEach.call(el.children, function (k) { if (SKIP[k.tagName] || k.closest('svg') || /^(OPTION|SELECT|BR|COL|COLGROUP)$/.test(k.tagName)) return;
  var s = getComputedStyle(k), b = k.getBoundingClientRect(); if (s.getPropertyValue('--pbik-gone')) return;
  var gone = s.display === 'none' || s.visibility === 'hidden' || +s.opacity === 0 || ((s.position === 'fixed' || s.position === 'absolute') && b.width > 4 && (b.left >= innerWidth - 4 || b.right <= 4)) || (s.overflow !== 'visible' && b.height < 2 && k.children.length > 0);
  if (gone) { if (k.querySelectorAll('*').length >= 2 && (k.textContent || '').trim()) out.push(k); } else walk(k); }); })(document.body); return out; }
function click(el) { try { el.click(); } catch (e) {} }
function settle(ms) { return new Promise(function (ok) { setTimeout(ok, ms); }); }
function rank(list, f) { return list.map(function (c, i) { return [f(c), i, c]; }).sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; }).map(function (x) { return x[2]; }); }
async function go() {
  try { if (document.fonts && document.fonts.ready) await document.fonts.ready; } catch (e) {}
  if (window.pageReady) { try { await Promise.resolve(window.pageReady); } catch (e) {} }
  await settle(__DELAY__);
  var root = document.documentElement, res = {width: innerWidth, height: innerHeight, scrollWidth: Math.max(root.scrollWidth, document.body.scrollWidth), scrollHeight: document.body.scrollHeight > innerHeight || root.scrollHeight > innerHeight ? Math.max(root.scrollHeight, document.body.scrollHeight) : Math.ceil(document.body.getBoundingClientRect().bottom), title: document.title, hover: 0, media: 0, states: []};
  try { Array.prototype.forEach.call(document.querySelectorAll('style'), function (s) { if (/:hover/.test(s.textContent)) res.hover = 1; if (/@media/.test(s.textContent)) res.media = 1; }); } catch (e) {}
  res.nodes = dump(document.body); res.paths = {};
  ids.forEach(function (i, el) { if (el !== document.body && !el.closest('svg')) res.paths[i] = path(el); });
  var roots = __STATES__ ? hiddenRoots().slice(0, 12) : [];
  for (var h = 0; h < roots.length; h++) { var el = roots[h], was = [el.className, el.getAttribute('style'), el.hasAttribute('hidden')], opener = null, closer = null;
    var cands = Array.prototype.slice.call(document.querySelectorAll('button, [role=button], [aria-controls], a, summary, [onclick], label, [aria-haspopup]'));
    document.querySelectorAll('div, span, li').forEach(function (d) { if (getComputedStyle(d).cursor === 'pointer' && cands.indexOf(d) < 0 && !(d.parentElement && getComputedStyle(d.parentElement).cursor === 'pointer')) cands.push(d); });
    cands = cands.filter(function (c) { return shown(c) && !el.contains(c); });
    var want = ((el.id || '') + ' ' + ((el.querySelector('h1,h2,h3,h4,b,strong') || {}).textContent || '')).toLowerCase();
    cands = rank(cands, function (c) { var t = (c.textContent || '').trim().toLowerCase(); return (el.id && c.getAttribute('aria-controls') === el.id ? -4 : 0) + (t && want.indexOf(t) >= 0 ? -2 : 0) + (/more|filter|open|show|menu|detail/.test(t) ? -1 : 0); });
    for (var c = 0; c < Math.min(cands.length, 40) && !opener; c++) { click(cands[c]); await settle(__STEP__); if (shown(el)) opener = cands[c]; }
    if (!opener) { var cs = getComputedStyle(el); el.removeAttribute('hidden'); if (cs.display === 'none') el.style.setProperty('display', 'block', 'important'); el.style.setProperty('visibility', 'visible', 'important'); el.style.setProperty('opacity', '1', 'important'); el.style.setProperty('transform', 'none', 'important'); }
    await settle(opener ? __SLIDE__ : 10);
    var st = {root: idOf(el), how: opener ? 'button' : 'forced', opener: opener ? idOf(opener) : null, nodes: dump(el), closer: null};
    if (opener) { var inside = rank(Array.prototype.slice.call(el.querySelectorAll('button, [role=button], a, [onclick], [aria-label]')).filter(shown), function (c) { return /close|hide|cancel|done|×|✕|✖|^x$/i.test((c.textContent || '').trim() + ' ' + (c.getAttribute('aria-label') || '')) ? 0 : 1; });
      for (var q = 0; q < Math.min(inside.length, 12) && !closer; q++) { click(inside[q]); await settle(__STEP__ + __SLIDE__); if (!shown(el)) closer = inside[q]; }
      if (!closer) { click(opener); await settle(__STEP__ + __SLIDE__); if (!shown(el)) closer = opener; }
      st.closer = closer ? idOf(closer) : null; }
    if (shown(el)) { el.className = was[0]; if (was[1] === null) el.removeAttribute('style'); else el.setAttribute('style', was[1]); if (was[2]) el.setAttribute('hidden', ''); if (shown(el)) el.style.setProperty('display', 'none', 'important'); }
    res.states.push(st); }
  return res; }
window.addEventListener('load', function () { go().then(function (r) { fetch('/dump', {method: 'POST', body: JSON.stringify(r)}); }, function (e) { fetch('/dump', {method: 'POST', body: JSON.stringify({error: String(e && e.stack || e)})}); }); });
})();</script>"""


def snap(delay=350, states=True, step=15, slide=350):
    return (SNAP.replace("__DELAY__", str(int(delay))).replace("__STATES__", "true" if states else "false")
            .replace("__STEP__", str(int(step))).replace("__SLIDE__", str(int(slide))))
