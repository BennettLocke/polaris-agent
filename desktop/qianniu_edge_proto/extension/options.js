document.querySelector("form").onsubmit = async event => {
  event.preventDefault();
  const port = Number(document.querySelector("#port").value);
  const token = document.querySelector("#token").value;
  const ok = await chrome.runtime.sendMessage({port, token});
  document.querySelector("output").value = ok ? "已保存，请手动打开新假页" : "请使用新配对码";
  event.target.reset();
};
