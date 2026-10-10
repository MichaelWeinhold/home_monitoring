(function () {
  "use strict";

  function apply(form) {
    Array.prototype.forEach.call(form.elements, function (control) {
      if ((control instanceof HTMLInputElement || control instanceof HTMLSelectElement) && control.value === "") {
        control.disabled = true;
      }
    });
    form.submit();
  }

  function snapshot(details) {
    return Array.prototype.map.call(details.querySelectorAll("input"), function (input) {
      return input.type === "checkbox" ? String(input.checked) : input.value;
    }).join("|");
  }

  document.addEventListener("change", function (event) {
    var control = event.target;
    if ((control instanceof HTMLSelectElement || control instanceof HTMLInputElement) && control.dataset.apply === "change" && control.form) {
      apply(control.form);
    }
  });

  document.addEventListener("toggle", function (event) {
    var details = event.target;
    if (!(details instanceof HTMLDetailsElement) || details.dataset.apply !== "close") {
      return;
    }
    if (details.open) {
      details.dataset.before = snapshot(details);
      document.querySelectorAll(".filters details[open]").forEach(function (other) {
        if (other !== details) {
          other.open = false;
        }
      });
    } else if (details.dataset.before !== snapshot(details)) {
      apply(details.closest("form"));
    }
  }, true);

  document.addEventListener("click", function (event) {
    var target = event.target;
    if (target instanceof Element && !target.closest(".filters details")) {
      document.querySelectorAll(".filters details[open]").forEach(function (details) {
        details.open = false;
      });
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      document.querySelectorAll(".filters details[open]").forEach(function (details) {
        details.open = false;
      });
    }
  });
})();
