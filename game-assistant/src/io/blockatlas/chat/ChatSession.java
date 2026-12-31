package io.blockatlas.chat;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import net.minecraft.client.MinecraftClient;

/** Only the client thread owns UI state. Network work survives closing a screen. */
final class ChatSession {
    private static final ExecutorService IO = Executors.newFixedThreadPool(2, r -> {
        var thread = new Thread(r, "BlockAtlas chat");
        thread.setDaemon(true);
        return thread;
    });
    private final ChatApi api = new ChatApi();
    private final Map<String, String> drafts = new HashMap<>();
    final CommandRunner runner = new CommandRunner();
    ChatApi.State state;
    ChatApi.Question pending;
    ChatApi.CommandProposal proposal;
    String answer = "", progress = "", error = "";
    boolean wiki, changing, stopping;
    boolean shareState = true;
    private boolean reading, refreshFailed;
    private int generation;
    private long refreshAt;
    int revision;

    String active() { return state == null ? "" : state.active().id(); }
    String draft() { return drafts.getOrDefault(active(), ""); }
    void draft(String value) {
        if (value.isEmpty()) drafts.remove(active());
        else drafts.put(active(), value);
    }
    boolean busy() { return pending != null || changing; }

    private void apply(ChatApi.State next) {
        if (!active().equals(next.active().id())) {
            wiki = false;
            proposal = null;
            drafts.keySet().removeIf(id -> next.threads().stream().noneMatch(t -> t.id().equals(id)));
        }
        if (!next.equals(state)) revision++;
        state = next;
        refreshAt = System.nanoTime() + 4_000_000_000L;
    }

    private void failed(Exception e) {
        error = e instanceof ChatApi.Failure ? e.getMessage() : "连接中断，请检查启动器服务";
        if (e instanceof ChatApi.Failure f && (f.code == 401 || f.code == 403)) {
            state = null;
            proposal = null;
            drafts.clear();
            revision++;
        }
    }

    void refresh(boolean force) {
        if (reading || busy() || (!force && System.nanoTime() < refreshAt)) return;
        reading = true;
        int id = generation;
        var client = MinecraftClient.getInstance();
        IO.execute(() -> {
            try {
                var next = api.state();
                client.execute(() -> {
                    reading = false;
                    if (id != generation) return;
                    if (refreshFailed || state == null || force) error = "";
                    refreshFailed = false;
                    apply(next);
                });
            } catch (Exception e) {
                client.execute(() -> {
                    reading = false;
                    if (id != generation) return;
                    refreshFailed = true;
                    failed(e);
                    refreshAt = System.nanoTime() + 5_000_000_000L;
                });
            }
        });
    }

    void change(String target) {
        if (busy() || state == null || active().equals(target)) return;
        changing = true;
        generation++;
        String previous = active();
        proposal = null;
        error = "";
        var client = MinecraftClient.getInstance();
        IO.execute(() -> {
            try {
                api.change(previous, target);
                var next = api.state();
                client.execute(() -> { changing = false; apply(next); });
            } catch (Exception e) {
                client.execute(() -> { changing = false; failed(e); refreshAt = 0; });
            }
        });
    }

    void submit(String screenshot) {
        if (busy() || state == null || !state.enabled()) return;
        if (screenshot == null ? draft().isBlank() : !state.supports_images()) return;
        generation++;
        String question = draft().isBlank() ? "请看这张游戏截图，我接下来该做什么？" : draft().strip();
        var snapshot = shareState ? GameState.capture(MinecraftClient.getInstance()) : null;
        var q = new ChatApi.Question(active(), UUID.randomUUID().toString(), question, wiki, screenshot, snapshot);
        pending = q;
        progress = screenshot == null ? "正在思考…" : "正在发送游戏截图…";
        draft("");
        wiki = false;
        proposal = null;
        answer = error = "";
        revision++;
        var client = MinecraftClient.getInstance();
        IO.execute(() -> {
            try {
                api.send(q, event -> client.execute(() -> update(q, event)));
            } catch (Exception e) {
                client.execute(() -> {
                    if (pending != q) return;
                    draft(q.value());
                    wiki = q.wiki();
                    failed(e);
                    finish();
                    refreshAt = 0;
                });
            }
        });
    }

    private void update(ChatApi.Question q, ChatApi.Event event) {
        if (pending != q) return;
        if (event.stopped()) {
            draft(q.value());
            wiki = q.wiki();
            error = "已停止回答";
            finish();
            return;
        }
        if (event.done()) {
            // The server has committed this turn. A failed follow-up read
            // must not put the original question back in the send box.
            var messages = new java.util.ArrayList<>(state.messages());
            messages.add(q.screenshot() == null ? java.util.List.of(q.value(), answer)
                    : java.util.List.of(q.value(), answer, "screenshot"));
            state = new ChatApi.State(state.threads(), messages, state.model(), state.enabled(),
                    state.supports_images(), q.request_id());
            finish();
            refreshAt = 0;
            refresh(false);
            return;
        }
        if (event.reset()) answer = "";
        if (event.commands() != null && event.commands().commands() != null
                && !event.commands().commands().isEmpty()) {
            proposal = event.commands();
            if (answer.isEmpty() && proposal.summary() != null) answer = proposal.summary();
        }
        if (event.status() != null) progress = event.status();
        if (event.progress() != null) progress = event.progress().label();
        if (event.delta() != null) { answer += event.delta(); progress = "正在回答…"; }
        revision++;
    }

    boolean executeProposal(MinecraftClient client) {
        if (proposal == null) return false;
        if (!runner.enqueue(client, proposal.commands())) {
            error = "无法执行指令：当前世界未开启作弊或指令未通过安全校验";
            revision++;
            return false;
        }
        proposal = null;
        error = "";
        revision++;
        return true;
    }

    void dismissProposal() {
        proposal = null;
        revision++;
    }

    void tickCommands(MinecraftClient client) {
        runner.tick(client);
    }

    private void finish() {
        pending = null;
        stopping = false;
        answer = progress = "";
        revision++;
    }

    void stop() {
        if (pending == null || stopping) return;
        stopping = true;
        var q = pending;
        var client = MinecraftClient.getInstance();
        IO.execute(() -> {
            try { api.stop(q); }
            catch (Exception e) {
                client.execute(() -> { if (pending == q) { stopping = false; failed(e); } });
            }
        });
    }
}
