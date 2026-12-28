// Screen colours shared by the Ground Station and Vision. The choice is kept in a cookie because cookies, unlike
// localStorage, are shared between ports: choosing it in one app (:8080) also changes the other (:8090).
(() => {
  const THEMES = { dark: "Dark", sun: "Sunlight", yellow: "Yellow on black" };
  const read = () => (document.cookie.match(/(?:^|; )theme=(\w+)/) || [])[1];
  const apply = () => { const t = read(); document.documentElement.dataset.theme = THEMES[t] ? t : "dark"; };
  const css = document.createElement("style");
  css.textContent = `
    :root[data-theme=sun] { color-scheme: light; --bg: #ffffff; --card: #ffffff; --panel: #ffffff; --btn: #eceaf0; --tint: #e6d3fb; --line: #6b6478; --purple: #6a0dad; --lilac: #6a0dad;
      --snow: #000000; --dim: #35303d; --veil: rgba(255, 255, 255, .92); --ok: #00a152; --warn: #8a4b00; --red: #b3121d; --mark: #ffc400; --bad: #a30000; }
    :root[data-theme=yellow] { --bg: #000000; --card: #000000; --panel: #000000; --btn: #1c1a00; --tint: #4a4300; --line: #b8a800; --purple: #ffe600; --lilac: #ffffff; --on: #000000;
      --snow: #ffe600; --dim: #fff7b0; --veil: rgba(0, 0, 0, .92); --mark: #ffffff; }
    .themepick { font: inherit; color: var(--snow); background: var(--btn); border: 1px solid var(--line); border-radius: 8px; min-height: 40px; padding: 8px 10px; }`;
  document.head.append(css);
  apply();
  addEventListener("focus", apply);   // changed in the other app's tab
  addEventListener("DOMContentLoaded", () => document.querySelectorAll(".themepick").forEach(s => {
    s.innerHTML = Object.entries(THEMES).map(([k, n]) => `<option value="${k}">${n}</option>`).join("");
    s.value = document.documentElement.dataset.theme;
    s.onchange = () => { document.cookie = `theme=${s.value}; path=/; max-age=31536000; SameSite=Lax`; apply(); };
    addEventListener("focus", () => { s.value = document.documentElement.dataset.theme; });
  }));
})();
