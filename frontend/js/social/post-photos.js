// A feed card shows one thumbnail even when the post contains several photos.
export function bindPostPhotos(root, posts, openPhotos) {
  const byId = new Map(posts.map(post => [post.id, post]));
  for (const img of root.querySelectorAll('[data-photo]')) {
    img.onclick = () => {
      const id = Number(img.closest('[data-post-id]')?.dataset.postId);
      const media = byId.get(id)?.media || [];
      const photos = media.filter(m => m.kind === 'image').map(({url}) => ({url}));
      const index = photos.findIndex(photo => photo.url === img.dataset.photo);
      if (index < 0) openPhotos([{url: img.dataset.photo}]);
      else openPhotos(photos, index);
    };
  }
}
