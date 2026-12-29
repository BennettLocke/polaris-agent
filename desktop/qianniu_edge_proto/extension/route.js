function orderRoute(url) {
  const page = new URL(url);
  return page.origin === "https://qn.taobao.com" &&
    (page.pathname.startsWith("/home.htm/qn-order") ||
     (page.pathname === "/home.htm" && /^#!?\/?qn-order(?:[/?#]|$)/.test(page.hash)));
}
if (typeof module !== "undefined") module.exports = orderRoute;
