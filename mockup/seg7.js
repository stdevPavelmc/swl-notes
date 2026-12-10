// Draws a 7-segment LED frequency readout into elements with data-freq="<Hz>".
// Digits are drawn as SVG polygons (as the real widget will be drawn with QPainter).
(function () {
  const SEG = { // a b c d e f g
    0: "1111110", 1: "0110000", 2: "1101101", 3: "1111001", 4: "0110011",
    5: "1011011", 6: "1011111", 7: "1110000", 8: "1111111", 9: "1111011"
  };
  const ON = "#3dff5a", OFF = "#0d2a12", GLOW = "drop-shadow(0 0 3px rgba(61,255,90,.75))";

  function digitSVG(d, lit, w, h, hover) {
    const t = w * 0.17, g = t * 0.18, sk = w * 0.10; // thickness, gap, skew
    const X = (x, y) => (x + sk * (1 - y / h)).toFixed(1) + "," + y.toFixed(1);
    const hs = (x1, x2, y) => [X(x1 + g, y), X(x1 + g + t/2, y - t/2), X(x2 - g - t/2, y - t/2),
                               X(x2 - g, y), X(x2 - g - t/2, y + t/2), X(x1 + g + t/2, y + t/2)].join(" ");
    const vs = (x, y1, y2) => [X(x, y1 + g), X(x + t/2, y1 + g + t/2), X(x + t/2, y2 - g - t/2),
                               X(x, y2 - g), X(x - t/2, y2 - g - t/2), X(x - t/2, y1 + g + t/2)].join(" ");
    const L = t/2 + 1, R = w - sk - t/2 - 1, T = t/2 + 1, M = h / 2, B = h - t/2 - 1;
    const polys = [hs(L, R, T), vs(R, T, M), vs(R, M, B), hs(L, R, B), vs(L, M, B), vs(L, T, M), hs(L, R, M)];
    const pat = SEG[d];
    let s = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">`;
    if (hover) {
      s += `<rect x="0" y="0" width="${w}" height="${h/2}" fill="rgba(61,255,90,.10)" rx="3"/>`;
      s += `<text x="${w/2}" y="${h*0.16}" text-anchor="middle" font-size="${h*0.13}" fill="rgba(61,255,90,.55)">▲</text>`;
      s += `<text x="${w/2}" y="${h*0.97}" text-anchor="middle" font-size="${h*0.13}" fill="rgba(61,255,90,.30)">▼</text>`;
    }
    polys.forEach((p, i) => {
      const on = lit && pat[i] === "1";
      s += `<polygon points="${p}" fill="${on ? ON : OFF}" ${on ? `style="filter:${GLOW}"` : ""}/>`;
    });
    return s + "</svg>";
  }
  function dotSVG(h, lit) {
    const r = h * 0.055;
    return `<svg width="${r*3.4}" height="${h}"><circle cx="${r*1.4}" cy="${h - r*1.6}" r="${r}" fill="${lit ? ON : OFF}" ${lit ? `style="filter:${GLOW}"` : ""}/></svg>`;
  }
  document.querySelectorAll("[data-freq]").forEach(el => {
    const hz = String(el.dataset.freq).padStart(10, "0");
    const h = +(el.dataset.h || 58), w = Math.round(h * 0.58);
    const hoverIdx = el.dataset.hover !== undefined ? +el.dataset.hover : -1;
    const firstSig = hz.search(/[1-9]/);
    let html = "";
    for (let i = 0; i < 10; i++) {
      const lit = i >= firstSig || i === 9;
      html += digitSVG(+hz[i], lit, w, h, i === hoverIdx);
      if (i === 0 || i === 3 || i === 6) html += dotSVG(h, i + 1 > firstSig);
    }
    el.innerHTML = html;
  });
})();
