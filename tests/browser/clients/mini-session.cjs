const assert = require("node:assert/strict");
const api = require("../../../miniprogram/utils/api");
const {streamTurn} = require("../../../miniprogram/utils/chat-stream");

const state = {baseUrl: "https://offline.invalid"};
const storage = new Map(), calls = [], redirects = [];
global.getApp = () => ({globalData: state});
global.wx = {
  getStorageSync: key => storage.get(key),
  setStorageSync: (key, value) => storage.set(key, value),
  removeStorageSync: key => storage.delete(key),
  reLaunch: ({url}) => redirects.push(url),
  switchTab() {},
  uploadFile: options => calls.push(options),
  request(options) {
    calls.push(options);
    return {onChunkReceived(fn) { options.chunk = fn; }};
  },
};
const login = id => api.login({token: String(id), user: {id}});
const respond = (statusCode, data) => calls.shift().success({statusCode, data});

async function test() {
  login(1);
  const stale = [api.request("/posts"), api.upload("mock"), api.logout(true)];
  login(2);
  respond(401, null);
  respond(200, "{}");
  calls.shift().fail();
  await assert.rejects(stale[0]);
  await assert.rejects(stale[1]);
  await stale[2];
  assert.equal(state.user.id, 2);
  assert.equal(redirects.length, 0);

  const failed = api.request("/auth/login", "POST");
  respond(401, {detail: "invalid"});
  await assert.rejects(failed, /invalid/);
  assert.equal(state.user.id, 2);

  // Reuse a retained tab and finish the original request last.
  let feed;
  global.Page = def => {
    feed = {...def, setData(patch) { Object.assign(this.data, patch); }};
  };
  require("../../../miniprogram/pages/feed/feed");
  const first = feed.load(true);
  const initial = calls.shift();
  api.tab("feed", {feedScope:"friends"});
  feed.onShow();
  assert.equal(state.feedScope, undefined);
  assert.match(calls[0].url, /scope=friends/);
  respond(200, {items:[], total:5});
  await Promise.resolve();
  initial.success({statusCode:200, data:{items:[], total:1}});
  await first;
  assert.equal(feed.data.total, 5);
  assert.equal(feed.data.busy, false);

  let lens;
  global.Component = def => {
    lens = {...def.methods, data: {...def.data, enabled:true, src:"mock"},
      setData(patch) { Object.assign(this.data, patch); }};
  };
  require("../../../miniprogram/components/lens/lens");
  const search = lens.submit();
  assert.equal(calls[0].url, state.baseUrl + "/api/vision/search");
  assert.equal(calls[0].name, "image");
  assert.deepEqual(calls[0].formData, {box:"[0,0,1,1]",query:"",online:"true"});
  respond(200, '{"items":[]}');
  await search;
  assert.deepEqual(lens.data.result, {items:[]});
  assert.equal(lens.data.busy, false);

  // A chunk may reject before the platform delivers the final status.
  state.assistant = {uid:2, drafts:new Map()};
  api.tab("feed", {feedScope:"mine"});
  state.findMod = "example";
  const stream = streamTurn({}, assert.fail);
  const upload = api.upload("mock");
  calls[0].chunk({data: Buffer.from('{"detail":"expired"}\n')});
  respond(401, "");
  assert.equal(calls[0].name, "file");
  respond(401, "{}");
  await assert.rejects(stream, /expired/);
  await assert.rejects(upload);
  assert.equal(storage.size, 0);
  assert.deepEqual(state, {baseUrl:"https://offline.invalid", user:null});
  assert.deepEqual(redirects, ["/pages/login/login"]);

  login(3);
  const old = streamTurn({}, assert.fail);
  login(4);
  calls[0].chunk({data: Buffer.from('{"text":"old"}\n')});
  respond(401, "");
  await assert.rejects(old);
  assert.equal(state.user.id, 4);

  const expired = api.searchImage("mock", {});
  respond(401, "<html>");
  await assert.rejects(expired);
  assert.equal(state.user, null);
  assert.equal(redirects.length, 2);
  assert.equal(calls.length, 0);
  console.log("PASS offline client session, uploads, stream and navigation state");
}
test().catch(error => { console.error(error); process.exitCode = 1; });
