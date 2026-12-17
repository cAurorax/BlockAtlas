/// Mirror of the backend parser: whitespace separates tokens, quotes group.
export function splitJvmText(text) {
  const raw = String(text || "").trim();
  if (!raw) return [];
  const tokens = [];
  let buffer = "";
  let quote = null;
  for (const char of raw) {
    if (quote) {
      if (char === quote) quote = null;
      else buffer += char;
    } else if (char === "'" || char === '"') {
      quote = char;
    } else if (/\s/.test(char)) {
      if (buffer) {
        tokens.push(buffer);
        buffer = "";
      }
    } else {
      buffer += char;
    }
  }
  if (quote) throw new Error("引号未闭合");
  if (buffer) tokens.push(buffer);
  return tokens;
}

// Same allowlist as atlas.launch.settings.is_assistant_jvm_arg. The assistant
// must never turn an arbitrary -D property, agent or command into a one-click action.
export function isAssistantJvmArg(token) {
  if (typeof token !== "string" || token.length > 100 || /\s/.test(token)) return false;
  if (token === "-Dfile.encoding=UTF-8" || /^-XX:(?:\+Use(?:G1|Z|Parallel|Serial)GC|[+-](?:UseStringDeduplication|AlwaysPreTouch|DisableExplicitGC|ParallelRefProcEnabled|UseCompressedOops|UseCompressedClassPointers)|G1HeapRegionSize=(?:1|2|4|8|16|32)[mM])$/.test(token))
    return true;
  const value = /^-XX:([A-Za-z0-9]+)=([1-9][0-9]{0,3})$/.exec(token);
  const limits = {MaxGCPauseMillis: 9999, InitiatingHeapOccupancyPercent: 100,
    G1ReservePercent: 50, ParallelGCThreads: 64, ConcGCThreads: 64};
  return Boolean(value && Number(value[2]) <= limits[value[1]]);
}

export function mergeAssistantJvm(current, incoming) {
  if (!Array.isArray(incoming) || !incoming.length || !incoming.every(isAssistantJvmArg))
    throw new Error("请选择支持的 JVM 参数");
  const previous = splitJvmText(current);
  const added = [];
  const key = token => /^-XX:\+Use\w+GC$/.test(token) ? "GC" : token.replace(/^-XX:[+-]/, "-XX:").split("=")[0];
  for (const token of incoming) {
    if (previous.includes(token) || added.includes(token)) continue;
    const conflict = [...previous, ...added].find(item => key(item) === key(token));
    if (conflict) throw new Error("与 " + conflict + " 冲突，请先移除冲突项");
    added.push(token);
  }
  const args = [current, ...added].filter(Boolean).join(" ");
  if (args.length > 2000) throw new Error("自定义 JVM 参数不能超过 2000 个字符");
  return {args, count: added.length};
}

export function joinJvmTokens(tokens) {
  return tokens
    .map((token) => (/\s/.test(token) ? `"${token}"` : token))
    .join(" ");
}

/// Reject the same options the server rejects, so the GUI explains itself.
export function jvmProblem(token) {
  if (!token.startsWith("-"))
    return `「${token}」不是以 - 开头的 JVM 选项`;
  if (/^-(Xms|Xmx|Xmn)/.test(token) || /^-XX:(Initial|Max|Min)HeapSize/.test(token))
    return "堆内存请用上方「内存分配」设置，自定义参数不能包含 -Xms / -Xmx / -Xmn";
  if (/^(-cp|-classpath|--class-path|-jar|-p|--module-path|-m|--module)/.test(token))
    return `启动器保留的 ${token.split("=", 1)[0]} 选项不能自定义`;
  if (token.includes('"') || token.includes("'"))
    return "参数值里不能包含引号";
  return "";
}
