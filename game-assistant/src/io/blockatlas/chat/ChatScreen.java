package io.blockatlas.chat;

import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.gui.DrawContext;
import net.minecraft.client.gui.screen.Screen;
import net.minecraft.client.gui.tooltip.Tooltip;
import net.minecraft.client.gui.widget.ButtonWidget;
import net.minecraft.client.gui.widget.TextFieldWidget;
import net.minecraft.item.ItemStack;
import net.minecraft.item.Items;
import net.minecraft.text.OrderedText;
import net.minecraft.text.Text;
import org.lwjgl.glfw.GLFW;

final class ChatScreen extends Screen {
    private static final int INK = 0xFFF3F2DE, MUTED = 0xFFABBDB5, GREEN = 0xFF92E09B, GOLD = 0xFFFFCE7A;
    private static final ItemStack BOOK = new ItemStack(Items.WRITABLE_BOOK);
    private record Line(OrderedText text, int color) {}
    private final List<Line> lines = new ArrayList<>();
    private final ChatSession chat;
    private TextFieldWidget input;
    private ButtonWidget send, wiki, history, create, capture, share, runCommands, cancelCommands;
    private final String captureKey;
    private boolean captureRequested, wasProposal;
    private GameShot shot;
    private String submittedShot, shotError = "";
    private int x, y, w, h, rows, offset, maxOffset, revision = -1;
    private boolean browsing;
    private String thread = "";
    private List<ChatApi.Topic> topics = List.of();

    ChatScreen(ChatSession chat, String captureKey, boolean take) {
        super(Text.literal("工坊助手"));
        this.chat = chat;
        this.captureKey = captureKey;
        captureRequested = take && !chat.busy();
    }

    @Override protected void init() {
        w = Math.min(width - 16, 410);
        h = Math.min(height - 16, 300);
        x = (width - w) / 2;
        y = (height - h) / 2;
        rows = Math.max(1, (h - 97) / 12);
        revision = -1;
        share = button("", w - 163, 7, 47, () -> {
            chat.shareState = !chat.shareState;
            setFocused(input);
            update();
        });
        share.setTooltip(Tooltip.of(Text.literal("随问题发送游戏时间、维度、群系、血量、饱食度、护甲、等级、主手物品和指令权限状态。点击切换，不含坐标。")));
        history = button("会话", w - 113, 7, 39, () -> {
            browsing = !browsing;
            offset = 0;
            revision = -1;
            setFocused(browsing ? history : input);
            update();
        });
        create = button("+ 新建", w - 71, 7, 43, () -> select(""));
        button("×", w - 25, 7, 18, this::close);
        input = addDrawableChild(new TextFieldWidget(textRenderer, x + 9, y + h - 27,
                w - 151, 18, Text.literal("输入问题")));
        input.setMaxLength(400);
        input.setText(chat.draft());
        input.setChangedListener(value -> { if (!chat.busy()) chat.draft(value); });
        capture = button("截图", w - 138, h - 28, 37, () -> {
            if (shot != null) discardShot();
            else captureRequested = true;
            setFocused(input);
            update();
        });
        wiki = button("Wiki", w - 98, h - 28, 43, () -> {
            chat.wiki = !chat.wiki;
            setFocused(input);
        });
        send = button("发送", w - 52, h - 28, 44, this::submit);
        runCommands = addDrawableChild(ButtonWidget.builder(Text.literal("确认执行"), b -> {
            if (chat.executeProposal(client)) close();
            else update();
        }).dimensions(x + w - 107, y + h - 67, 58, 18).build());
        cancelCommands = addDrawableChild(ButtonWidget.builder(Text.literal("取消"), b -> {
            chat.dismissProposal();
            setFocused(input);
            update();
        }).dimensions(x + w - 46, y + h - 67, 36, 18).build());
        setInitialFocus(input);
        chat.refresh(true);
        update();
    }

