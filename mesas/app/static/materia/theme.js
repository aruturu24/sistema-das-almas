(function () {
  var KEY = "sda-mako-theme";
  var THEMES = [
    { id: "", label: "Azul clássico" },
    { id: "mako", label: "Mako" },
    { id: "crimson", label: "Carmesim" },
    { id: "amethyst", label: "Ametista" },
    { id: "midnight", label: "Meia-noite" },
    { id: "gold", label: "Ouro" },
  ];

  function normalize(value) {
    if (!value || value === "classic" || value === "blue") return "";
    for (var i = 0; i < THEMES.length; i += 1) {
      if (THEMES[i].id === value) return value;
    }
    return "";
  }

  function apply(theme) {
    var next = normalize(theme);
    var root = document.documentElement;
    if (next) root.setAttribute("data-mako-theme", next);
    else root.removeAttribute("data-mako-theme");
    try {
      localStorage.setItem(KEY, next);
    } catch (err) {}
    document.querySelectorAll("[data-sda-theme-option]").forEach(function (btn) {
      var id = btn.getAttribute("data-sda-theme-option") || "";
      btn.setAttribute("aria-checked", String(id === next));
      if (id === next) btn.setAttribute("data-selected", "");
      else btn.removeAttribute("data-selected");
    });
    var label = document.getElementById("sda-theme-label");
    if (label) {
      var found = THEMES.find(function (item) {
        return item.id === next;
      });
      label.textContent = found ? found.label : "Azul clássico";
    }
  }

  function readStored() {
    try {
      return normalize(localStorage.getItem(KEY) || "");
    } catch (err) {
      return "";
    }
  }

  function closeMenus() {
    document.querySelectorAll("[data-sda-theme-menu]").forEach(function (menu) {
      menu.hidden = true;
    });
    document.querySelectorAll("[data-sda-theme-trigger]").forEach(function (trigger) {
      trigger.removeAttribute("data-open");
      trigger.setAttribute("aria-expanded", "false");
    });
  }

  function bind() {
    apply(readStored());
    document.querySelectorAll("[data-sda-theme-trigger]").forEach(function (trigger) {
      var menu = document.getElementById(trigger.getAttribute("aria-controls"));
      if (!menu) return;
      var options = Array.from(menu.querySelectorAll("[data-sda-theme-option]"));
      options.forEach(function (option) { option.tabIndex = -1; });

      function openMenu(option) {
        closeMenus();
        menu.hidden = false;
        trigger.setAttribute("data-open", "");
        trigger.setAttribute("aria-expanded", "true");
        (option || menu.querySelector("[data-selected]") || options[0]).focus();
      }

      trigger.addEventListener("click", function (event) {
        event.stopPropagation();
        if (menu.hidden) openMenu();
        else closeMenus();
      });
      trigger.addEventListener("keydown", function (event) {
        if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
        event.preventDefault();
        openMenu(event.key === "ArrowUp" ? options.at(-1) : options[0]);
      });
      menu.addEventListener("keydown", function (event) {
        var index = options.indexOf(document.activeElement);
        if (event.key === "Escape" || event.key === "Tab") {
          if (event.key === "Escape") event.preventDefault();
          closeMenus();
          trigger.focus();
          return;
        }
        if (event.key === "ArrowDown") index = (index + 1) % options.length;
        else if (event.key === "ArrowUp") index = (index + options.length - 1) % options.length;
        else if (event.key === "Home") index = 0;
        else if (event.key === "End") index = options.length - 1;
        else return;
        event.preventDefault();
        options[index].focus();
      });
      options.forEach(function (btn) {
        btn.addEventListener("click", function () {
          apply(btn.getAttribute("data-sda-theme-option") || "");
          closeMenus();
          trigger.focus();
        });
      });
    });
    document.addEventListener("click", closeMenus);
  }

  window.SdaMakoTheme = {
    KEY: KEY,
    THEMES: THEMES,
    apply: apply,
    readStored: readStored,
    bind: bind,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind);
  } else {
    bind();
  }
})();
