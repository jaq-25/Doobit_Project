// Tells the stylesheet whether this browser can install firmware, so the page can warn people
// up front instead of letting them click a button that does nothing. No data leaves the page.
(function () {
  var root = document.documentElement;
  var hasSerial = 'serial' in navigator;
  var secure = window.isSecureContext === true;
  root.classList.add(hasSerial && secure ? 'can-flash' : 'cannot-flash');
})();
