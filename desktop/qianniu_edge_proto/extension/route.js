function orderRoute(url) {
  const page = new URL(url);
  return page.origin === "https://qn.taobao.com" &&
    (/^\/home\.htm\/qn-order(?:\/|$)/.test(page.pathname) ||
     (page.pathname === "/home.htm" && /^#!?\/?qn-order(?:[/?#]|$)/.test(page.hash)));
}
if (typeof module !== "undefined") module.exports = orderRoute;
