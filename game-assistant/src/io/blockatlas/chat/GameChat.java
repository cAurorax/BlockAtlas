package io.blockatlas.chat;

import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.client.keybinding.v1.KeyBindingHelper;
import net.minecraft.client.option.KeyBinding;
import net.minecraft.client.util.InputUtil;
import org.lwjgl.glfw.GLFW;

public final class GameChat implements ClientModInitializer {
    @Override
    public void onInitializeClient() {
        var open = KeyBindingHelper.registerKeyBinding(new KeyBinding("key.blockatlas_chat.open",
                InputUtil.Type.KEYSYM, GLFW.GLFW_KEY_G, "key.categories.blockatlas_chat"));
        var capture = KeyBindingHelper.registerKeyBinding(new KeyBinding("key.blockatlas_chat.capture",
                InputUtil.Type.KEYSYM, GLFW.GLFW_KEY_H, "key.categories.blockatlas_chat"));
        var session = new ChatSession();
        ClientTickEvents.END_CLIENT_TICK.register(client -> {
            session.tickCommands(client);
            boolean take = false, show = false;
            while (capture.wasPressed()) take = true;
            while (open.wasPressed()) show = true;
            if ((show || take) && client.player != null && client.currentScreen == null && client.getOverlay() == null)
                client.setScreen(new ChatScreen(session, capture.getBoundKeyLocalizedText().getString(), take));
        });
    }
}
