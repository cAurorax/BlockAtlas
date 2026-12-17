// A shader has a pinned version key for edits and a project slug for links.
function cardView(item, pack) {
  const shader = item.kind === "shader";
  const selected = shader ? pack.shaders || [] : pack.mods;
  return {
    title:item.title, slug:item.slug, reason:item.reason,
    kind:shader ? "shader" : "mod", added:selected.includes(item.slug),
  };
}

function sourceUrl(item) {
  return item.kind === "shader"
    ? "https://modrinth.com/shader/" + encodeURIComponent(item.project_slug)
    : "https://modrinth.com/mod/" + encodeURIComponent(item.slug);
}

module.exports = {cardView, sourceUrl};
