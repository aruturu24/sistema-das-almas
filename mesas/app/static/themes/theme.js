(function () {
  var api = window.SdaThemes;
  if (!api) return;

  function fillMenus() {
    document.querySelectorAll("[data-sda-theme-menu]").forEach(function (menu) {
      if (menu.getAttribute("data-sda-filled") === "1") return;
      var group = "";
      api.ORDER.forEach(function (id) {
        var item = api.CHOICES[id];
        if (item.group !== group) {
          group = item.group;
          var heading = document.createElement("div");
          heading.className = "sda-theme__group";
          heading.setAttribute("role", "presentation");
          heading.textContent = group;
          menu.appendChild(heading);
        }
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "mako-list-item";
        btn.setAttribute("role", "menuitemradio");
        btn.setAttribute("data-sda-theme-option", item.id);
        btn.textContent = item.label;
        menu.appendChild(btn);
      });
      menu.setAttribute("data-sda-filled", "1");
    });
  }

  function paint(choice) {
    document.querySelectorAll("[data-sda-theme-option]").forEach(function (btn) {
      var id = btn.getAttribute("data-sda-theme-option") || "";
      btn.setAttribute("aria-checked", String(id === choice.id));
      if (id === choice.id) btn.setAttribute("data-selected", "");
      else btn.removeAttribute("data-selected");
    });
    var label = document.getElementById("sda-theme-label");
    if (label) label.textContent = choice.label;
  }

  function apply(id) {
    var choice = api.choiceOf(id);
    api.stamp(choice);
    api.persist(choice);
    paint(choice);
    api.swapPack(choice);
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
    fillMenus();
    var current = api.choiceOf(api.readStored());
    api.stamp(current);
    paint(current);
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
    KEY: api.KEY,
    THEMES: api.ORDER.map(function (id) { return api.CHOICES[id]; }),
    apply: apply,
    readStored: api.readStored,
    bind: bind,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind);
  } else {
    bind();
  }
})();
