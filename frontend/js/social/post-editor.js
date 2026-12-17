import { $, api, esc, modal, openModal, state, toast } from '../app/player-client.js';
import { item } from '../shared/items.js';
import { packEditor } from '../packs/pack-posts.js';
import { tagField, mountTags } from './post-fields.js';

export function createPostEditor({ visibility, refreshPostList, refreshMyPostCount }) {
  function publishCommit(commit) {
    const published = new Map();
    for (const release of commit.releases || []) {
      if (!published.has(release.pid)) published.set(release.pid, release);
    }
    if (!published.size) return editor(null, commit);
    openModal(
      '发布整合包',
      `<form id="publication-choice">
      <strong>${esc(commit.project)} · ${esc(commit.branch)} · ${esc(commit.version_name || 'v' + commit.rev)}</strong>
      <label for="publication-target">发布到</label><select id="publication-target">
        <option value="">新动态</option>
        ${[...published.values()].map((p) => `<option value="${p.pid}">更新 · ${esc(p.title || '动态 #' + p.pid)}（广场 ${esc(p.version_name || 'v' + p.rev)}）</option>`).join('')}
      </select><div class="modal-actions"><button type="submit">编辑动态</button></div></form>`,
      'feed',
    );
    const form = $('#publication-choice');
    form.onsubmit = async (e) => {
      e.preventDefault();
      const id = $('#publication-target').value;
      try {
        const target = id ? await api('/posts/' + id) : null;
        if (form.isConnected && modal.open) editor(target, commit);
      } catch (err) {
        toast(err.message);
      }
    };
  }

  async function editor(post = null, commit = null) {
    let media = post ? [...post.media] : [];
    openModal(
      post ? '编辑动态' : '发布动态',
      `<form id="post-form">
        <label for="post-title">标题</label>
        <input id="post-title" name="title" maxlength="80" placeholder="给动态起个标题" value="${esc(post?.title)}">
        <label for="post-content">正文</label>
        <textarea id="post-content" name="content" rows="4" maxlength="3000" placeholder="写下这次游玩的发现…">${esc(post?.content || '')}</textarea>
        <div class="post-fields">
          ${tagField('post-tags')}
          <div><label for="post-visibility">谁可以看</label><select id="post-visibility" name="visibility">
            ${Object.entries(visibility)
              .map(
                ([k, v]) =>
                  `<option value="${k}" ${(post ? post.visibility : state.user?.default_visibility || 'public') === k ? 'selected' : ''}>${v}</option>`,
              )
              .join('')}
          </select></div>
        </div>
        <label for="post-files" id="post-dropzone" class="drop-zone">
          <span>${item('shot', 22)}添加图片或视频</span>
          <span class="hint">可拖放或粘贴，最多 9 个文件，每个不超过 50 MB。大图和视频可能会压缩，请保留原件。</span>
          <input id="post-files" type="file" accept="image/jpeg,image/png,image/webp,image/gif,video/mp4,video/webm" multiple>
        </label>
        <div id="previews" class="preview-list"></div><p class="hint" role="status" id="upload-status"></p>
        ${
          commit
            ? `<div class="pack-attach">${item('bench', 24)}<span><b>${esc(commit.project)} · ${esc(commit.branch)} · ${esc(commit.version_name || 'v' + commit.rev)}</b>
          <small>${commit.mod_count} Mod · ${commit.shader_count} 光影 · ${esc(commit.message)}</small></span></div>`
            : packEditor(post)
        }
        <div class="modal-actions"><button type="button" class="ghost" id="cancel-post">取消</button><button type="submit" id="save-post">${post ? '保存修改' : '发布动态'}</button></div>
      </form>`,
      'edit',
    );
    const form = $('#post-form');
    if (commit && !post) {
      form.elements.title.value = commit.project.slice(0, 80);
      form.elements.content.value = commit.message;
    }
    const topics = mountTags(form, post?.tags || [], state.posts, esc, toast);
    const upload = new AbortController();
    modal.addEventListener('close', () => upload.abort(), { once: true });
    $('#cancel-post').onclick = () => modal.close();
    $('#post-title').focus();
    const previews = () => {
      $('#previews').innerHTML = media
        .map(
          (m, i) =>
            `<div class="preview">${m.kind === 'video' ? `<video src="${esc(m.url)}" controls></video>` : `<img src="${esc(m.url)}" alt="待发布图片">`}<button type="button" data-remove="${i}" aria-label="移除媒体">×</button></div>`,
        )
        .join('');
      form.querySelectorAll('[data-remove]').forEach(
        (b) =>
          (b.onclick = () => {
            media.splice(Number(b.dataset.remove), 1);
            previews();
          }),
      );
    };
    previews();
    async function uploadFiles(rawFiles) {
      const files = [...rawFiles];
      if (!files.length || !modal.open || !form.isConnected) return;
      if ($('#save-post').disabled) return toast('请等当前上传完成');
      if (files.length + media.length > 9) {
        toast('最多添加 9 个媒体');
        return;
      }
      const save = $('#save-post'),
        picker = $('#post-files'),
        status = $('#upload-status');
      save.disabled = picker.disabled = true;
      try {
        for (const [index, file] of files.entries()) {
          if (file.size > 50 * 1024 * 1024) throw new Error('单个文件不能超过 50 MB');
          status.textContent = `正在上传 ${index + 1}/${files.length}…`;
          const body = new FormData();
          body.append('file', file, file.name || 'paste.png');
          media.push(await api('/media', { method: 'POST', body, signal: upload.signal }));
          if (upload.signal.aborted || !form.isConnected) return;
          previews();
        }
        status.textContent = '上传完成';
      } catch (e) {
        if (upload.signal.aborted || !form.isConnected) return;
        toast(e.message);
        status.textContent = '部分文件未上传，请重试';
      } finally {
        save.disabled = picker.disabled = false;
      }
    }
    $('#post-files').onchange = async (event) => {
      await uploadFiles(event.target.files);
      event.target.value = '';
    };
    const dropzone = $('#post-dropzone');
    if (dropzone) {
      dropzone.ondragenter = dropzone.ondragover = (e) => {
        e.preventDefault();
        dropzone.classList.add('is-dragover');
      };
      dropzone.ondragleave = (e) => {
        if (!dropzone.contains(e.relatedTarget)) dropzone.classList.remove('is-dragover');
      };
      dropzone.ondrop = async (e) => {
        e.preventDefault();
        dropzone.classList.remove('is-dragover');
        const files = [...(e.dataTransfer?.files || [])].filter(
          (f) =>
            /^(image\/(jpeg|png|webp|gif)|video\/(mp4|webm))$/i.test(f.type) ||
            /\.(jpe?g|png|webp|gif|mp4|webm)$/i.test(f.name),
        );
        if (!files.length) {
          toast('请拖入 JPG / PNG / WebP / GIF 图片或 MP4 / WebM 视频');
          return;
        }
        await uploadFiles(files);
      };
    }
    const onPaste = async (e) => {
      if (!modal.open || !form.isConnected) {
        document.removeEventListener('paste', onPaste);
        return;
      }
      const items = [...(e.clipboardData?.items || [])];
      const imgs = items
        .filter((it) => it.type.startsWith('image/'))
        .map((it) => it.getAsFile())
        .filter(Boolean);
      if (!imgs.length) return;
      e.preventDefault();
      await uploadFiles(imgs);
    };
    document.addEventListener('paste', onPaste);
    modal.addEventListener('close', () => document.removeEventListener('paste', onPaste), { once: true });
    $('#post-form').onsubmit = async (event) => {
      event.preventDefault();
      const b = $('#save-post');
      b.disabled = true;
      try {
        const values = Object.fromEntries(new FormData(event.target));
        const tags = topics.commit();
        await api('/posts' + (post ? '/' + post.id : ''), {
          method: post ? 'PUT' : 'POST',
          body: {
            title: values.title,
            content: values.content,
            attach_pack: !!commit || values.attach_pack === 'on',
            pack_commit_id: commit?.id,
            tags,
            visibility: values.visibility,
            media_ids: media.map((m) => m.id),
          },
        });
        // Keep the release action blocked until its post is available as an update target.
        if (commit) await $('#pack-projects-bar')?.refreshProjects?.();
        if (b.isConnected) modal.close();
        if (!commit) {
          state.page = 1;
          await refreshPostList();
        }
        if (!post) refreshMyPostCount();
        toast(post ? '修改已保存' : '新的玩法已发布');
      } catch (e) {
        toast(e.message);
      } finally {
        b.disabled = false;
      }
    };
  }

  return { editor, publishCommit };
}
