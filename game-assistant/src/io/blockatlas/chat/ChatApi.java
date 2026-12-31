package io.blockatlas.chat;

import com.google.gson.Gson;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.function.Consumer;

/** Local chat capability only. Never read the player's launcher login or model settings. */
final class ChatApi {
    record Topic(String id, String title) {}
    record State(List<Topic> threads, List<List<String>> messages, String model, boolean enabled,
                 boolean supports_images, String last) {
        Topic active() { return threads.get(0); }
    }
    record Question(String thread_id, String request_id, String value, boolean wiki, String screenshot,
                    GameState game_state) {}
    record CommandProposal(String summary, List<String> commands) {}
    record Event(String delta, String status, Progress progress, boolean reset, String error, boolean done,
                 boolean stopped, CommandProposal commands) {}
    record Progress(String label) {}

    static final class Failure extends IOException {
        final int code;
        Failure(int code, String message) { super(message); this.code = code; }
    }

    private static final Gson JSON = new Gson();
    private final String origin = System.getenv("BLOCKATLAS_CHAT_ORIGIN");
    private final String token = System.getenv("BLOCKATLAS_CHAT_TOKEN");

    boolean configured() {
        return origin != null && origin.matches("http://(127\\.0\\.0\\.1|\\[::1\\]):[0-9]{1,5}")
                && token != null && !token.isBlank();
    }

    State state() throws IOException {
        return JSON.fromJson(request("", null, null), State.class);
    }

    void change(String active, String target) throws IOException {
        request("/thread", Map.of("op", target.isEmpty() ? "new" : "switch",
                "target", target, "active", active), null);
    }

    void stop(Question q) throws IOException {
        request("/stop", Map.of("thread_id", q.thread_id(), "request_id", q.request_id()), null);
    }

    void send(Question q, Consumer<Event> emit) throws IOException {
        request("/send", q, emit);
    }

    private String request(String path, Object body, Consumer<Event> emit) throws IOException {
        if (!configured()) throw new Failure(401, "请从方块工坊启动游戏并勾选游戏内助手");
        var http = (HttpURLConnection) new URL(origin + "/api/pack/game-chat" + path).openConnection(Proxy.NO_PROXY);
        try {
            http.setInstanceFollowRedirects(false);
            http.setUseCaches(false);
            http.setConnectTimeout(4000);
            http.setReadTimeout(emit == null ? 12000 : 100000);
            http.setRequestProperty("X-BlockAtlas-Game", token);
            if (body != null) {
                http.setDoOutput(true);
                http.setRequestProperty("Content-Type", "application/json");
                byte[] bytes = JSON.toJson(body).getBytes(StandardCharsets.UTF_8);
                http.setFixedLengthStreamingMode(bytes.length);
                try (var out = http.getOutputStream()) { out.write(bytes); }
            }
            int code = http.getResponseCode();
            if (code != 200) {
                String detail = "助手暂时不可用 (" + code + ")";
                if (http.getErrorStream() != null) {
                    try (var err = http.getErrorStream()) {
                        JsonObject json = JsonParser.parseString(new String(err.readNBytes(4096),
                                StandardCharsets.UTF_8)).getAsJsonObject();
                        if (json.has("detail") && json.get("detail").isJsonPrimitive())
                            detail = json.get("detail").getAsString();
                    } catch (RuntimeException ignored) { }
                }
                throw new Failure(code, detail);
            }
            try (var in = new BufferedReader(new InputStreamReader(http.getInputStream(), StandardCharsets.UTF_8))) {
                if (emit == null) return in.readLine();
                String line;
                while ((line = in.readLine()) != null) {
                    if (line.isBlank()) continue;
                    Event e = JSON.fromJson(line, Event.class);
                    if (e.error() != null) throw new Failure(0, e.error());
                    emit.accept(e);
                    if (e.done() || e.stopped()) return "";
                }
                throw new IOException("Incomplete response");
            }
        } finally { http.disconnect(); }
    }
}
