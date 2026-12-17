const {capture} = require("./session");

// Keep incomplete UTF-8 bytes until the next NDJSON newline. WeChat's JS
// environments need not provide TextDecoder, and a chunk can split a character.
function readLines(onLine) {
  let bytes = [];
  function flush() {
    if (!bytes.length) return;
    const text = decodeURIComponent(bytes.map(n=>"%"+n.toString(16).padStart(2,"0")).join(""));
    bytes = [];
    if (text.trim()) onLine(JSON.parse(text));
  }
  return {
    push(data) {
      for (const byte of new Uint8Array(data)) {
        if (byte === 10) flush();
        else bytes.push(byte);
      }
    },
    flush,
  };
}

function streamTurn(data, update, control) {
  return new Promise((resolve,reject)=>{
    const session = capture();
    let received = false, complete = false, stopped = false;
    function stop(message) {
      if (stopped) return;
      stopped = true;
      reject(new Error(message));
    }
    function event(value) {
      if (stopped || complete) return;
      if (value.error || value.detail)
        return stop(typeof (value.error||value.detail) === "string" ? value.error||value.detail : "请求失败，检查输入后重试");
      if (value.stopped) return stop('回答已停止');
      if (value.done) complete = true;
      else update(value);
    }
    const reader = readLines(event);
    const task = wx.request({
      url:getApp().globalData.baseUrl + "/api/pack/chat-stream",
      data, method:"POST", dataType:"text", responseType:"arraybuffer", enableChunked:true, timeout:480000,
      header:{...session.header,"Content-Type":"application/json"},
      success(res) {
        // A chunk may already have reported the HTTP error before success.
        if (res.statusCode === 401) {
          session.expire();
          return stop("请重新登录");
        }
        if (stopped) return;
        if (!session.current()) return stop("登录状态已变化");
        try {
          // Some versions buffer the same response in success as well as
          // reporting individual chunks. Never submit the request twice.
          if (!received && res.data) {
            if (typeof res.data === "string")
              res.data.split("\n").filter(s=>s.trim()).forEach(line=>event(JSON.parse(line)));
            else reader.push(res.data);
          }
          reader.flush();
        } catch(e) { return stop("无法读取模型回复，请重试"); }
        if (!stopped && complete && res.statusCode === 200) resolve();
        else stop("对话中断，请重试");
      },
      fail() { stop("连接中断，请检查网络后重试"); },
    });
    if(control)control.abort=()=>{stop("已停止回答");task.abort?.()};
    if (task.onChunkReceived) task.onChunkReceived(({data:chunk})=>{
      if (stopped || !chunk.byteLength) return;
      if (!session.current()) return stop("登录状态已变化");
      received = true;
      try { reader.push(chunk); }
      catch(e) { stop("无法读取模型回复，请重试"); }
    });
  });
}
module.exports = {streamTurn,readLines};
