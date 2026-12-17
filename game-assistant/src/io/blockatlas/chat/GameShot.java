package io.blockatlas.chat;

import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.util.Base64;
import java.util.concurrent.CompletableFuture;
import javax.imageio.ImageIO;
import javax.imageio.stream.MemoryCacheImageOutputStream;
import net.minecraft.client.MinecraftClient;
import net.minecraft.client.texture.NativeImage;
import net.minecraft.client.texture.NativeImageBackedTexture;
import net.minecraft.client.texture.TextureManager;
import net.minecraft.client.util.ScreenshotRecorder;
import net.minecraft.util.Identifier;

/** One in-memory attachment. Only the render thread touches the framebuffer and texture. */
final class GameShot implements AutoCloseable {
    private final TextureManager textures;
    final Identifier preview;
    final int width, height;
    final CompletableFuture<String> jpeg;

    GameShot(MinecraftClient client) {
        textures = client.getTextureManager();
        try (var frame = ScreenshotRecorder.takeScreenshot(client.getFramebuffer())) {
            int w = frame.getWidth(), h = frame.getHeight();
            double scale = Math.min(1, 1120.0 / Math.max(w, h));
            width = Math.max(1, (int)Math.round(w * scale));
            height = Math.max(1, (int)Math.round(h * scale));
            var image = new NativeImage(width, height, false);
            try {
                frame.resizeSubRectTo(0, 0, w, h, image);
                int[] pixels = image.copyPixelsRgba();
                jpeg = CompletableFuture.supplyAsync(() -> encode(pixels, width, height));
                preview = textures.registerDynamicTexture("blockatlas_shot", new NativeImageBackedTexture(image));
            } catch (RuntimeException e) {
                image.close();
                throw e;
            }
        }
    }

    private static String encode(int[] pixels, int w, int h) {
        // NativeImage uses ABGR. Convert to RGB off the render thread.
        for (int i = 0; i < pixels.length; i++) {
            int c = pixels[i];
            pixels[i] = ((c & 255) << 16) | (c & 0xff00) | ((c >> 16) & 255);
        }
        var rgb = new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB);
        rgb.setRGB(0, 0, w, h, pixels, 0, w);
        var bytes = new ByteArrayOutputStream();
        try (var stream = new MemoryCacheImageOutputStream(bytes)) {
            if (!ImageIO.write(rgb, "jpeg", stream)) throw new IOException("JPEG unavailable");
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        return "data:image/jpeg;base64," + Base64.getEncoder().encodeToString(bytes.toByteArray());
    }

    @Override public void close() {
        textures.destroyTexture(preview);
    }
}
