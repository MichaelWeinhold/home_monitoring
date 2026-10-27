(function () {
  "use strict";

  var CAP = 2000;
  var PINNED_SLACK = 32;
  var pinned = true;

  function log() {
    return document.getElementById("log");
  }

  function box() {
    return document.getElementById("log-box");
  }

  function newestFirst(list) {
    return list.getAttribute("data-order") === "newest";
  }

  function trim(list) {
    var excess = list.children.length - CAP;
    if (excess <= 0) {
      return;
    }
    var range = document.createRange();
    if (newestFirst(list)) {
      range.setStartAfter(list.children[CAP - 1]);
      range.setEndAfter(list.lastElementChild);
    } else {
      range.setStartBefore(list.firstElementChild);
      range.setEndAfter(list.children[excess - 1]);
    }
    range.deleteContents();
    var more = document.getElementById("log-more");
    if (more) {
      more.querySelector("button").hidden = false;
      more.querySelector(".log-start").hidden = true;
    }
  }

  function follow() {
    var scroller = box();
    var list = log();
    if (scroller && list && pinned) {
      scroller.scrollTop = newestFirst(list) ? 0 : scroller.scrollHeight;
    }
  }

  document.addEventListener("scroll", function (event) {
    var scroller = event.target;
    var list = log();
    if (scroller instanceof HTMLElement && scroller.id === "log-box" && list) {
      pinned = newestFirst(list)
        ? scroller.scrollTop < PINNED_SLACK
        : scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < PINNED_SLACK;
    }
  }, true);

  document.addEventListener("htmx:sseMessage", function (event) {
    var list = event.target;
    if (!(list instanceof HTMLElement) || list.id !== "log") {
      return;
    }
    if (event.detail && event.detail.lastEventId) {
      var query = list.getAttribute("data-query");
      var after = "after=" + encodeURIComponent(event.detail.lastEventId);
      list.setAttribute("sse-connect", "/logs/stream?" + (query ? query + "&" : "") + after);
    }
    trim(list);
    follow();
  });

  document.addEventListener("htmx:configRequest", function (event) {
    if (event.detail.path.split("?")[0] !== "/logs/older") {
      return;
    }
    var list = log();
    var oldest = list && (newestFirst(list) ? list.lastElementChild : list.firstElementChild);
    if (!oldest) {
      event.preventDefault();
      return;
    }
    event.detail.parameters.before = oldest.getAttribute("data-cursor");
  });

  function paging(event) {
    var source = event.detail && event.detail.elt;
    return source instanceof Element && source.closest("#log-more") !== null;
  }

  var anchor = null;

  document.addEventListener("htmx:beforeSwap", function (event) {
    var list = log();
    if (!paging(event) || !list || newestFirst(list) || !list.firstElementChild) {
      return;
    }
    var row = list.firstElementChild;
    anchor = { row: row, top: row.getBoundingClientRect().top };
  });

  document.addEventListener("htmx:afterSwap", function (event) {
    var scroller = box();
    if (!paging(event) || !anchor || !scroller) {
      return;
    }
    scroller.scrollTop += anchor.row.getBoundingClientRect().top - anchor.top;
    anchor = null;
  });

  document.addEventListener("click", function (event) {
    var list = log();
    var cell = event.target instanceof Element ? event.target.closest("time") : null;
    if (!list || !cell || !list.contains(cell)) {
      return;
    }
    var query = "at=" + encodeURIComponent(cell.getAttribute("datetime"));
    if (newestFirst(list)) {
      query += "&order=newest";
    }
    window.location.assign("/logs/around?" + query);
  });

  document.addEventListener("DOMContentLoaded", follow);
})();
