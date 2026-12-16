// Live-page layout audit for a Convrse inventory (paste into the browser console,
// or run through the browser tool). Run on every page (aerial, tower, floor, unit)
// at two screen sizes (1536x730 and 1920x1080) BEFORE calling anything "done".
// Prints PASS / FAIL lines. Any FAIL = not finished.
(async () => {
  const MARGIN = 24, TOL = 4;            // edge margin in px, allowed slack
  const out = [];
  const ok = (c, msg) => out.push((c ? 'PASS ' : 'FAIL ') + msg);
  const vw = innerWidth, vh = innerHeight;

  // 1. Collect visible widgets and their real boxes.
  const boxes = [...document.querySelectorAll('.inv-widget')].map(w => {
    const el = [...w.querySelectorAll('*')].find(e => {
      const r = e.getBoundingClientRect(); return r.width > 8 && r.height > 8;
    }) || w;
    const r = el.getBoundingClientRect();
    return { name: String(el.className).split(' ')[0] || 'widget', l: r.left, t: r.top,
             r: vw - r.right, b: vh - r.bottom, w: r.width, h: r.height,
             cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
  }).filter(b => b.w > 0);

  // 2. Every widget near an edge must sit exactly MARGIN from it.
  for (const b of boxes) {
    for (const side of ['l', 't', 'r', 'b']) {
      if (b[side] < 60) ok(Math.abs(b[side] - MARGIN) <= TOL,
        `${b.name} ${side}-edge ${b[side] | 0}px (want ${MARGIN})`);
    }
  }

  // 3. No two widgets may overlap.
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], c = boxes[j];
    const hit = a.l < vw - c.r && c.l < vw - a.r && a.t < vh - c.b && c.t < vh - a.b;
    if (hit) ok(false, `${a.name} overlaps ${c.name}`);
  }

  // 4. Same-column widgets share one centre line (right column) or left edge (left column).
  const right = boxes.filter(b => b.r < 80), left = boxes.filter(b => b.l < 80);
  if (right.length > 1) ok(Math.max(...right.map(b => b.cx)) - Math.min(...right.map(b => b.cx)) <= TOL,
    `right column centres: ${right.map(b => b.name + '@' + (b.cx | 0)).join(', ')}`);
  if (left.length > 1) ok(Math.max(...left.map(b => b.l)) - Math.min(...left.map(b => b.l)) <= TOL,
    `left column edges: ${left.map(b => b.name + '@' + (b.l | 0)).join(', ')}`);

  // 5. Bottom-centre buttons must really be centred.
  for (const b of boxes.filter(b => b.b < 80 && b.l > 200 && b.r > 200))
    ok(Math.abs(b.cx - vw / 2) <= TOL, `${b.name} centred (cx ${b.cx | 0} vs ${vw / 2})`);

  // 6. Title bar: no leftover template controls, logo not tiny.
  const nav = document.querySelector('.inv-navbar');
  if (nav) {
    const vis = s => [...nav.querySelectorAll(s)].some(e => {
      const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4;
    });
    ok(!vis('.inv-navbar-up'), 'title bar has no UP button');
    ok(!vis('[class*=collapse]'), 'title bar has no collapse arrow');
    const img = nav.querySelector('img');
    if (img) ok(img.getBoundingClientRect().width >= 100, `logo width ${img.getBoundingClientRect().width | 0}px (want >=100)`);
  }

  // 7. No template leftovers from presets (other brands, demo text).
  const txt = document.body.innerText;
  for (const bad of ['Godrej', 'Welcome, Guest', 'Lorem', 'example.com'])
    ok(!txt.includes(bad), `no "${bad}" on page`);

  // 8. Published config sanity: link fields must be real links, not pasted data.
  const slug = new URLSearchParams(location.search).get('project');
  if (slug) {
    const m = await fetch(`/api/p/${slug}/inventory/meta`).then(r => r.json()).catch(() => null);
    if (m) {
      const walk = (o, p) => { if (o && typeof o === 'object') for (const k in o) walk(o[k], p + '.' + k);
        else if (typeof o === 'string' && /url|href|link/i.test(p) && o && !/^https:\/\//.test(o))
          ok(false, `config ${p} is not an https link: ${o.slice(0, 40)}`); };
      walk(m.showcaseConfig, 'showcase');
    }
  }

  console.log(out.join('\n'));
  return out.filter(l => l.startsWith('FAIL')).length + ' FAIL / ' + out.length + ' checks\n' + out.join('\n');
})();
