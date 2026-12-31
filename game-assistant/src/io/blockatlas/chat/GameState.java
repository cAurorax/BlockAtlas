package io.blockatlas.chat;

import net.minecraft.client.MinecraftClient;
import net.minecraft.registry.Registries;

/** Capture only public game mechanics, on the client thread at send time. */
record GameState(long time_of_day, boolean fixed_time, float health, float max_health, int food,
                 int armor, int level, String dimension, String biome, String main_hand,
                 boolean can_run_commands) {
    static GameState capture(MinecraftClient client) {
        var world = client.world;
        var player = client.player;
        if (world == null || player == null) return null;
        var biome = world.getBiome(player.getBlockPos()).getKey()
                .map(key -> key.getValue().toString()).orElse(null);
        return new GameState(world.getTimeOfDay(), world.getDimension().hasFixedTime(),
                player.getHealth(), player.getMaxHealth(), player.getHungerManager().getFoodLevel(),
                player.getArmor(), player.experienceLevel, world.getRegistryKey().getValue().toString(),
                biome, Registries.ITEM.getId(player.getMainHandStack().getItem()).toString(),
                player.hasPermissionLevel(2));
    }
}
