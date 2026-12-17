// Static checks do not replace compilation and device testing in WeChat.
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const root = path.resolve(__dirname, "../../../miniprogram");
const nativeTags = new Set([
  "view", "text", "input", "textarea", "button", "picker",
  "image", "video", "canvas", "block", "scroll-view", "checkbox-group", "checkbox", "label",
]);
const manifest = JSON.parse(fs.readFileSync(path.join(root, "app.json"), "utf8"));
let checks = 0;

const theme=JSON.parse(fs.readFileSync(path.join(root,manifest.themeLocation),"utf8"));
for (const variant of ["dark","light"]) {
  for (const value of Object.values({...manifest.window,...manifest.tabBar}))
    if (typeof value === "string" && value.startsWith("@") && !theme[variant][value.slice(1)])
      throw Error("Undefined theme key "+value);
}
for (const tab of manifest.tabBar.list) {
  if (!manifest.pages.includes(tab.pagePath)) throw Error("Invalid tab "+tab.pagePath);
  for (const icon of [tab.iconPath,tab.selectedIconPath])
    if (!fs.existsSync(path.join(root,icon))) throw Error("Missing tab icon "+icon);
}
const entries = new Set(manifest.pages);
for (const name of entries) {
  const config = JSON.parse(fs.readFileSync(path.join(root,name+".json"),"utf8"));
  const custom = config.usingComponents || {};
  for (const entry of Object.values(custom)) entries.add(entry.replace(/^\//,""));
  const source = fs.readFileSync(path.join(root, name + ".js"), "utf8");
  new vm.Script(source, { filename: name + ".js" });
  const wxml = fs.readFileSync(path.join(root, name + ".wxml"), "utf8");
  const expressions = [...wxml.matchAll(/\{\{([\s\S]*?)\}\}/g)];
  for (const expression of expressions) {
    new vm.Script("(" + expression[1] + ")", { filename: name + ".wxml" });
  }
  for (const [,file] of wxml.matchAll(/src="(\/assets\/[^"{]+)"/g))
    if (!fs.existsSync(path.join(root,file))) throw Error("Missing asset "+file);
  const stack=[];
  for (const [tag,kind] of wxml.replace(/\{\{[\s\S]*?\}\}/g,"_").matchAll(/<\/?([A-Za-z][\w-]*)\b[^>]*>/g)) {
    if (tag.startsWith("</")) {
      if (stack.pop() !== kind) throw Error(name + " unbalanced " + kind);
    } else if (!tag.endsWith("/>")) stack.push(kind);
    if (!nativeTags.has(kind) && !custom[kind]) {
      throw new Error(name + " contains an unsupported native component: " + kind);
    }
  }
  if(stack.length) throw Error(name+" missing closing tag "+stack.pop());
  const handlers = [...wxml.matchAll(/\b(?:bind\w+|catch\w+)="([A-Za-z_$][\w$]*)"/g)].map(m => m[1]);
  for (const handler of handlers) {
    if (!new RegExp("\\b" + handler + "\\s*\\(").test(source)) {
      throw new Error(name + " missing handler " + handler);
    }
  }
  console.log("PASS", name, "native components,", expressions.length,
    "expressions and", handlers.length, "event bindings");
  checks++;
}
for (const file of ["app.js", "utils/api.js", "utils/chat-stream.js", "utils/topics.js"]) {
  new vm.Script(fs.readFileSync(path.join(root, file), "utf8"));
}
for (const file of ["project.config.json", "sitemap.json"]) {
  JSON.parse(fs.readFileSync(path.join(root, file), "utf8"));
}
checks += 6;
console.log(`${checks} static checks passed. This suite does not compile WXML/WXSS or run on a device.`);
