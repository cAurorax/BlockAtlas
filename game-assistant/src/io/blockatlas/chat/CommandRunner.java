package io.blockatlas.chat;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;
import net.minecraft.client.MinecraftClient;
import net.minecraft.text.Text;

/** Client-side defense-in-depth validation and tick-paced execution of approved commands. */
final class CommandRunner {
    private static final int MAX_COMMANDS = 8;
    private static final int MAX_COMMAND_LENGTH = 256;
    private static final int TICK_INTERVAL = 3;
    private static final Set<String> ALLOWED_PREFIXES = Set.of(
            "summon", "give", "effect", "time", "weather", "setblock", "fill",
            "enchant", "xp", "experience", "gamemode", "gamerule", "particle",
            "playsound", "title", "tp", "teleport", "clear"
    );
    private static final Set<String> SAFE_GAMERULES = Set.of(
            "doDaylightCycle", "doWeatherCycle", "keepInventory", "mobGriefing",
            "doMobSpawning", "fallDamage", "fireDamage", "drowningDamage",
            "doFireTick", "doInsomnia", "naturalRegeneration",
            "playersSleepingPercentage", "randomTickSpeed"
    );
    private static final Set<String> GAMEMODES = Set.of("survival", "creative", "adventure", "spectator");
    private static final Pattern BROAD_SELECTOR = Pattern.compile("(?<!\\w)@[ae](?:\\[|\\b)");
    private static final Pattern ALL_PLAYERS = Pattern.compile("(?<!\\w)@a(?:\\[|\\b)");
    private static final Pattern DIGITS = Pattern.compile("\\d+");

    private final Deque<String> queue = new ArrayDeque<>();
    private int cooldown;
    private int executed;

    static List<String> sanitize(List<String> raw) {
        if (raw == null || raw.isEmpty() || raw.size() > MAX_COMMANDS) return List.of();
        var cleaned = new ArrayList<String>(raw.size());
        for (String item : raw) {
            if (item == null) return List.of();
            String cmd = item.strip();
            if (cmd.startsWith("/")) cmd = cmd.substring(1).strip();
            if (!isAllowed(cmd)) return List.of();
            cleaned.add(cmd);
        }
        return cleaned;
    }

    private static boolean isAllowed(String cmd) {
        if (cmd.isEmpty() || cmd.length() > MAX_COMMAND_LENGTH) return false;
        for (int i = 0; i < cmd.length(); i++) {
            char ch = cmd.charAt(i);
            if (ch < 32 || ch == 127) return false;
        }
        String[] tokens = cmd.split("\\s+");
        if (tokens.length == 0) return false;
        String head = tokens[0].toLowerCase(Locale.ROOT);
        if (head.startsWith("minecraft:")) head = head.substring("minecraft:".length());
        if (!ALLOWED_PREFIXES.contains(head)) return false;

        return switch (head) {
            case "give", "enchant" -> tokens.length >= 2 && "@s".equals(tokens[1]);
            case "clear" -> tokens.length == 1 || "@s".equals(tokens[1]);
            case "title" -> tokens.length >= 3 && "@s".equals(tokens[1]);
            case "gamemode" -> tokens.length >= 2 && tokens.length <= 3
                    && GAMEMODES.contains(tokens[1].toLowerCase(Locale.ROOT))
                    && (tokens.length == 2 || "@s".equals(tokens[2]));
            case "xp", "experience" -> tokens.length >= 3
                    && (("add".equalsIgnoreCase(tokens[1]) || "set".equalsIgnoreCase(tokens[1]))
                        ? "@s".equals(tokens[2]) : "@s".equals(tokens[1]));
            case "tp", "teleport" -> tokens.length >= 2
                    && (!tokens[1].startsWith("@") || "@s".equals(tokens[1]))
                    && !BROAD_SELECTOR.matcher(cmd).find();
            case "effect" -> tokens.length >= 3
                    && ("give".equalsIgnoreCase(tokens[1]) || "clear".equalsIgnoreCase(tokens[1]))
                    && ("@s".equals(tokens[2])
                        || (tokens[2].startsWith("@e[") && tokens[2].contains("distance=..") && !tokens[2].contains("@a")));
            case "gamerule" -> tokens.length >= 2 && SAFE_GAMERULES.contains(tokens[1])
                    && (!"randomTickSpeed".equals(tokens[1]) || tokens.length < 3
                        || (DIGITS.matcher(tokens[2]).matches() && Integer.parseInt(tokens[2]) <= 100));
            case "playsound" -> !ALL_PLAYERS.matcher(cmd).find();
            default -> true;
        };
    }

    boolean enqueue(MinecraftClient client, List<String> commands) {
        if (client == null || client.player == null || client.world == null
                || client.player.networkHandler == null || !client.player.hasPermissionLevel(2)) {
            return false;
        }
        var valid = sanitize(commands);
        if (valid.isEmpty()) return false;
        queue.clear();
        queue.addAll(valid);
        cooldown = 0;
        executed = 0;
        return true;
    }

    void tick(MinecraftClient client) {
        if (queue.isEmpty()) return;
        if (client == null || client.player == null || client.world == null
                || client.player.networkHandler == null) {
            queue.clear();
            return;
        }
        if (cooldown > 0) {
            cooldown--;
            return;
        }
        String cmd = queue.pollFirst();
        if (cmd != null) {
            client.player.networkHandler.sendChatCommand(cmd);
            executed++;
        }
        if (queue.isEmpty()) {
            client.player.sendMessage(Text.literal("[工坊助手] 已执行 " + executed + " 条指令"), true);
        } else {
            cooldown = TICK_INTERVAL;
        }
    }
}
