import { cacheSettings, bindCacheSettings } from './cache-settings.js';
import {item} from '../shared/items.js';
import { bustAvatar, upsertProfile } from '../shared/avatars.js';
import {
  getTheme,
  applyTheme,
  getFontScale,
  applyFontScale,
  getBackdropMotion,
  setBackdropMotion,
} from '../shared/voxel-3d.js';

const PLAYSTYLES = ['生存探索', '红石科技', '建筑美学', '光影摄影', '养老休闲', '冒险战斗'];
const VIS_OPTIONS = [
  ['public', '公开'],
  ['friends', '好友可见'],
  ['private', '仅自己'],
];

export async function renderSettingsView({
  api,
  state,
  esc,
  toast,
  navigate,
  onProfileUpdated,
  onPasswordChanged,
}) {
  const root = document.querySelector('#content');
  if (!root) return;

  const prof=await api('/me/profile');
  if (!root.isConnected) return;

  let currentAvatar = prof.avatar_url || '/static/images/player-0.png';
  let currentStyle = prof.playstyle || '生存探索';
  let currentVis = prof.default_visibility || 'public';

  const curTheme = getTheme();
  const curFont = getFontScale();
  const curMotion = getBackdropMotion();

  const presetCards = prof.presets
    .map(
      (p) => `<button type="button" class="avatar-tile ${currentAvatar === p.url ? 'active' : ''}" aria-pressed="${currentAvatar === p.url}" data-avatar-pick="${esc(p.url)}">
        <img src="${esc(bustAvatar(p.url))}" alt="">
        <b>${esc(p.name)}</b>
      </button>`,
    )
    .join('');

  root.innerHTML = `
    <div class="settings-shell">
      <div class="page-head">
        <div>
          <h1>${item('settings',30)}账号设置</h1>
        </div>
        <div class="page-head-actions">
          <button type="button" class="small ghost" id="set-go-home">我的主页</button>
        </div>
      </div>

      <nav class="friends-sections settings-nav" aria-label="设置分区">
        ${[['profile','个人资料'],['art','外观'],['cache','资源缓存'],['lock','账号安全']].map(([name,label])=>
        `<button data-settings="${name}" type="button">${item(name==='cache'?'library':name)}${label}</button>`).join('')}
      </nav>
      <section class="panel settings-hero">
        <div class="settings-avatar-wrap">
          <img id="set-hero-avatar" class="settings-avatar-preview" src="${esc(bustAvatar(currentAvatar))}" alt="${esc(prof.nickname)}">
          <label class="avatar-upload-mini" title="上传自定义头像">
            ${item('camera',18)}
            <input type="file" id="set-avatar-file-top" accept="image/png,image/jpeg,image/webp" hidden>
          </label>
        </div>
        <div class="settings-hero-copy">
          <div class="settings-hero-title">
            <h2 id="set-hero-name">${esc(prof.nickname)}</h2>
            <span class="settings-style-pill" id="set-hero-style">${esc(currentStyle)}</span>
          </div>
          <small class="settings-handle">@${esc(prof.username)}${prof.mc_id ? ` · MC ID: ${esc(prof.mc_id)}` : ''}</small>
          <p id="set-hero-bio">${esc(prof.bio || '未填写签名')}</p>
        </div>
      </section>

      <div class="settings-bento">
        <section class="panel settings-card" data-pref="profile">
          <div class="settings-card-head">
            <h3>${item("profile")}个人资料</h3>
            <small>公开展示在动态、好友与个人主页</small>
          </div>
          <form id="profile-form" class="settings-form">
            <div class="settings-row-2">
              <div>
                <label for="set-nickname">玩家昵称</label>
                <input id="set-nickname" name="nickname" required maxlength="24" value="${esc(prof.nickname)}">
              </div>
              <div>
                <label for="set-mc-id">Minecraft 游戏名（选填）</label>
                <input id="set-mc-id" name="mc_id" maxlength="16" pattern="[A-Za-z0-9_]*" placeholder="1-16 位字母数字" value="${esc(prof.mc_id || '')}">
              </div>
            </div>
            <label for="set-bio">个人签名</label>
            <textarea id="set-bio" name="bio" rows="2" maxlength="160" placeholder="写下你喜欢的玩法方向或常用整合包…">${esc(prof.bio || '')}</textarea>

            <label>游玩风格标签</label>
            <div class="playstyle-pills" id="set-style-pills">
              ${(prof.playstyles || PLAYSTYLES)
                .map((s) => `<button type="button" class="${s === currentStyle ? 'active' : ''}" data-style-pick="${esc(s)}">${esc(s)}</button>`)
                .join('')}
            </div>

            <label>发帖默认可见范围</label>
            <div class="vis-pills" id="set-vis-pills">
              ${VIS_OPTIONS.map(([k, lbl]) => `<button type="button" class="${k === currentVis ? 'active' : ''}" data-vis-pick="${k}">${lbl}</button>`).join('')}
            </div>

            <div class="settings-form-foot">
              <button type="submit" id="save-profile-btn">保存个人资料</button>
            </div>
          </form>
        </section>

        <section class="panel settings-card" data-pref="profile">
          <div class="settings-card-head">
            <div>
              <h3>${item("art")}头像</h3>
              <small>选择原版生物头像，或上传自己的图片</small>
            </div>
            <label class="avatar-upload-btn">
              ${item("upload")}上传图片
              <input type="file" id="set-avatar-file" accept="image/png,image/jpeg,image/webp" hidden>
            </label>
          </div>
          <div class="avatar-grid">${presetCards}</div>
        </section>

        <section class="panel settings-card" data-pref="art">
          <div class="settings-card-head">
            <h3>${item("screen")}界面与阅读</h3>
            <small>在本机生效</small>
          </div>
          <div class="pref-block">
            <label>色彩主题</label>
            <div class="theme-card-grid">
              <button type="button" class="theme-choice ${curTheme === 'dark' ? 'active' : ''}" data-set-theme="dark">
                <strong>${item("night")}暗夜</strong>
                <small>黑曜石</small>
              </button>
              <button type="button" class="theme-choice ${curTheme === 'light' ? 'active' : ''}" data-set-theme="light">
                <strong>${item("day")}日间</strong>
                <small>羊皮纸</small>
              </button>
            </div>
          </div>

          <div class="pref-block">
            <label>全局字体大小</label>
            <div class="font-scale-seg">
              <button type="button" class="${curFont === 'md' ? 'active' : ''}" data-set-font="md">标准 (14.5px)</button>
              <button type="button" class="${curFont === 'lg' ? 'active' : ''}" data-set-font="lg">大号 (16px)</button>
              <button type="button" class="${curFont === 'xl' ? 'active' : ''}" data-set-font="xl">特大 (17.5px)</button>
            </div>
          </div>

          <div class="pref-block pref-switch-line">
            <div>
              <strong>环境动效</strong>
              <small>背景微粒和方块自动旋转</small>
            </div>
            <label class="mc-switch-row">
              <span class="mc-switch"><input type="checkbox" aria-label="环境动效" id="set-motion-toggle" ${curMotion ? 'checked' : ''}><i></i></span>
            </label>
          </div>
        </section>

        ${cacheSettings()}
        <section class="panel settings-card settings-security" data-pref="lock">
          <div class="settings-card-head">
            <h3>${item("lock")}修改密码</h3>
            <small>修改密码后，所有设备上的登录状态都会失效，需使用新密码重新登录。</small>
          </div>
          <form id="password-form" class="settings-password-grid">
            <div>
              <label for="old-password">原密码</label>
              <input id="old-password" name="old_password" type="password" required autocomplete="current-password" placeholder="输入当前登录密码">
            </div>
            <div>
              <label for="new-password">新密码</label>
              <input id="new-password" name="new_password" type="password" required minlength="8" maxlength="72" autocomplete="new-password" placeholder="8-72 位字符">
            </div>
            <div>
              <label for="confirm-password">确认新密码</label>
              <input id="confirm-password" type="password" required autocomplete="new-password" placeholder="再次输入新密码">
            </div>
            <div class="settings-pw-btn">
              <button type="submit">保存新密码</button>
            </div>
          </form>
        </section>
      </div>
    </div>`;

  const loadCache = bindCacheSettings(root, api, toast);
  const cards=[...root.querySelectorAll('.settings-card')];
  const tabs=root.querySelectorAll('[data-settings]');
  function select(name) {
    for(const tab of tabs) {
      if(tab.dataset.settings===name)tab.setAttribute('aria-current','page');
      else tab.removeAttribute('aria-current');
    }
    cards.forEach(card=>card.hidden=card.dataset.pref!==name);
    root.querySelector('.settings-bento').classList.toggle('single',name!=='profile');
    root.querySelector('.settings-hero').hidden=name!=='profile';
    if (name==='cache') loadCache();
  }
  tabs.forEach(tab=>tab.onclick=()=>select(tab.dataset.settings));
  select('profile');
  const syncHeroAndStore = (next) => {
    currentAvatar = next.avatar_url || currentAvatar;
    currentStyle = next.playstyle || currentStyle;
    currentVis = next.default_visibility || currentVis;
    state.user = {
      ...state.user,
      nickname: next.nickname || state.user.nickname,
      avatar_url: currentAvatar,
      playstyle: currentStyle,
      bio: next.bio ?? state.user.bio,
      mc_id: next.mc_id ?? state.user.mc_id,
      default_visibility: currentVis,
    };
    upsertProfile(state.user.id, {
      avatar_url: currentAvatar,
      bio: state.user.bio,
      playstyle: currentStyle,
      mc_id: state.user.mc_id,
      default_visibility: currentVis,
    });
    const heroAv = root.querySelector('#set-hero-avatar');
    const heroName = root.querySelector('#set-hero-name');
    const heroStyle = root.querySelector('#set-hero-style');
    const heroHandle = root.querySelector('.settings-handle');
    const heroBio = root.querySelector('#set-hero-bio');
    if (heroAv) heroAv.src = bustAvatar(currentAvatar);
    if (heroName) heroName.textContent = state.user.nickname;
    if (heroStyle) heroStyle.textContent = currentStyle;
    if (heroHandle) {
      heroHandle.textContent = `@${state.user.username}${state.user.mc_id ? ` · MC ID: ${state.user.mc_id}` : ''}`;
    }
    if (heroBio) heroBio.textContent = state.user.bio || '未填写签名';
    root.querySelectorAll('[data-avatar-pick]').forEach((btn) => {
      const selected = btn.dataset.avatarPick === currentAvatar;
      btn.classList.toggle('active', selected);
      btn.setAttribute('aria-pressed', String(selected));
    });
    onProfileUpdated?.();
  };

  root.querySelector('#set-go-home').onclick = () => {
    location.hash = `player/${state.user.id}`;
  };

  root.querySelectorAll('[data-style-pick]').forEach((btn) => {
    btn.onclick = () => {
      currentStyle = btn.dataset.stylePick;
      root.querySelectorAll('[data-style-pick]').forEach((b) => b.classList.toggle('active', b === btn));
    };
  });

  root.querySelectorAll('[data-vis-pick]').forEach((btn) => {
    btn.onclick = () => {
      currentVis = btn.dataset.visPick;
      root.querySelectorAll('[data-vis-pick]').forEach((b) => b.classList.toggle('active', b === btn));
    };
  });

  root.querySelector('#profile-form').onsubmit = async (e) => {
    e.preventDefault();
    const saveBtn = root.querySelector('#save-profile-btn');
    saveBtn.disabled = true;
    try {
      const updated = await api('/me/profile', {
        method: 'PUT',
        body: {
          nickname: root.querySelector('#set-nickname').value,
          mc_id: root.querySelector('#set-mc-id').value,
          bio: root.querySelector('#set-bio').value,
          playstyle: currentStyle,
          default_visibility: currentVis,
          avatar: currentAvatar,
        },
      });
      syncHeroAndStore(updated);
      toast('个人资料已保存');
    } catch (err) {
      toast(err.message);
    } finally {
      saveBtn.disabled = false;
    }
  };

  root.querySelectorAll('[data-avatar-pick]').forEach((btn) => {
    btn.onclick = async () => {
      const nextUrl = btn.dataset.avatarPick;
      try {
        const updated = await api('/me/profile', { method: 'PUT', body: { avatar: nextUrl } });
        syncHeroAndStore(updated);
        toast('已更换头像');
      } catch (err) {
        toast(err.message);
      }
    };
  });

  const handleAvatarUpload = async (input) => {
    const file = input.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    try {
      const res = await api('/me/avatar', { method: 'POST', body: form });
      syncHeroAndStore({ avatar_url: res.avatar_url });
      toast('自定义头像已上传');
    } catch (err) {
      toast(err.message);
    } finally {
      input.value = '';
    }
  };
  root.querySelector('#set-avatar-file').onchange = (e) => handleAvatarUpload(e.currentTarget);
  root.querySelector('#set-avatar-file-top').onchange = (e) => handleAvatarUpload(e.currentTarget);

  root.querySelectorAll('[data-set-theme]').forEach(btn=>{
    btn.setAttribute('aria-pressed',String(curTheme===btn.dataset.setTheme));
    btn.onclick=()=>applyTheme(btn.dataset.setTheme);
  });

  root.querySelectorAll('[data-set-font]').forEach((btn) => {
    btn.onclick = () => {
      const next = applyFontScale(btn.dataset.setFont);
      root.querySelectorAll('[data-set-font]').forEach((b) => b.classList.toggle('active', b.dataset.setFont === next));
      toast('字体大小已切换');
    };
  });

  root.querySelector('#set-motion-toggle').onchange = (e) => {
    setBackdropMotion(e.currentTarget.checked);
  };

  root.querySelector('#password-form').onsubmit = async (event) => {
    event.preventDefault();
    if (root.querySelector('#new-password').value !== root.querySelector('#confirm-password').value) {
      toast('两次输入的新密码不一致');
      return;
    }
    try {
      await api('/auth/password', {
        method: 'PUT',
        body: Object.fromEntries(new FormData(event.target)),
      });
      onPasswordChanged?.();
    } catch (e) {
      toast(e.message);
    }
  };
}