    private ButtonWidget button(String label, int left, int top, int size, Runnable click) {
        return addDrawableChild(ButtonWidget.builder(Text.literal(label), b -> click.run())
                .dimensions(x + left, y + top, size, 20).build());
    }

    private void select(String id) {
        browsing = false;
        offset = 0;
        revision = -1;
        chat.change(id);
        setFocused(input);
        update();
    }

    private void discardShot() {
        if (shot != null) shot.close();
        shot = null;
        submittedShot = null;
        captureRequested = false;
        shotError = "";
    }

    @Override public void removed() {
        discardShot();
        super.removed();
    }

    private boolean ready() {
        return shot != null && shot.jpeg.isDone() && !shot.jpeg.isCompletedExceptionally()
                && chat.state != null && chat.state.supports_images();
    }

    private void submit() {
        if (chat.pending != null) chat.stop();
        else if (chat.state == null || !chat.state.enabled()) chat.refresh(true);
        else if (!captureRequested && (shot == null || ready())) {
            chat.submit(shot == null ? null : shot.jpeg.join());
            if (shot != null && chat.pending != null) submittedShot = chat.pending.request_id();
            offset = 0;
        }
        setFocused(input);
        update();
    }

    @Override public void tick() {
        input.tick();
        chat.refresh(false);
        update();
    }

    private void update() {
        if (!thread.equals(chat.active())) {
            if (!thread.isEmpty()) discardShot();
            thread = chat.active();
            offset = 0;
        }
        if (submittedShot != null && chat.pending == null) {
            if (chat.state == null || submittedShot.equals(chat.state.last())) discardShot();
            submittedShot = null;
        }
        if (!input.getText().equals(chat.draft())) input.setText(chat.draft());
        boolean connected = chat.state != null && chat.state.enabled();
        history.active = create.active = !chat.busy() && chat.state != null;
        share.active = !chat.busy();
        share.visible = !browsing;
        share.setMessage(Text.literal(chat.shareState ? "✓ 状态" : "状态关"));
        history.setMessage(Text.literal(browsing ? "返回" : "会话"));
        input.visible = wiki.visible = send.visible = capture.visible = !browsing;
        capture.active = !chat.busy() && !captureRequested;
        capture.setMessage(Text.literal(shot == null || chat.busy() ? "截图" : "移除"));
        input.setSuggestion(input.getText().isEmpty() && !chat.busy()
                ? (shot == null ? " 输入问题，回车发送" : " 输入问题，留空问下一步") : null);
        input.setEditable(!chat.busy() && chat.state != null);
        wiki.active = !chat.busy() && connected;
        wiki.setMessage(Text.literal(chat.wiki ? "✓ Wiki" : "Wiki"));
        send.setMessage(Text.literal(chat.pending != null ? "停止" : connected ? "发送" : "重试"));
        send.active = !chat.changing && !chat.stopping && !captureRequested
                && (chat.pending != null || !connected || (shot != null ? ready() : !chat.draft().isBlank()));
        boolean hasProposal = hasProposal();
        runCommands.visible = cancelCommands.visible = hasProposal;
        runCommands.active = hasProposal && client != null && client.player != null
                && client.player.hasPermissionLevel(2);
        cancelCommands.active = hasProposal;
        if (chat.state != null) topics = chat.state.threads();
        else topics = List.of();
        if (revision == chat.revision && wasProposal == hasProposal) return;
        revision = chat.revision;
        wasProposal = hasProposal;
        lines.clear();
        if (chat.state != null && !browsing) {
            for (var pair : chat.state.messages()) {
                message(pair.size() > 2 && "screenshot".equals(pair.get(2)) ? "我 · 游戏截图" : "我", pair.get(0), GOLD);
                message("工坊助手", pair.get(1), GREEN);
            }
            if (chat.pending != null) {
                message(chat.pending.screenshot() == null ? "我" : "我 · 游戏截图", chat.pending.value(), GOLD);
                if (!chat.answer.isEmpty()) message("工坊助手", chat.answer, GREEN);
            }
        }
        int visibleRows = visibleRows(hasProposal);
        maxOffset = Math.max(0, browsing ? topics.size() - topicRows() : lines.size() - visibleRows);
        offset = Math.min(offset, maxOffset);
    }

