// Bind callbacks to the login that started the request, including delayed 401s.
function resetState(user) {
  const state = getApp().globalData;
  state.user = user;
  delete state.assistant;
  delete state.feedScope;
  delete state.findMod;
}

function login({token, user}) {
  wx.setStorageSync("token", token);
  wx.setStorageSync("user", user);
  resetState(user);
}

function clearSession() {
  wx.removeStorageSync("token");
  wx.removeStorageSync("user");
  resetState(null);
  wx.reLaunch({url: "/pages/login/login"});
}

function capture() {
  const token = wx.getStorageSync("token");
  const current = () => wx.getStorageSync("token") === token;
  return {
    header: {Authorization: "Bearer " + token},
    current,
    expire() {
      if (token && current()) clearSession();
    },
  };
}

module.exports = {login, clearSession, capture};
