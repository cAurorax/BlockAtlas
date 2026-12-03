/**
 * Centralized player avatar & profile metadata store across all UI modules.
 */

export const AVATAR_PRESETS = [
  { id: 'emerald', name: '翡翠游侠', tag: '探索 · 森林', url: '/static/images/player-0.png' },
  { id: 'redstone', name: '红石工程师', tag: '科技 · 机关', url: '/static/images/player-1.png' },
  { id: 'diamond', name: '钻石骑士', tag: '冒险 · 战斗', url: '/static/images/player-2.png' },
  { id: 'amethyst', name: '紫水晶学者', tag: '魔法 · 附魔', url: '/static/images/player-3.png' },
  { id: 'sky', name: '云端建筑师', tag: '建筑 · 美学', url: '/static/images/player-4.png' },
  { id: 'ender', name: '末地旅人', tag: '深空 · 潜行', url: '/static/images/player-5.png' },
];

const profileMap = new Map();

export function setProfileMap(mapObj) {
  profileMap.clear();
  if (!mapObj || typeof mapObj !== 'object') return;
  for (const [k, v] of Object.entries(mapObj)) {
    if (v) profileMap.set(String(k), v);
  }
}

export function upsertProfile(uid, info) {
  if (!uid || !info) return;
  const prev = profileMap.get(String(uid)) || {};
  profileMap.set(String(uid), { ...prev, ...info });
}

export function userProfileMeta(uid) {
  return profileMap.get(String(uid)) || null;
}

const AVATAR_REV = '2';

export function bustAvatar(url) {
  const s = String(url || '');
  return /^\/static\/images\/player-[0-5]\.png$/.test(s) ? `${s}?v=${AVATAR_REV}` : s;
}

export function avatarUrl(uid) {
  const num = Math.abs(Number(uid) || 0);
  const entry = profileMap.get(String(uid));
  const raw = entry?.avatar_url || `/static/images/player-${num % AVATAR_PRESETS.length}.png`;
  return bustAvatar(raw);
}
