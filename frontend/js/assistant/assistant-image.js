// Match the visual model's maximum input edge. Keep the larger crop source local.
const MODEL_EDGE = 896;
const MAX_JPEG_BYTES = 384 * 1024;

export function canvasImage(source, w, h, box, maxEdge = 1600) {
  const [x, y, r, b] = box || [0, 0, 1, 1];
  const width = Math.round((r - x) * w), height = Math.round((b - y) * h);
  const scale = Math.min(1, maxEdge / Math.max(width, height));
  if (Math.round(Math.min(width, height) * scale) < 6) throw Error('画面还未就绪，或选区太小。');
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const ctx = canvas.getContext('2d');
  // Sampling the video itself excludes DOM overlays and playback controls.
  ctx.drawImage(source, Math.round(x*w), Math.round(y*h), width, height, 0, 0, canvas.width, canvas.height);
  return canvas;
}

export function encodeUpload(source) {
  for (const edge of [MODEL_EDGE, 704, 512]) {
    const canvas = Math.max(source.width, source.height) <= edge ? source
      : canvasImage(source, source.width, source.height, null, edge);
    for (const quality of [.92, .82, .72]) {
      const image = canvas.toDataURL('image/jpeg', quality);
      if (!image.startsWith('data:image/jpeg;base64,')) throw Error('图片编码失败，请换一张图片。');
      const length = image.length - image.indexOf(',') - 1;
      const bytes = length * 3 / 4 - (image.endsWith('==') ? 2 : image.endsWith('=') ? 1 : 0);
      if (bytes <= MAX_JPEG_BYTES) {
        return {image, sizeLabel: `${canvas.width} × ${canvas.height} · ${Math.ceil(bytes / 1024)} KB`};
      }
    }
  }
  throw Error('压缩后的图片仍然过大，请先裁剪图片。');
}
