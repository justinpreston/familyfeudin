/* Family Feudin' - shared browser helpers.
   Feud.connect() long-polls the server: updates arrive as soon as anything
   changes, and the connection repairs itself after Wi-Fi blips or restarts. */
(function () {
  "use strict";
  var Feud = (window.Feud = {});

  Feud.$ = function (id) { return document.getElementById(id); };
  Feud.el = function (tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  Feud.strikeCount = function (n) {
    return (n === 3 ? "Three" : String(n)) + (n === 1 ? " strike" : " strikes");
  };
  Feud.sleep = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };

  // ---- PIN: from ?pin=, else remembered on this device (convenience only)
  Feud.getPin = function () {
    var u = new URLSearchParams(location.search).get("pin");
    if (u) { try { localStorage.setItem("feud_pin", u); } catch (e) {} return u.trim(); }
    try { return (localStorage.getItem("feud_pin") || "").trim(); } catch (e) { return ""; }
  };
  Feud.setPin = function (p) { try { localStorage.setItem("feud_pin", p); } catch (e) {} };

  Feud.pinGate = function (message) {
    return new Promise(function (resolve) {
      var gate = Feud.el("div", "pin-gate");
      gate.innerHTML = '<form><h1 class="gold-text">Host PIN</h1>' +
        '<p>Enter the 6-digit PIN shown in the Terminal window on the Mac.</p>' +
        '<input inputmode="numeric" pattern="[0-9]*" maxlength="6" autocomplete="off" aria-label="Host PIN">' +
        '<div class="err"></div><button class="btn gold" style="width:100%" type="submit">Unlock</button></form>';
      gate.querySelector(".err").textContent = message || "";
      document.body.appendChild(gate);
      var input = gate.querySelector("input");
      setTimeout(function () { input.focus(); }, 50);
      gate.querySelector("form").addEventListener("submit", function (e) {
        e.preventDefault();
        var p = input.value.trim();
        Feud.setPin(p);
        gate.remove();
        resolve(p);
      });
    });
  };

  var toastTimer;
  Feud.toast = function (msg, isErr) {
    var t = Feud.$("toast");
    if (!t) { t = Feud.el("div"); t.id = "toast"; t.setAttribute("role", "status"); document.body.appendChild(t); }
    t.textContent = msg;
    t.className = "show" + (isErr ? " err" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.className = isErr ? "err" : ""; }, 2800);
  };

  /* connect({role:'board'|'host', onState(state), onConn(bool), onPending(bool)})
     returns {send(action, payload, button) -> Promise, current()} */
  Feud.connect = function (opts) {
    var role = opts.role, pin = role === "host" ? Feud.getPin() : "";
    var ver = -1, boot = "", ctrl = null, kicking = false, state = null, connected = null;

    function setConn(ok) {
      if (ok === connected) return;
      connected = ok;
      if (opts.onConn) opts.onConn(ok);
    }
    var sigAt = 0, lastSig = "";
    function accept(s) {
      if (s.boot !== boot || s.version > ver || !state) {
        // Stamp the time whenever the screen layout changes (phase / team / question / clock phase),
        // so a double-tap can't hit the button that just appeared in the same spot.
        var sig = [s.phase, s.run && s.run.team, s.run && s.run.qi, s.run && s.run.qphase].join("|");
        if (sig !== lastSig) { lastSig = sig; sigAt = Date.now(); }
        boot = s.boot; ver = s.version; state = s;
        // The answer key was switched to another edition: reload to pick up its name and colors.
        var ed = s.edition, mine = document.documentElement.getAttribute("data-edition");
        if (ed && mine && mine !== [ed.skin, ed.title, ed.tagline].join("|")) { location.reload(); return; }
        opts.onState(s);
      }
    }
    function kick() { if (ctrl) { kicking = true; ctrl.abort(); } }

    async function loop() {
      var backoff = 400;
      for (;;) {
        if (role === "host" && !pin) pin = await Feud.pinGate();
        ctrl = window.AbortController ? new AbortController() : null;
        var timer = setTimeout(function () { if (ctrl) ctrl.abort(); }, 10000);
        try {
          var url = "/api/state?role=" + role + "&v=" + ver + "&boot=" + encodeURIComponent(boot) +
                    (pin ? "&pin=" + encodeURIComponent(pin) : "");
          var r = await fetch(url, { cache: "no-store", signal: ctrl ? ctrl.signal : undefined });
          clearTimeout(timer);
          if (r.status === 403) { setConn(false); pin = await Feud.pinGate("That PIN didn't work."); continue; }
          if (!r.ok) throw new Error("HTTP " + r.status);
          var s = await r.json();
          setConn(true); backoff = 400;
          accept(s);
        } catch (e) {
          clearTimeout(timer);
          if (kicking) { kicking = false; continue; }
          setConn(false);
          await Feud.sleep(backoff);
          backoff = Math.min(backoff * 2, 3000);
        }
      }
    }

    var inFlight = false;
    function canSend() {
      if (inFlight) Feud.toast("Still sending the previous action. Tap again when it finishes.");
      return !!state && !inFlight;
    }
    async function send(action, payload, btn) {
      if (role === "host" && Date.now() - sigAt < 600) return false; // ignore taps right after the screen changed
      if (!canSend()) return false;
      inFlight = true;
      if (btn) btn.classList.add("busy");
      if (opts.onPending) opts.onPending(true);
      var ac = window.AbortController ? new AbortController() : null;
      var t = setTimeout(function () { if (ac) ac.abort(); }, 6000);
      try {
        var r = await fetch("/api/action", {
          method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" },
          signal: ac ? ac.signal : undefined,
          body: JSON.stringify({ action: action, payload: payload || {}, pin: pin, v: state.version })
        });
        if (r.status === 403) { pin = await Feud.pinGate("That PIN didn't work."); return false; }
        var res = await r.json().catch(function () { return {}; });
        if (res.state) accept(res.state);
        if (!r.ok) { Feud.toast(res.error || "Not allowed right now", true); return false; }
        return true;
      } catch (e) {
        setConn(false);
        Feud.toast("Couldn’t confirm the action. Check the updated board before trying again.", true);
        return false;
      } finally {
        clearTimeout(t);
        inFlight = false;
        if (opts.onPending) opts.onPending(false);
        if (btn) btn.classList.remove("busy");
      }
    }

    document.addEventListener("visibilitychange", function () { if (!document.hidden) kick(); });
    window.addEventListener("pageshow", kick);
    window.addEventListener("online", kick);
    loop();
    return { send: send, canSend: canSend, current: function () { return state; }, pin: function () { return pin; },
             connected: function () { return connected; } };
  };

  // ---- Board audio (browsers require one click first)
  var actx = null;
  Feud.enableSound = function () {
    try {
      actx = actx || new (window.AudioContext || window.webkitAudioContext)();
      if (actx.state !== "running") {
        actx.resume();
        // Safari only truly unlocks after a sound starts inside the click: play one silent sample.
        var b = actx.createBuffer(1, 1, 22050), src = actx.createBufferSource();
        src.buffer = b; src.connect(actx.destination); src.start(0);
      }
    } catch (e) {}
  };
  Feud.soundOn = function () { return !!actx && actx.state === "running"; };
  // Browsers (Safari especially) can pause audio after a while, or when the tab was hidden.
  // Try to wake it before every sound; once a page was clicked, resume() is allowed.
  function ready() {
    if (!actx) return false;
    if (actx.state !== "running") { try { actx.resume(); } catch (e) {} }
    return actx.state !== "closed";
  }
  function tone(f, start, dur, type, gain, f2) {
    if (!ready()) return;
    var o = actx.createOscillator(), g = actx.createGain(), t = actx.currentTime + start;
    o.type = type || "sine";
    o.frequency.setValueAtTime(f, t);
    if (f2) o.frequency.exponentialRampToValueAtTime(f2, t + dur);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(gain || 0.25, t + 0.015);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g); g.connect(actx.destination); o.start(t); o.stop(t + dur + 0.05);
  }
  var clips = new Map();
  var cue = null;
  var cueId = 0;
  function loadClip(name) {
    if (!clips.has(name)) {
      var loading = fetch("/static/sounds/" + name + ".wav").then(function (response) {
        if (!response.ok) throw new Error("Could not load " + name);
        return response.arrayBuffer();
      }).then(function (data) {
        return new Promise(function (resolve, reject) { actx.decodeAudioData(data, resolve, reject); });
      }).then(function (buffer) {
        // Skip the quiet lead-in so the cue lands with the board animation.
        var limit = Math.min(buffer.length, buffer.sampleRate * 3), onset = limit;
        for (var channel = 0; channel < buffer.numberOfChannels; channel++) {
          var samples = buffer.getChannelData(channel);
          for (var frame = 0; frame < onset; frame++) {
            if (Math.abs(samples[frame]) > .015) { onset = frame; break; }
          }
        }
        return { buffer: buffer, offset: onset === limit ? 0 : Math.max(0, onset / buffer.sampleRate - .08) };
      }).catch(function (error) {
        clips.delete(name);
        throw error;
      });
      clips.set(name, loading);
    }
    return clips.get(name);
  }
  Feud.preloadSounds = function (names) {
    if (!actx) return;
    names.forEach(function (name) { loadClip(name).catch(function () {}); });
  };
  Feud.stopSound = function () {
    cueId++;
    if (cue) { cue.stop(); cue = null; }
  };
  Feud.playSound = function (name, loop) {
    if (!actx || actx.state === "closed") return;
    Feud.stopSound();
    var id = cueId;
    var resumed = actx.state === "running" ? Promise.resolve() : actx.resume();
    Promise.all([loadClip(name), resumed]).then(function (loaded) {
      var clip = loaded[0];
      if (id !== cueId || actx.state !== "running") return;
      var source = actx.createBufferSource();
      source.buffer = clip.buffer;
      source.loop = !!loop;
      if (loop) source.loopStart = clip.offset;
      source.connect(actx.destination);
      source.onended = function () { if (cue === source) cue = null; };
      cue = source;
      source.start(0, clip.offset);
    }).catch(function (error) { console.warn(error); });
  };
  Feud.sfx = {
    unlock: function () { tone(988, 0, .18, "triangle", .2); },
    tick: function () { tone(1400, 0, .08, "square", .1); }
  };
  /* ---- Physical buzzers --------------------------------------------------
     Works with buzzers that act like a keyboard (send a key press) or a game
     controller (Gamepad API). Each buzzer is "learned" once as LEFT or RIGHT.
     Only the focused window listens, so a press is never sent twice.
     opts: { config(): state.buzzers, pin(): string|"" } */
  Feud.listenForBuzzers = function (opts) {
    var IGNORE = { Shift: 1, Control: 1, Alt: 1, Meta: 1, CapsLock: 1, Tab: 1, Escape: 1, Fn: 1 };
    var learnUntil = 0, learnSide = null, lastCfg = null, lastSent = {};

    function cfg() { return opts.config() || {}; }
    function learning() {
      var c = cfg();
      if (c !== lastCfg) { lastCfg = c; learnSide = c.learning; learnUntil = c.learning ? Date.now() + (c.learnLeft || 0) * 1000 : 0; }
      return learnSide && Date.now() < learnUntil;
    }
    function matches(id) {
      var c = cfg();
      return (c.left && c.left.id === id) || (c.right && c.right.id === id);
    }
    function post(id, label) {
      var now = Date.now();
      if (lastSent[id] && now - lastSent[id] < 250) return; // debounce bouncy switches
      lastSent[id] = now;
      fetch("/api/buzz", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ input: { id: id, label: label }, pin: opts.pin ? opts.pin() : "" }) }).catch(function () {});
    }
    function handle(id, label) {
      if (learning() || matches(id)) { post(id, label); return true; }
      return false;
    }

    // Keyboard-style buzzers. Capture phase, so a buzzer key never triggers page shortcuts.
    window.addEventListener("keydown", function (e) {
      if (e.repeat || IGNORE[e.key]) return;
      var tag = (document.activeElement || {}).tagName;
      if ((tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") && !learning()) return;
      var label = e.key && e.key.length === 1 ? "Key " + e.key.toUpperCase() : (e.key || e.code);
      if (handle("key:" + e.code, label)) { e.preventDefault(); e.stopImmediatePropagation(); }
    }, true);

    // Gamepad-style buzzers: poll for button presses (rising edge only).
    var prev = {};
    function poll() {
      try {
        if (navigator.getGamepads && document.hasFocus()) {
          var pads = navigator.getGamepads();
          for (var p = 0; p < pads.length; p++) {
            var gp = pads[p];
            if (!gp) continue;
            for (var b = 0; b < gp.buttons.length; b++) {
              var key = "pad" + gp.index + ":b" + b, down = gp.buttons[b].pressed || gp.buttons[b].value > 0.5;
              if (down && !prev[key]) handle(key, "Controller " + (gp.index + 1) + " · button " + (b + 1));
              prev[key] = down;
            }
          }
        }
      } catch (e) {}
      requestAnimationFrame(poll);
    }
    requestAnimationFrame(poll);
  };
})();
