// The board's theme picker (snakeboard/themes.py): the pick reloads the
// page with ?theme= (the page's Theme is compiled per theme by Shiny),
// the browser remembers pick + mode in localStorage, and a remembered
// pick is restored on load by redirecting to its ?theme= URL. A
// launcher-forced theme (window.__sbTheme.forced) always wins over the
// remembered pick: session picks still apply, but are not stored.
// Dark-only themes force dark mode and hide the switch (server-side).
(function () {
  var cfg = window.__sbTheme || {};
  var THEME_KEY = "snakeboard.theme";
  var MODE_KEY = "snakeboard.mode";

  function params() {
    return new URLSearchParams(window.location.search);
  }
  function currentMode() {
    return document.documentElement.getAttribute("data-bs-theme") || "light";
  }

  document.addEventListener("DOMContentLoaded", function () {
    var p = params();

    // Restore the remembered theme (once: the redirect carries ?theme=).
    if (!cfg.forced && !p.has("theme")) {
      var stored = null;
      try { stored = window.localStorage.getItem(THEME_KEY); } catch (e) { /* private mode */ }
      if (stored && stored !== cfg.current) {
        p.set("theme", stored);
        var storedMode = null;
        try { storedMode = window.localStorage.getItem(MODE_KEY); } catch (e) { }
        if (storedMode && !p.has("mode")) p.set("mode", storedMode);
        window.location.replace(window.location.pathname + "?" + p.toString());
        return;
      }
    }

    // A ?mode= initial hint (e.g. carried across a theme reload).
    if (!cfg.darkOnly && p.has("mode")) {
      var m = p.get("mode");
      if (m === "dark" || m === "light") {
        document.documentElement.setAttribute("data-bs-theme", m);
      }
    }
    if (cfg.darkOnly) {
      document.documentElement.setAttribute("data-bs-theme", "dark");
    }

    // Remember the mode whenever Shiny's dark-mode switch flips it.
    new MutationObserver(function () {
      if (cfg.darkOnly) return;
      try { window.localStorage.setItem(MODE_KEY, currentMode()); } catch (e) { }
    }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-bs-theme"] });

    // The picker: reload with the pick in the URL (and the mode carried).
    var pick = document.getElementById("theme_pick");
    if (pick) {
      pick.addEventListener("change", function () {
        var value = pick.value;
        if (!value) return;
        if (!cfg.forced) {
          try { window.localStorage.setItem(THEME_KEY, value); } catch (e) { }
        }
        var q = params();
        q.set("theme", value);
        if (!cfg.darkOnly) q.set("mode", currentMode());
        window.location.search = q.toString();
      });
    }
  });
})();
