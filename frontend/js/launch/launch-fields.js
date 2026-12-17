import {item as sprite} from '../shared/items.js';
import { avatarUrl } from "../shared/avatars.js";

export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );

export const formatGb = (value) => `${(Number(value || 0) / 1024).toFixed(1)} GB`;

export function memoryTier(mb) {
  const val = Number(mb || 0);
  if (val <= 2048) return ["轻量纯净", "ok"];
  if (val <= 6144) return ["黄金推荐", "ok"];
  if (val <= 10240) return ["大型整合", "warn"];
  return ["光影极限", "warn"];
}

export function memoryMarkup(data, recommendation, limits) {
  const auto = data.memory_mode === "auto";
  return `<div class="launch-tile-head">
      <div>
        <h3>${sprite("memory")}内存分配</h3>
        <small class="launch-tile-sub">JVM 最大堆 -Xmx</small>
      </div>
      <div class="launch-toggle" role="group" aria-label="内存分配模式">
        <button type="button" data-memory-mode="auto" class="${auto ? "active" : ""}">自动</button>
        <button type="button" data-memory-mode="manual" class="${auto ? "" : "active"}">手动</button>
      </div>
    </div>
    <div id="lv-memory-body"></div>`;
}

export function memoryBodyMarkup(data, recommendation, limits) {
  const auto = data.memory_mode === "auto";
  const min = limits.memory_min || 1024;
  const max = limits.memory_max || 32768;
  const suggested = Number(recommendation.suggested_mb || 4096);
  const fill=mb=>100*Math.max(0,Math.min(1,(mb-min)/Math.max(1,max-min)));
  const gauge=mb=>`<div class="horse-bar" aria-hidden="true" style="--charge:${fill(mb)}%"><i></i></div>`;
  const ticks=`<div class="launch-ram-ticks">${[0,.25,.5,.75,1].map(f=>`<span>${esc(formatGb(Math.round(min+(max-min)*f)))} </span>`).join('')}</div>`;
  if (auto) {
    const [tierText, tierTone] = memoryTier(suggested);
    const chips = (recommendation.reasons || [])
      .slice(0, 3)
      .map((line) => `<span class="launch-chip-mini">${esc(line)}</span>`)
      .join("");
    return `<div class="launch-ram-display">
        <strong id="lv-ram-gb">${esc(formatGb(suggested))}</strong>
        <span class="launch-ram-mb" id="lv-ram-mb">${esc(suggested)} MB</span>
        <span class="sync-pill ${tierTone}" id="lv-ram-tier">${esc(tierText)}</span>
      </div>
      ${gauge(suggested)}${ticks}
      <div class="launch-auto-foot">
        <div class="launch-reason-chips">${chips || `<span class="launch-chip-mini">已按 ${esc(recommendation.mod_count ?? 0)} 个 Mod 动态分配</span>`}</div>
        <button type="button" class="small ghost" data-memory-adopt>切到手动滑条</button>
      </div>`;
  }
  const mb = Number(data.memory_mb || suggested);
  const [tierText, tierTone] = memoryTier(mb);
  return `<div class="launch-ram-display">
      <strong id="lv-ram-gb">${esc(formatGb(mb))}</strong>
      <span class="launch-ram-mb" id="lv-ram-mb">${esc(mb)} MB</span>
      <span class="sync-pill ${tierTone}" id="lv-ram-tier">${esc(tierText)}</span>
    </div>
    <div class="launch-memory">
      <div class="horse-adjust">${gauge(mb)}
      <input id="lv-memory-range" class="mc-slider" type="range" min="${min}" max="${max}" step="256" value="${esc(mb)}" aria-label="内存大小"></div>
      <div class="launch-num-wrap">
        <input id="lv-memory-number" type="number" required min="${min}" max="${max}" step="1" value="${esc(mb)}" aria-label="内存 MB">
        <span class="launch-memory-unit">MB</span>
      </div>
    </div>
    ${ticks}
    <div class="launch-presets">${[2048, 4096, 6144, 8192]
      .filter((value) => value >= min && value <= max)
      .map((value) => `<button type="button" data-memory-preset="${value}">${Math.round(value / 1024)}G · ${value}</button>`)
      .join("")}<button type="button" data-memory-adopt>推荐 ${esc(suggested)}</button></div>`;
}