    private boolean hasProposal() {
        return chat.proposal != null && !browsing && !chat.busy() && shot == null;
    }

    private int visibleRows(boolean hasProposal) {
        return hasProposal ? Math.max(1, rows - 5) : rows;
    }

    private void message(String who, String value, int color) {
        lines.add(new Line(Text.literal(who).asOrderedText(), color));
        String body = value.replace("**", "").replaceAll("\\n{2,}", "\n")
                .replaceAll("(?m)^(\\d{1,2})\\. +(?=\\p{IsHan})", "$1、");
        for (var part : textRenderer.wrapLines(Text.literal(body), w - 31))
            lines.add(new Line(part, INK));
    }

    private int topicRows() { return Math.max(1, (h - 69) / 21); }

    @Override public void render(DrawContext g, int mouseX, int mouseY, float delta) {
        // At this point the world and HUD are complete, but no assistant UI has been drawn.
        if (captureRequested) {
            captureRequested = false;
            shotError = "";
            try {
                shot = new GameShot(client);
            } catch (RuntimeException ex) {
                shotError = "截图失败，请重试";
            }
            update();
        }
        renderBackground(g);
        g.fill(x, y, x+w, y+h, 0xF51B2523);
        g.drawBorder(x, y, w, h, 0xFF708678);
        g.fill(x+2, y+2, x+w-2, y+32, 0xFF2D4439);
        g.fill(x+1, y+32, x+w-1, y+33, 0xFF81BC78);
        g.drawItem(BOOK, x+8, y+8);
        var state = chat.state;
        String label = browsing ? "历史会话" : state == null ? "工坊助手" : state.active().title();
        int titleSpace = w - (browsing ? 146 : 196);
        text(g, label, 29, 7, titleSpace, INK);
        text(g, state == null ? "BlockAtlas" : state.enabled() ? state.model() : "模型未启用",
                29, 19, titleSpace, GREEN);
        int top = y + 39;
        boolean preview = shot != null && !browsing && !chat.busy();
        boolean hasProposal = hasProposal();
        int visibleRows = visibleRows(hasProposal);
        if (browsing) {
            for (int i = 0; i < topicRows() && i+offset < topics.size(); i++) {
                var topic = topics.get(i+offset);
                int row = top + i*21;
                boolean hover = mouseX >= x+8 && mouseX < x+w-8 && mouseY >= row && mouseY < row+20;
                g.fill(x+8, row, x+w-8, row+20, hover ? 0xFF435E50 : 0xFF293734);
                boolean active = topic.id().equals(thread);
                text(g, (active ? "◆  " : "◇  ") + topic.title(), 14, row-y+6, w-28, active ? GREEN : INK);
            }
        } else if (preview) {
            int area = h - 88;
            double scale = Math.min((w - 24.0) / shot.width, (double)area / shot.height);
            int pw = Math.max(1, (int)(shot.width * scale)), ph = Math.max(1, (int)(shot.height * scale));
            int px = x + (w - pw) / 2, py = top + (area - ph) / 2;
            g.drawBorder(px-1, py-1, pw+2, ph+2, 0xFF81BC78);
            g.drawTexture(shot.preview, px, py, pw, ph, 0f, 0f, shot.width, shot.height, shot.width, shot.height);
        } else if (lines.isEmpty()) {
            g.drawCenteredTextWithShadow(textRenderer, "工坊助手", width/2, top+visibleRows*6-13, GREEN);
            g.drawCenteredTextWithShadow(textRenderer, "试试问我「第一晚怎么过？」", width/2, top+visibleRows*6+3, INK);
        } else {
            int start = Math.max(0, lines.size()-offset-visibleRows);
            for (int i = 0; i < visibleRows && start+i < lines.size(); i++) {
                var line = lines.get(start+i);
                g.drawTextWithShadow(textRenderer, line.text(), x+12, top+i*12, line.color());
            }
        }
        if (hasProposal) {
            var cmds = chat.proposal.commands();
            g.fill(x+8, y+h-98, x+w-8, y+h-46, 0xFF20352D);
            g.drawBorder(x+8, y+h-98, w-16, 52, 0xFF81BC78);
            text(g, "待执行指令 (" + cmds.size() + " 条)", 13, h-93, w-26, GOLD);
            text(g, "/" + cmds.get(0), 13, h-81, w-26, INK);
            if (cmds.size() == 2) {
                text(g, "/" + cmds.get(1), 13, h-64, w-126, MUTED);
            } else if (cmds.size() > 2) {
                text(g, "/" + cmds.get(1) + " …等 " + cmds.size() + " 条", 13, h-64, w-126, MUTED);
            } else if (client != null && client.player != null && !client.player.hasPermissionLevel(2)) {
                text(g, "当前世界未开启作弊或无管理员权限", 13, h-64, w-126, GOLD);
            }
        }
        if (!preview && maxOffset > 0) {
            int track = (browsing ? topicRows()*21 : visibleRows*12) - 10;
            int pos = top + track * (browsing ? offset : maxOffset-offset) / maxOffset;
            g.fill(x+w-6, pos, x+w-4, pos+10, GREEN);
        }
        String hint = browsing ? "选择会话 · 滚轮翻页" :
                chat.stopping ? "正在停止…" : chat.changing ? "正在切换会话…" :
                chat.pending != null ? chat.progress : state == null ? "正在连接启动器…" :
                !state.enabled() ? "请在启动器的工坊助手中配置并启用模型" :
                preview && !state.supports_images() ? "当前模型不支持图片，请切换模型或移除截图" :
                preview && shot.jpeg.isCompletedExceptionally() ? "图片处理失败，请移除后重新截图" :
                preview && !shot.jpeg.isDone() ? "正在处理截图…" :
                preview ? "发送时附上截图 · 请检查聊天和坐标等隐私" :
                chat.wiki ? "本轮检索原版 Wiki · Java 1.20.1" : "游戏中按 " + captureKey + " 截图提问 · 滚轮翻页 · Esc 返回";
        String error = shotError.isEmpty() ? chat.error : shotError;
        text(g, error.isEmpty() ? hint : error, 9, browsing ? h-19 : h-43, w-18,
                !error.isEmpty() || (preview && !ready()) ? GOLD : preview ? GREEN : MUTED);
        super.render(g, mouseX, mouseY, delta);
    }

    private void text(DrawContext g, String value, int left, int top, int limit, int color) {
        g.drawTextWithShadow(textRenderer, textRenderer.trimToWidth(value, limit), x+left, y+top, color);
    }

    @Override public boolean mouseClicked(double mx, double my, int button) {
        if (browsing && button == 0 && mx >= x+8 && mx < x+w-8 && my >= y+39) {
            int row = (int)(my-y-39)/21;
            if (row < topicRows() && row+offset < topics.size()) {
                select(topics.get(row+offset).id());
                return true;
            }
        }
        return super.mouseClicked(mx, my, button);
    }

    @Override public boolean mouseScrolled(double mx, double my, double amount) {
        offset = Math.max(0, Math.min(maxOffset, offset + (amount > 0 ? 1 : -1) * (browsing ? -1 : 3)));
        return true;
    }

    @Override public boolean keyPressed(int key, int scan, int mods) {
        if (!browsing && (key == GLFW.GLFW_KEY_ENTER || key == GLFW.GLFW_KEY_KP_ENTER)) {
            if (!chat.busy()) submit();
            return true;
        }
        return super.keyPressed(key, scan, mods);
    }

    @Override public boolean shouldPause() { return true; }
}
