(function () {
  try {
    var t = localStorage.getItem("sda-mako-theme") || "";
    if (t && t !== "classic" && t !== "blue") {
      document.documentElement.setAttribute("data-mako-theme", t);
    }
  } catch (err) {}
})();
