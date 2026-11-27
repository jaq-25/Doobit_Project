// One header for every page. Signed out it shows DOOBIT, LOGIN and FLASH only.
(function () {
  var me = document.currentScript;
  var page = me ? me.getAttribute("data-page") : "landing";
  var SITE = "https://led.thedoobitproject.com";
  var base = page === "flasher" ? SITE : "";
  var TEMPLATE = "<header class=\"dbh\">\n    <a class=\"dbh-brand\" href=\"/\">DOOBIT</a>\n    <nav class=\"dbh-nav\">\n      <a class=\"dbh-link dbh-out\" href=\"/app/\"><svg class=\"dbh-pixel\" viewBox=\"0 0 8 8\" shape-rendering=\"crispEdges\" aria-hidden=\"true\"><rect class=\"px-p\" x=\"4\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"2\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"7\" width=\"1\" height=\"1\"/></svg>LOGIN</a>\n      <a class=\"dbh-link dbh-in\" href=\"/app/\"><svg class=\"dbh-ico\" data-icon=\"canvases\" viewBox=\"0 0 8 8\" shape-rendering=\"crispEdges\" aria-hidden=\"true\"><rect class=\"px-w\" x=\"0\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"2\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"6\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"1\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"2\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"6\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"7\" width=\"1\" height=\"1\"/></svg>CANVASES<svg class=\"dbh-chev\" viewBox=\"0 0 24 24\" aria-hidden=\"true\"><path d=\"M6 9l6 6 6-6\"/></svg></a>\n      <a class=\"dbh-link dbh-in\" href=\"/app/\"><svg class=\"dbh-ico\" data-icon=\"sports\" viewBox=\"0 0 8 8\" shape-rendering=\"crispEdges\" aria-hidden=\"true\"><rect class=\"px-p\" x=\"0\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"1\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"6\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"2\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"1\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"6\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"7\" width=\"1\" height=\"1\"/></svg>SPORTS<svg class=\"dbh-chev\" viewBox=\"0 0 24 24\" aria-hidden=\"true\"><path d=\"M6 9l6 6 6-6\"/></svg></a>\n      <a class=\"dbh-link dbh-in\" href=\"/app/\"><svg class=\"dbh-ico\" data-icon=\"doobits\" viewBox=\"0 0 8 8\" shape-rendering=\"crispEdges\" aria-hidden=\"true\"><rect class=\"px-p\" x=\"0\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"1\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"6\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"1\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"6\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"7\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"2\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"0\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"2\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"7\" width=\"1\" height=\"1\"/></svg>DOOBITS<svg class=\"dbh-chev\" viewBox=\"0 0 24 24\" aria-hidden=\"true\"><path d=\"M6 9l6 6 6-6\"/></svg></a>\n      <a class=\"dbh-link\" href=\"https://flash.thedoobitproject.com/\"><svg class=\"dbh-ico\" data-icon=\"flash\" viewBox=\"0 0 8 8\" shape-rendering=\"crispEdges\" aria-hidden=\"true\"><rect class=\"px-w\" x=\"3\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"0\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"1\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"2\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"3\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"1\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"2\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"6\" y=\"4\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"2\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"5\" y=\"5\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"3\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-w\" x=\"4\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"6\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"0\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"1\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"2\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"3\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"4\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"5\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"6\" y=\"7\" width=\"1\" height=\"1\"/><rect class=\"px-p\" x=\"7\" y=\"7\" width=\"1\" height=\"1\"/></svg>FLASH</a>\n    </nav>\n    <a class=\"dbh-pill dbh-in\" href=\"/app/\">OPEN APP</a>\n  </header>";

  function build() {
    var box = document.createElement("div");
    box.innerHTML = TEMPLATE;
    var header = box.firstElementChild;
    header.querySelectorAll('a[href^="/"]').forEach(function (a) {
      a.setAttribute("href", base + a.getAttribute("href"));
    });
    return header;
  }

  // /app has its own header with working menus: the smallest box holding its title and FLASH link.
  function appBar() {
    var brand = document.querySelector(".home-link");
    var flash = document.getElementById("flashLink");
    if (!brand || !flash) { return null; }
    var node = brand;
    while (node && !node.contains(flash)) { node = node.parentElement; }
    if (node) { node = node.closest("header") || node; }
    return node === document.body || node === document.documentElement ? null : node;
  }

  // LOGIN on /app: press the page's own sign-in control if it has one.
  function appLogin(event, own) {
    var found = Array.prototype.find.call(document.querySelectorAll("button, a, [role=button]"), function (el) {
      return !own.contains(el) && (/^\s*(sign|log)[ -]?in\s*$/i.test(el.textContent) || /^(sign|log)in(btn|button|link)?$/i.test(el.id));
    });
    if (found) { event.preventDefault(); found.click(); }
  }

  var bar = null;
  var shared = null;

  // /app: the 8x8 icons, and ACCOUNT renamed to DOOBITS. Done here so it fits however the page draws its menu.
  var LABELS = { CANVASES: "canvases", SPORTS: "sports", ACCOUNT: "doobits", DOOBITS: "doobits", FLASH: "flash" };

  function textNodes(root) {
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    var all = [];
    while (walker.nextNode()) {
      if (!/^(SCRIPT|STYLE|TEXTAREA)$/.test(walker.currentNode.parentNode.nodeName)) { all.push(walker.currentNode); }
    }
    return all;
  }

  function rename() {
    textNodes(document.body).forEach(function (t) {
      var inBar = bar.contains(t) && t.nodeValue.trim() === "Account";
      if (inBar) { t.nodeValue = t.nodeValue.replace("Account", "Doobits"); }
      else if (/\bACCOUNT\b/.test(t.nodeValue)) { t.nodeValue = t.nodeValue.replace(/\bACCOUNT\b/g, "DOOBITS"); }
    });
    bar.querySelectorAll("[title], [aria-label]").forEach(function (el) {
      ["title", "aria-label"].forEach(function (name) {
        if (/^account( menu)?$/i.test(el.getAttribute(name) || "")) {
          el.setAttribute(name, el.getAttribute(name).replace(/account/i, "Doobits"));
        }
      });
    });
  }

  function dressBar() {
    var seen = {};
    textNodes(bar).forEach(function (t) {
      var word = t.nodeValue.replace(/[^A-Za-z ]/g, "").trim().toUpperCase();
      if (!Object.prototype.hasOwnProperty.call(LABELS, word)) { return; }
      if (seen[LABELS[word]]) { return; }
      seen[LABELS[word]] = true;
      // Find the control holding this label, and the old drawing that sits before the words.
      var box = t.parentElement;
      function before() {
        return Array.prototype.find.call(box.querySelectorAll("svg, img, i, [class*=icon]"), function (el) {
          return !el.contains(t) && !el.classList.contains("dbh-ico") &&
                 (el.compareDocumentPosition(t) & Node.DOCUMENT_POSITION_FOLLOWING);
        });
      }
      while (box !== bar && !before() && !box.matches("button, a, summary, [role=button]") &&
             box.parentElement.textContent.trim().toUpperCase() === word) { box = box.parentElement; }
      if (box.querySelector(".dbh-ico")) { return; }
      var picture = shared.querySelector('[data-icon="' + LABELS[word] + '"]').cloneNode(true);
      var old = before();
      if (old) {
        old.classList.add("dbh-old");
        old.parentNode.insertBefore(picture, old);
      } else {
        box.classList.add("dbh-plain");
        box.insertBefore(picture, box.firstChild);
      }
    });
  }

  function dressApp() {
    var again = function () { rename(); dressBar(); };
    again();
    new MutationObserver(again).observe(document.body, { childList: true, characterData: true, subtree: true });
  }

  function show(signedIn) {
    if (page !== "app") {
      shared.classList.toggle("signed-in", signedIn);
      return;
    }
    if (!bar) { return; }
    bar.classList.toggle("dbh-hidden", !signedIn);
    shared.hidden = signedIn;
  }

  // HEAD asks "am I signed in?" and nothing else; it is all the installer site is allowed to see.
  function check() {
    var options = { method: page === "flasher" ? "HEAD" : "GET", cache: "no-store",
                    credentials: page === "flasher" ? "include" : "same-origin" };
    fetch(base + "/api/me", options).then(function (reply) {
      if (reply.ok) { show(true); }
      if (reply.status === 401) { show(false); }
    }).catch(function () {});
  }

  function start() {
    shared = build();
    var old = document.querySelector("header.dbh");
    if (page === "app") {
      bar = appBar();
      if (!bar) { return; }
      bar.classList.add("dbh-app");
      dressApp();
      if (getComputedStyle(bar).display === "block") { bar.classList.add("dbh-flex"); }
      shared.hidden = true;
      bar.parentElement.insertBefore(shared, bar);
      shared.querySelector(".dbh-out").addEventListener("click", function (event) { appLogin(event, shared); });
    } else if (old) {
      old.replaceWith(shared);
    } else {
      var previous = document.querySelector("body header");
      if (previous && !previous.querySelector("button, input, select")) { previous.remove(); }
      document.body.prepend(shared);
    }
    check();
    // Re-check after signing in or out, when the server says the session has ended, and when you come back to the tab.
    if (window.PerformanceObserver) {
      new PerformanceObserver(function (list) {
        var changed = list.getEntries().some(function (e) { return /\/api\/(signin|signout|invites\/redeem)/.test(e.name)
            || (e.responseStatus === 401 && /\/api\/(?!me\b)/.test(e.name)); });
        if (changed) { check(); }
      }).observe({ entryTypes: ["resource"] });
    }
    document.addEventListener("visibilitychange", function () { if (!document.hidden) { check(); } });
  }

  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", start); } else { start(); }
})();
