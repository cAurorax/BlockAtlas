import { $, setSession, api, esc, state } from './player-client.js';
import { item } from '../shared/items.js';
import { closeRail } from './shell.js';
import { closeChat } from '../chat/chat.js';
import { setProfileMap } from '../shared/avatars.js';
import { toggleTheme, syncThemeButtons, mountBrandCube, mountPixelParticles } from '../shared/voxel-3d.js';

export function createSession({ app, resetAssistant, landing, shell, renderView }) {
  function mountLoginTitle(title) {
    const styles = [
      'grass_side_flowers', 'amethyst', 'deep_dark', 'oak_planks', 'cherry_blossom',
      'copper', 'winter', 'ice', 'cake', 'end_crystal',
      'bamboo', 'bricks', 'furnace', 'bee',
    ];
    for (let i = styles.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [styles[i], styles[j]] = [styles[j], styles[i]];
    }
    title.className = 'atlas-wordmark';
    title.setAttribute('aria-label', 'Minecraft Block Atlas');
    title.innerHTML = '<img class="minecraft-title" src="/static/images/login-titles/minecraft.png" alt=""><span class="login-splash" aria-hidden="true">Welcome！</span><span class="atlas-subtitle"></span>';
    const subtitle = title.lastElementChild;
    const poster = title.closest('.login-art');
    const anchor = title.parentElement;
    const resetPosition = () => title.style.removeProperty('transform');
    poster.addEventListener('pointermove', event => {
      if (event.pointerType === 'touch') return;
      // Use the stationary wrapper so the moving title cannot feed back into the distance.
      const rect = anchor.getBoundingClientRect();
      const dx = rect.left + rect.width / 2 - event.clientX;
      const dy = rect.top + rect.height / 2 - event.clientY;
      const distance = Math.hypot(dx / (rect.width / 2 + 140), dy / (rect.height / 2 + 140));
      if (distance >= 1) return resetPosition();
      const force = (1 - distance ** 2) ** 2 / Math.max(36, Math.hypot(dx, dy));
      title.style.transform = `translate(${dx * force * 18}px, ${dy * force * 14}px)`;
    });
    poster.addEventListener('pointerleave', resetPosition);
    let index = 0;
    function show() {
      const img = new Image();
      img.alt = '';
      img.onload = () => {
        if (!title.isConnected) return;
        const previous = subtitle.lastElementChild;
        subtitle.append(img);
        if (previous) {
          const timing = {duration: 560, easing: 'cubic-bezier(.22,.7,.25,1)'};
          previous.animate([{transform:'translateY(0)'}, {transform:'translateY(-110%)'}],
            {...timing, fill:'forwards'}).finished.then(() => previous.remove());
          img.animate([{transform:'translateY(110%)'}, {transform:'translateY(0)'}], timing);
        }
        setTimeout(() => {
          if (title.isConnected) show();
        }, 7500);
      };
      img.src = '/static/images/login-titles/' + styles[index++ % styles.length] + '.png';
    }
    show();
  }

  function loginView(register = false) {
    resetAssistant();
    document.querySelector('#personal-model-dialog')?.close();
    closeRail();
    closeChat();
    state.category = 'all';
    document.body.classList.remove('is-feed-hero');
    app.innerHTML = `<div class="login"><section class="login-art"><div class="brand"><div>方块工坊</div></div><div class="login-hero-copy"><h1>Block Atlas</h1></div><div class="art-circles"></div></section><section class="login-form"><div class="login-form-box"><div class="login-top-bar"><span class="eyebrow">${item('bench', 26)} BLOCK ATLAS</span><button type="button" class="theme-toggle theme-toggle-pill" data-theme-toggle aria-label="切换明暗主题"></button></div><h2>${register ? '注册玩家账号' : '玩家登录'}</h2><form id="login-form"><label for="username">用户名</label><input id="username" name="username" autocomplete="username" placeholder="3–30 位字母、数字或下划线" required minlength="3" maxlength="30" pattern="[A-Za-z0-9_]+">${register ? '<label for="nickname">昵称</label><input id="nickname" name="nickname" required maxlength="24" placeholder="朋友们怎么称呼你">' : ''}<label for="password">密码</label><input id="password" name="password" type="password" autocomplete="${register ? 'new-password' : 'current-password'}" placeholder="8–72 位密码" required minlength="8" maxlength="72"><div id="login-error"></div><button type="submit">${register ? '注册账号' : '登录'}</button></form><div class="login-switch">${register ? '已有账号？' : '还没有账号？'}<button id="switch-login">${register ? '返回登录' : '立即注册'}</button></div><div class="demo"></div></div></section></div>`;
    $('.demo').innerHTML =
      '<details class="demo-options"><summary>使用演示账号</summary><div><button type="button" data-demo="alice">北岸松林</button> <button type="button" data-demo="bob">林地巡游者</button></div></details>';
    mountLoginTitle($('.login-hero-copy h1'));
    mountBrandCube($('.login-art .brand'));
    mountPixelParticles($('.login-art'), { count: 12 });
    syncThemeButtons();
    document.querySelectorAll('[data-theme-toggle]').forEach((btn) => (btn.onclick = () => toggleTheme()));
    $('#switch-login').onclick = () => loginView(!register);
    document.querySelectorAll('[data-demo]').forEach(
      (button) =>
        (button.onclick = () => {
          $('#username').value = button.dataset.demo;
          $('#password').value = button.dataset.demo === 'bob' ? 'Bob12345!' : 'Alice123!';
        }),
    );
    $('#login-form').onsubmit = async (event) => {
      event.preventDefault();
      const button = $('button[type=submit]', event.target);
      button.disabled = true;
      try {
        const data = Object.fromEntries(new FormData(event.target));
        if (register) await api('/auth/register', { method: 'POST', body: data });
        const result = await api('/auth/login', {
          method: 'POST',
          body: { username: data.username, password: data.password },
        });
        if (result.user.role === 'admin') {
          await api('/auth/logout', { method: 'POST' });
          throw Error('管理员请从 /admin 登录');
        }
        await enter(result.user, true);
      } catch (error) {
        $('#login-error').innerHTML = `<p class="error">${esc(error.message)}</p>`;
      } finally {
        button.disabled = false;
      }
    };
  }
  async function loadProfiles() {
    try {
      const map = await api('/profiles/map');
      setProfileMap(map);
      const me = map[String(state.user?.id)];
      if (me && state.user) state.user = { ...state.user, ...me };
    } catch {}
  }

  async function enter(user, reset = false) {
    setSession(user);
    await loadProfiles();
    if (state.user?.id !== user.id) return;
    state.view = landing();
    if (reset) {
      state.filters = {};
      state.page = 1;
    }
    shell();
    await renderView();
  }

  async function restore() {
    try {
      const user = await api('/auth/me');
      if (user.role === 'admin') throw Error('角色入口不匹配');
      await enter(user);
    } catch {
      loginView();
    }
  }

  return { loginView, restore };
}
