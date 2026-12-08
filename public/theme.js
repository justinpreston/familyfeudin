/* Neighborhood Family Feud - light / dark look.
   Loaded in <head> so the page paints in the right look straight away.
   The choice is remembered per device ("dark" is the default, "auto"
   follows the device's system setting). Any element with
   data-theme-toggle cycles Dark -> Light -> Auto on click; any <select>
   with data-theme-select picks one directly. Other tabs on the same
   computer (for example the TV board and the setup page) follow along. */
(function () {
  "use strict";
  var KEY = "feud_theme";
  var CHOICES = ["dark", "light", "auto"];
  var LABELS = { dark: "☾ Dark", light: "☀ Light", auto: "◐ Auto" };
  var media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;

  function stored() {
    try {
      var v = localStorage.getItem(KEY);
      return CHOICES.indexOf(v) >= 0 ? v : "dark";
    } catch (e) { return "dark"; }
  }
  function resolve(choice) {
    if (choice === "auto") return media && media.matches ? "light" : "dark";
    return choice;
  }
  function apply() {
    var choice = stored();
    document.documentElement.setAttribute("data-theme", resolve(choice));
    document.documentElement.setAttribute("data-theme-choice", choice);
    var btns = document.querySelectorAll("[data-theme-toggle]");
    for (var i = 0; i < btns.length; i++) {
      btns[i].textContent = LABELS[choice];
      btns[i].setAttribute("title", "Screen look: " + choice + " (click to change)");
    }
    var sels = document.querySelectorAll("select[data-theme-select]");
    for (var j = 0; j < sels.length; j++) sels[j].value = choice;
  }
  function set(choice) {
    if (CHOICES.indexOf(choice) < 0) return;
    try { localStorage.setItem(KEY, choice); } catch (e) {}
    apply();
  }
  function cycle() { set(CHOICES[(CHOICES.indexOf(stored()) + 1) % CHOICES.length]); }

  window.FeudTheme = { get: stored, current: function () { return resolve(stored()); }, set: set, cycle: cycle };

  apply();
  if (media) {
    var onChange = function () { if (stored() === "auto") apply(); };
    if (media.addEventListener) media.addEventListener("change", onChange);
    else if (media.addListener) media.addListener(onChange);
  }
  window.addEventListener("storage", function (e) { if (e.key === KEY) apply(); });
  document.addEventListener("DOMContentLoaded", function () {
    var sels = document.querySelectorAll("select[data-theme-select]");
    for (var j = 0; j < sels.length; j++) {
      if (!sels[j].options.length) {
        [["dark", "Dark"], ["light", "Light"], ["auto", "Match this device"]].forEach(function (o) {
          var opt = document.createElement("option");
          opt.value = o[0]; opt.textContent = o[1];
          sels[j].appendChild(opt);
        });
      }
      sels[j].addEventListener("change", function (e) { set(e.target.value); });
    }
    document.addEventListener("click", function (e) {
      var t = e.target.closest && e.target.closest("[data-theme-toggle]");
      if (t) { e.preventDefault(); cycle(); }
    });
    apply();
  });
})();
