// Cards pop up the first time they scroll into view.
(function () {
  var items = document.querySelectorAll(".reveal");
  if (!("IntersectionObserver" in window)) { return; }
  document.documentElement.classList.add("js");
  var watcher = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (!entry.isIntersecting) { return; }
      entry.target.classList.add("shown");
      watcher.unobserve(entry.target);
    });
  }, { rootMargin: "0px 0px -60px 0px" });
  items.forEach(function (item) { watcher.observe(item); });
})();
