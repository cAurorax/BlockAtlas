// A shader has a pinned version key for edits and a project slug for links.
function cardView(item, pack) {
  const shader = item.kind === "shader";
  const selected = shader ? pack.shaders || [] : pack.mods;
  return {
    title:item.title, slug:item.slug, reason:item.reason,
    kind:shader ? "shader" : "mod", added:selected.includes(item.slug),
    key:(shader ? "shader:" : "mod:")+item.slug,
  };
}

function sourceUrl(item) {
  return item.kind === "shader"
    ? "https://modrinth.com/shader/" + encodeURIComponent(item.project_slug)
    : "https://modrinth.com/mod/" + encodeURIComponent(item.slug);
}

function recommendationView(pack, items, remaining) {
  const choices = items.map(item => cardView(item, pack));
  const kinds = [...new Set(choices.map(item => item.kind))];
  if (!kinds.length && remaining) kinds.push(remaining);
  const mixed = kinds.length > 1;
  return {
    choices,
    loaders: mixed ? "Fabric + Iris" : kinds[0] === "shader" ? "Iris" : "Fabric",
    searchNotice: choices.length ? pack.search_notice || "" : "",
    batches: kinds.map(kind => ({
      kind,
      label: mixed ? "换一批 " + (kind === "shader" ? "光影包" : "Mod") : "换一批",
    })),
  };
}

module.exports = {cardView, sourceUrl, recommendationView};
