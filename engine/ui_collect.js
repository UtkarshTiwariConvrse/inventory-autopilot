() => {
  const W = innerWidth, H = innerHeight;
  const label = (e) => {
    const a = e.getAttribute('aria-label') || e.querySelector('[aria-label]')?.getAttribute('aria-label');
    return (a || e.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 40);
  };
  // The box of what is actually drawn: pictures, canvases, icons, text and painted panels.
  // A widget's wrapper can be much bigger than what shows (e.g. the floor mini-map).
  const drawn = (e) => {
    let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
    const take = (r) => { if (r.width < 1 || r.height < 1) return; x1 = Math.min(x1, r.left); y1 = Math.min(y1, r.top); x2 = Math.max(x2, r.right); y2 = Math.max(y2, r.bottom); };
    for (const n of [e, ...e.querySelectorAll('*')]) {
      const st = getComputedStyle(n);
      if (st.visibility === 'hidden' || st.display === 'none' || +st.opacity === 0) continue;
      const painted = /img|canvas|svg|video|button|input|select/i.test(n.tagName)
        || (st.backgroundColor && !/rgba\(0, 0, 0, 0\)|transparent/.test(st.backgroundColor))
        || st.backgroundImage !== 'none' || parseFloat(st.borderTopWidth) > 0
        || [...n.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim());
      if (painted) take(n.getBoundingClientRect());
    }
    return x1 === Infinity ? e.getBoundingClientRect() : { x: x1, y: y1, width: x2 - x1, height: y2 - y1 };
  };
  const items = [...document.querySelectorAll('.inv-widget')].map((e) => {
    const r = drawn(e);
    const fonts = [...e.querySelectorAll('*')].filter((n) => n.childNodes.length && [...n.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim()))
      .map((n) => parseFloat(getComputedStyle(n).fontSize) * (n.getBoundingClientRect().height / (n.offsetHeight || 1)));
    return { cls: e.className.toString().replace('inv-widget', '').trim().slice(0, 60), label: label(e),
             x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height),
             minFont: fonts.length ? Math.round(Math.min(...fonts) * 10) / 10 : null };
  }).filter((o) => o.w > 2 && o.h > 2);
  // Chrome buttons that are not inside a widget wrapper (fullscreen, etc.)
  for (const b of document.querySelectorAll('button[aria-label]')) {
    if (b.closest('.inv-widget')) continue;
    const r = b.getBoundingClientRect();
    const st = getComputedStyle(b);
    if (r.width < 2 || st.visibility === 'hidden' || st.display === 'none' || +st.opacity === 0) continue;
    items.push({ cls: 'loose', label: b.getAttribute('aria-label').slice(0, 40), x: Math.round(r.x), y: Math.round(r.y),
                 w: Math.round(r.width), h: Math.round(r.height), minFont: null });
  }
  return { W, H, items, text: document.body.innerText.slice(0, 20000) };
}
