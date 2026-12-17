(function () {
  var KEY = "sda-theme";
  var LEGACY = "sda-mako-theme";
  var root = document.documentElement;

  var CHOICES = {
    "": { id: "", pack: "materia", scheme: "dark", mako: "", label: "Azul clássico", group: "Materia UI" },
    mako: { id: "mako", pack: "materia", scheme: "dark", mako: "mako", label: "Mako", group: "Materia UI" },
    crimson: { id: "crimson", pack: "materia", scheme: "dark", mako: "crimson", label: "Carmesim", group: "Materia UI" },
    amethyst: { id: "amethyst", pack: "materia", scheme: "dark", mako: "amethyst", label: "Ametista", group: "Materia UI" },
    midnight: { id: "midnight", pack: "materia", scheme: "dark", mako: "midnight", label: "Meia-noite", group: "Materia UI" },
    gold: { id: "gold", pack: "materia", scheme: "dark", mako: "gold", label: "Ouro", group: "Materia UI" },
    "pico-light": { id: "pico-light", pack: "pico", scheme: "light", label: "Pico claro", group: "Pico CSS" },
    "pico-dark": { id: "pico-dark", pack: "pico", scheme: "dark", label: "Pico escuro", group: "Pico CSS" },
    "water-light": { id: "water-light", pack: "water", scheme: "light", label: "Water claro", group: "Water.css" },
    "water-dark": { id: "water-dark", pack: "water", scheme: "dark", label: "Water escuro", group: "Water.css" },
    nes: { id: "nes", pack: "nes", scheme: "dark", label: "NES.css", group: "NES.css" },
    win98: { id: "win98", pack: "win98", scheme: "light", label: "98.css", group: "98.css" },
    "bootstrap-light": { id: "bootstrap-light", pack: "bootstrap", scheme: "light", label: "Bootstrap claro", group: "Bootstrap" },
    "bootstrap-dark": { id: "bootstrap-dark", pack: "bootstrap", scheme: "dark", label: "Bootstrap escuro", group: "Bootstrap" },
  };

  var ORDER = [
    "", "mako", "crimson", "amethyst", "midnight", "gold",
    "pico-light", "pico-dark",
    "water-light", "water-dark",
    "nes",
    "win98",
    "bootstrap-light", "bootstrap-dark",
  ];

  function packPlan(choice) {
    if (choice.pack === "materia") {
      return { before: ["materia/mako.min.css"], after: [] };
    }
    if (choice.pack === "pico") {
      return { before: ["themes/pico/pico.min.css"], after: ["themes/skin.css", "themes/pico/pack.css"] };
    }
    if (choice.pack === "water") {
      var water = choice.scheme === "dark" ? "themes/water/dark.min.css" : "themes/water/light.min.css";
      return { before: [water], after: ["themes/skin.css", "themes/water/pack.css"] };
    }
    if (choice.pack === "nes") {
      return { before: ["themes/nes/nes.min.css"], after: ["themes/skin.css", "themes/nes/pack.css"] };
    }
    if (choice.pack === "win98") {
      return { before: ["themes/win98/98.css"], after: ["themes/skin.css", "themes/win98/pack.css"] };
    }
    if (choice.pack === "bootstrap") {
      return { before: ["themes/bootstrap/bootstrap.min.css"], after: ["themes/skin.css", "themes/bootstrap/pack.css"] };
    }
    return { before: ["materia/mako.min.css"], after: [] };
  }

  function packFiles(choice) {
    var plan = packPlan(choice);
    return plan.before.concat(plan.after);
  }

  function normalize(value) {
    if (!value || value === "classic" || value === "blue" || value === "materia") return "";
    if (CHOICES[value]) return value;
    return "";
  }

  function readStored() {
    try {
      var stored = localStorage.getItem(KEY);
      if (stored == null || stored === "") {
        stored = localStorage.getItem(LEGACY) || "";
      }
      return normalize(stored);
    } catch (err) {
      return "";
    }
  }

  function choiceOf(id) {
    return CHOICES[normalize(id)];
  }

  function themeBase() {
    return (root.getAttribute("data-sda-theme-base") || "vendor").replace(/\/$/, "");
  }

  function withVersion(url) {
    var version = root.getAttribute("data-sda-asset-v");
    if (!version) return url;
    return url + (url.indexOf("?") >= 0 ? "&" : "?") + "v=" + encodeURIComponent(version);
  }

  function packHref(path) {
    return withVersion(themeBase() + "/" + path);
  }

  function siteHref() {
    var site = root.getAttribute("data-sda-site-css") || "";
    return site ? withVersion(site) : "";
  }

  function addLink(href, role) {
    var link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = href;
    link.setAttribute("data-sda-css", role);
    document.head.appendChild(link);
    return link;
  }

  function stamp(choice) {
    root.setAttribute("data-sda-pack", choice.pack);
    root.setAttribute("data-sda-choice", choice.id);
    root.setAttribute("data-sda-scheme", choice.scheme);
    if (choice.pack === "materia") {
      if (choice.mako) root.setAttribute("data-mako-theme", choice.mako);
      else root.removeAttribute("data-mako-theme");
    } else {
      root.removeAttribute("data-mako-theme");
    }
    if (choice.pack === "pico") root.setAttribute("data-theme", choice.scheme);
    else root.removeAttribute("data-theme");
    if (choice.pack === "bootstrap") root.setAttribute("data-bs-theme", choice.scheme);
    else root.removeAttribute("data-bs-theme");
  }

  function persist(choice) {
    try {
      localStorage.setItem(KEY, choice.id);
      localStorage.setItem(LEGACY, choice.pack === "materia" ? choice.mako : choice.id);
    } catch (err) {}
  }

  function packLinkHrefs() {
    return Array.prototype.map.call(
      document.querySelectorAll('link[data-sda-css="pack"]'),
      function (link) { return link.getAttribute("href"); }
    );
  }

  function hasHref(href) {
    return packLinkHrefs().indexOf(href) !== -1;
  }

  function mountInitial(choice) {
    var plan = packPlan(choice);
    plan.before.forEach(function (path) { addLink(packHref(path), "pack"); });
    var site = siteHref();
    if (site) addLink(site, "site");
    plan.after.forEach(function (path) { addLink(packHref(path), "pack"); });
  }

  function swapPack(choice, done) {
    var wanted = packFiles(choice).map(packHref);
    var missing = wanted.filter(function (href) { return !hasHref(href); });
    var pending = missing.length;
    var finished = false;

    function finish() {
      if (finished) return;
      finished = true;
      var plan = packPlan(choice);
      var order = plan.before.map(packHref);
      var site = siteHref();
      if (site) order.push(site);
      order = order.concat(plan.after.map(packHref));
      order.forEach(function (href) {
        var link = document.querySelector('link[data-sda-css][href="' + href + '"]');
        if (link) document.head.appendChild(link);
      });
      document.querySelectorAll('link[data-sda-css="pack"]').forEach(function (link) {
        if (wanted.indexOf(link.getAttribute("href")) === -1) link.remove();
      });
      if (done) done();
    }

    if (!pending) {
      finish();
      return;
    }
    missing.forEach(function (href) {
      var link = addLink(href, "pack");
      function settle() {
        pending -= 1;
        if (pending <= 0) finish();
      }
      link.addEventListener("load", settle);
      link.addEventListener("error", settle);
      if (link.sheet) settle();
    });
    setTimeout(finish, 4000);
  }

  var initial = choiceOf(readStored());
  stamp(initial);
  mountInitial(initial);

  window.SdaThemes = {
    KEY: KEY,
    LEGACY: LEGACY,
    ORDER: ORDER,
    CHOICES: CHOICES,
    normalize: normalize,
    readStored: readStored,
    choiceOf: choiceOf,
    stamp: stamp,
    persist: persist,
    swapPack: swapPack,
    packFiles: packFiles,
  };
})();
