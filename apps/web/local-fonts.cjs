// Excalidraw 0.18.1 appends a CDN source even with EXCALIDRAW_ASSET_PATH set.
// Remove that one push in both the development and minified production builds.
module.exports = function localFonts(source) {
  const fallback = /[\w$]+\.push\(new URL\([\w$]+,\s*[\w$]+\.ASSETS_FALLBACK_URL\)\)/;
  if (!fallback.test(source)) throw new Error("Review Excalidraw font fallback after upgrade");
  return source.replace(fallback, "void 0");
};
