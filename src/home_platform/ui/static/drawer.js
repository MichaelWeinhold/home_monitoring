(function () {
  "use strict";

  function drawer() {
    return document.getElementById("drawer");
  }

  function burger() {
    return document.querySelector(".burger");
  }

  document.addEventListener("click", function (event) {
    var target = event.target;
    var dialog = drawer();
    if (!(target instanceof Element) || !(dialog instanceof HTMLDialogElement)) {
      return;
    }
    if (target.closest(".burger")) {
      dialog.showModal();
      burger().setAttribute("aria-expanded", "true");
    } else if (target === dialog || target.closest(".drawer .close")) {
      dialog.close();
    }
  });

  document.addEventListener("close", function (event) {
    if (event.target === drawer()) {
      burger().setAttribute("aria-expanded", "false");
    }
  }, true);
})();
