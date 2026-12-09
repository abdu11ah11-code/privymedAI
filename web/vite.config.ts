import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// Two builds from one UI:
//   npm run build         -> web/dist, served by the FastAPI app (CSP set by the server).
//   npm run build:static  -> web/dist-static, a static Hugging Face Space: inference runs in
//                            the browser; the CSP is a <meta> tag (no server to send headers).
//
// Static CSP: scripts from this origin only, plus 'wasm-unsafe-eval' for ONNX Runtime's
// WebAssembly; network access only to Hugging Face (model download and its CDN redirects).
// Images: the Space serves binary files (the landing-page .webp screenshots) by redirecting
// to its storage CDN (us.aws.cdn.hf.co), and CSP also applies to the redirect target.
const STATIC_CSP = [
  "default-src 'self'",
  "script-src 'self' 'wasm-unsafe-eval'",
  "style-src 'self'",
  "img-src 'self' data: https://*.hf.co",
  "connect-src 'self' https://huggingface.co https://*.huggingface.co https://*.hf.co",
  "worker-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
].join("; ");

function staticCsp(): Plugin {
  return {
    name: "privymed-static-csp",
    transformIndexHtml: (html) =>
      html.replace("<head>", `<head>\n    <meta http-equiv="Content-Security-Policy" content="${STATIC_CSP}" />`),
  };
}

export default defineConfig(({ mode }) => ({
  plugins: mode === "static" ? [react(), staticCsp()] : [react()],
  base: mode === "static" ? "./" : "/",
  // Set here rather than in an .env file (.env* is git-ignored as a secrets pattern).
  define: { "import.meta.env.VITE_STATIC": JSON.stringify(mode === "static" ? "true" : "false") },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  build: { outDir: mode === "static" ? "dist-static" : "dist", sourcemap: false },
}));
