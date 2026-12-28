(function () {
  const $ = (id) => document.getElementById(id);
  const form = $("finder");
  if (!form) return;
  const cards = [...document.querySelectorAll(".pref-group li")];
  const groups = [...document.querySelectorAll(".pref-group")];
  const homes = new Map(cards.map((li) => [li, li.parentElement]));
  const KEY = "snow-guide-finder";
  const state = { q: "", pref: [], cond: [], sort: "" };
  form.hidden = false;

  // ---------------------------------------------------------------- card facts that depend on today
  const now = new Date();
  const md = (s) => `${Number(s.slice(5, 7))}/${Number(s.slice(8, 10))}`;
  cards.forEach((li) => {
    const start = new Date(li.dataset.start + "T00:00:00+09:00"), end = new Date(li.dataset.end + "T23:59:00+09:00");
    const el = li.querySelector(".state");
    if (now < start) el.textContent = `${md(li.dataset.start)} オープン予定`;
    else if (now > end) el.textContent = "今シーズンは終了";
    else { el.textContent = `営業期間内（〜${md(li.dataset.end)}）`; el.classList.add("on"); }
  });
  fetch("snow_data.json").then((r) => r.json()).then((json) => {
    cards.forEach((li) => {
      const d = json.resorts && json.resorts[li.dataset.snow];
      if (!d || !d.available) return;
      const cm = d.amount ?? d.top ?? d.mid ?? d.base;
      if (cm != null) li.querySelector(".snow").textContent = `積雪 ${cm}cm`;
    });
  }).catch(() => {});

  // ---------------------------------------------------------------- filter / sort
  const norm = (s) => s.normalize("NFKC").toLowerCase().replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60));
  const SORTS = {
    price: { val: (d) => Number(d.price), dir: 1, show: () => "" },
    run: { val: (d) => (d.run ? Number(d.run) : null), dir: -1, show: (v) => `最長滑走 ${v.toLocaleString()}m` },
    rank: { val: (d) => (d.rank ? Number(d.rank) : null), dir: 1, show: (v) => `混雑しにくさ ${v}位` },
  };
  const NOTES = {
    price: "日程で料金が変わるゲレンデは、いちばん安い日の料金で並べています。",
    run: "最長滑走の数値を載せていないゲレンデは最後に並べています。",
    rank: "駐車場台数などから計算した参考値です。計算できないゲレンデは最後に並べています。",
  };

  function apply() {
    const words = norm(state.q).split(/\s+/).filter(Boolean);
    const hit = cards.filter((li) => {
      const d = li.dataset;
      return (!state.pref.length || state.pref.includes(d.pref)) &&
        state.cond.every((c) => d[c]) &&
        words.every((w) => norm(d.search).includes(w));
    });
    const s = SORTS[state.sort], sorted = $("sorted");
    cards.forEach((li) => { li.hidden = !hit.includes(li); homes.get(li).appendChild(li); li.querySelector(".sortval").textContent = ""; });
    if (s) {
      const v = (li) => s.val(li.dataset);
      hit.slice().sort((a, b) => (v(a) === null) - (v(b) === null) || (v(a) - v(b)) * s.dir)
        .forEach((li) => { sorted.appendChild(li); if (v(li) !== null) li.querySelector(".sortval").textContent = s.show(v(li)); });
    }
    sorted.hidden = !s || !hit.length;
    groups.forEach((g) => {
      const n = hit.filter((li) => li.dataset.pref === g.dataset.pref).length;
      g.hidden = !!s || !n;
      g.querySelector(".count").textContent = `${n}件`;
    });
    const narrowed = !!(words.length || state.pref.length || state.cond.length);
    $("hitCount").textContent = narrowed ? `${cards.length}件中 ${hit.length}件` : `全${cards.length}件`;
    $("reset").hidden = !narrowed;
    $("noHit").hidden = hit.length > 0;
    $("sortNote").hidden = !s;
    $("sortNote").textContent = NOTES[state.sort] || "";
    try { sessionStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* 保存できなくても絞り込みは動く */ }
  }

  function paint() {
    $("q").value = state.q;
    $("sort").value = state.sort;
    form.querySelectorAll("[data-pref]").forEach((b) => b.setAttribute("aria-pressed", state.pref.includes(b.dataset.pref)));
    form.querySelectorAll("[data-cond]").forEach((b) => b.setAttribute("aria-pressed", state.cond.includes(b.dataset.cond)));
  }

  form.addEventListener("submit", (e) => e.preventDefault());
  form.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.id === "reset") { state.q = ""; state.pref = []; state.cond = []; }
    else {
      const k = b.dataset.pref ? "pref" : "cond", v = b.dataset[k];
      state[k] = state[k].includes(v) ? state[k].filter((x) => x !== v) : [...state[k], v];
    }
    paint();
    apply();
  });
  $("q").addEventListener("input", (e) => { state.q = e.target.value; apply(); });
  $("sort").addEventListener("change", (e) => { state.sort = e.target.value; apply(); });

  // 各ゲレンデのページから戻ったときに、直前の条件を復元する
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY) || "{}");
    if (typeof saved.q === "string") state.q = saved.q;
    if (saved.sort in SORTS) state.sort = saved.sort;
    ["pref", "cond"].forEach((k) => {
      if (Array.isArray(saved[k])) state[k] = saved[k].filter((v) => form.querySelector(`[data-${k}="${CSS.escape(v)}"]`));
    });
  } catch (e) { /* 壊れた保存値は無視する */ }
  paint();
  apply();
})();