export function windowMarkup(data, limits, userId) {
  const resPresets = [
    [1280, 720, "720P", "标清"],
    [1600, 900, "900P", "均衡"],
    [1920, 1080, "1080P", "高清"],
    [2560, 1440, "2K", "高分"],
  ];
  return `<div class="launch-tile-head">
      <div>
        <h3>${sprite("screen")}画面与玩家</h3>
        <small class="launch-tile-sub">初始窗口比例 · 离线皮肤标识</small>
      </div>
      <span class="sync-pill" id="lv-screen-ratio">16:9 宽屏</span>
    </div>
    <div class="launch-display-stage">
      <div class="launch-screen-box" id="lv-screen-box" style="--aspect:${(Number(data.width || 1280) / Math.max(1, Number(data.height || 720))).toFixed(3)}">
        <span id="lv-screen-dim">${esc(data.width)} × ${esc(data.height)}</span>
        <small>F11 全屏</small>
      </div>
      <div class="launch-res-grid">${resPresets
        .map(
          ([w, h, tag, sub]) =>
            `<button type="button" class="${Number(data.width) === w && Number(data.height) === h ? "active" : ""}" data-size-preset="${w}x${h}"><b>${tag}</b><small>${w}×${h} · ${sub}</small></button>`,
        )
        .join("")}</div>
    </div>
    <div class="launch-row launch-compact-inputs">
      <div class="launch-field"><label for="lv-width">宽度 px</label><input id="lv-width" type="number" required min="${limits.width_min || 640}" max="${limits.size_max || 7680}" step="1" value="${esc(data.width)}"></div>
      <div class="launch-field"><label for="lv-height">高度 px</label><input id="lv-height" type="number" required min="${limits.height_min || 480}" max="${limits.size_max || 7680}" step="1" value="${esc(data.height)}"></div>
      <div class="launch-field launch-id-field">
        <label for="lv-username">游戏内 ID（仅本地离线）</label>
        <div class="launch-id-box"><img src="${esc(avatarUrl(userId))}" alt="" width="28" height="28"><input id="lv-username" required pattern="[A-Za-z0-9_]{1,16}" maxlength="16" value="${esc(data.username)}" placeholder="玩家 ID"></div>
      </div>
    </div>`;
}

export function javaRows(data, list) {
  return list.length
    ? list
        .map((item) => {
          const active = item.path === data.java_path;
          const tone = item.major
            ? `<span class="ok">Java ${esc(item.major)}</span>`
            : `<span class="ok">未探测</span>`;
          return `<label class="launch-java-item ${active ? "active" : ""}">
            <input type="radio" name="lv-java" value="${esc(item.path)}" ${active ? "checked" : ""}>
            <span class="meta"><b>${esc(item.version || "未知版本")} · ${esc(item.vendor || "未知发行方")}</b><small>${esc(item.path)}</small><small>${esc(item.arch || "")} ${item.source === "mojang" ? "· Mojang 运行时" : ""}</small></span>
            ${tone}
          </label>`;
        })
        .join("")
    : `<div class="launch-java-empty">尚未探测到 Java，点击「扫描本机 Java」或手动指定路径。</div>`;
}

export function javaMarkup(data, list) {
  return `<div class="launch-java">
      <div class="launch-tile-head">
        <div><h3>Java 运行环境</h3><small class="launch-tile-sub">推荐 Java 17 – 21 运行 Minecraft 1.20.1</small></div>
        <div class="launch-presets"><button type="button" class="small" id="lv-java-scan">扫描本机 Java</button><button type="button" class="small ghost" id="lv-java-manual">手动路径</button></div>
      </div>
      <div class="launch-java-list" id="lv-java-list">${javaRows(data, list)}</div>
    </div>`;
}
