// The dashboard's script. First, one view at a time, chosen by the address's #name.
// #<view> opens that view. Any other #name that is an element on the page (a phase, a card in a
// diagram's list, a flow, a glossary term) opens the view holding it and scrolls to it, unfolding
// it if it folds. Inlined by dashboard.py.
(function () {
  var sections = Array.prototype.slice.call(document.querySelectorAll("section.view"));
  var views = sections.map(function (s) { return s.id.replace(/^view-/, ""); });
  function show() {
    var name = (location.hash || "").slice(1), target = null, view = "board";
    if (views.indexOf(name) >= 0) {
      view = name;
    } else if (name && /^[A-Za-z0-9-]+$/.test(name)) {
      target = document.getElementById(name);
      var holder = target && target.closest("section.view");
      if (holder) { view = holder.id.replace(/^view-/, ""); } else { target = null; }
    }
    sections.forEach(function (s) { s.hidden = s.id !== "view-" + view; });
    document.querySelectorAll(".tabs a").forEach(function (a) {
      if (a.getAttribute("href") === "#" + view) { a.setAttribute("aria-current", "page"); }
      else { a.removeAttribute("aria-current"); }
    });
    if (target) {
      if (target.tagName === "DETAILS") { target.open = true; }
      target.classList.add("flash");
      setTimeout(function () { target.classList.remove("flash"); }, 1600);
      target.scrollIntoView({ block: "start" });
    }
  }
  window.addEventListener("hashchange", show);
  show();
})();

// Light or dark: the page opens light (set in the head before anything paints) and this button
// switches it, remembered per viewer. If the host sets its own theme on the page afterwards, the
// viewer's choice is put back, a few times at most, so the two can never fight in a loop.
(function () {
  var KEY = "thalam-theme", root = document.documentElement;
  var button = document.getElementById("theme-toggle");
  var chosen = root.getAttribute("data-theme") === "dark" ? "dark" : "light", restores = 0;
  function apply() {
    root.setAttribute("data-theme", chosen);
    if (button) {
      button.textContent = chosen === "dark" ? "Light mode" : "Dark mode";
      button.setAttribute("aria-pressed", chosen === "dark" ? "true" : "false");
    }
  }
  if (button) {
    button.addEventListener("click", function () {
      chosen = chosen === "dark" ? "light" : "dark";
      try { localStorage.setItem(KEY, chosen); } catch (e) { /* the choice lasts this visit */ }
      apply();
    });
  }
  if (typeof MutationObserver !== "undefined") {
    new MutationObserver(function () {
      if (root.getAttribute("data-theme") !== chosen && restores < 5) { restores += 1; apply(); }
    }).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
  }
  apply();
})();
