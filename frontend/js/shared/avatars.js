/**
 * Centralized player avatar & profile metadata store across all UI modules.
 */

// Match default_avatar() in profiles.py, even when the gallery grows.
const DEFAULT_AVATAR_COUNT = 6;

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

const AVATAR_REV = '3';

export function bustAvatar(url) {
  const s = String(url || '');
  return /^\/static\/images\/player-\d+\.png$/.test(s) ? `${s}?v=${AVATAR_REV}` : s;
}

export function avatarUrl(uid) {
  const num = Math.abs(Number(uid) || 0);
  const entry = profileMap.get(String(uid));
  const raw = entry?.avatar_url || `/static/images/player-${num % DEFAULT_AVATAR_COUNT}.png`;
  return bustAvatar(raw);
}
