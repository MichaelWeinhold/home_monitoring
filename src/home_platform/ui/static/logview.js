(function () {
  "use strict";

  var CAP = 2000;
  var PINNED_SLACK = 32;
  var pinned = true;

  function log() {
    return document.getElementById("log");
  }

  function trim(list) {
    var excess = list.children.length - CAP;
    if (excess <= 0) {
      return;
    }
    var range = document.createRange();
    range.setStartBefore(list.firstElementChild);
    range.setEndAfter(list.children[excess - 1]);
    range.deleteContents();
    var more = document.getElementById("log-more");
    if (more) {
      more.querySelector("button").hidden = false;
      more.querySelector(".log-start").hidden = true;
    }
  }

  document.addEventListener("scroll", function (event) {
    var list = event.target;
    if (list instanceof HTMLElement && list.id === "log") {
      pinned = list.scrollHeight - list.scrollTop - list.clientHeight < PINNED_SLACK;
    }
  }, true);

  document.addEventListener("htmx:sseMessage", function (event) {
    var list = event.target;
    if (!(list instanceof HTMLElement) || list.id !== "log") {
      return;
    }
    if (event.detail && event.detail.lastEventId) {
      list.setAttribute("sse-connect", "/logs/stream?after=" + encodeURIComponent(event.detail.lastEventId));
    }
    trim(list);
    if (pinned) {
      list.scrollTop = list.scrollHeight;
    }
  });

  document.addEventListener("htmx:configRequest", function (event) {
    if (event.detail.path !== "/logs/older") {
      return;
    }
    var list = log();
    var first = list && list.firstElementChild;
    if (!first) {
      event.preventDefault();
      return;
    }
    event.detail.parameters.before = first.getAttribute("data-cursor");
  });

  document.addEventListener("DOMContentLoaded", function () {
    var list = log();
    if (list) {
      list.scrollTop = list.scrollHeight;
    }
  });
})();
