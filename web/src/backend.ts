// Chooses the backend at build time:
//   npm run build         -> server API (FastAPI app, Milestone 10)
//   npm run build:static  -> in-browser inference (static Hugging Face Space, Milestone 11)
import * as server from "./api";
import * as browser from "./static/browserBackend";

export const IS_STATIC = import.meta.env.VITE_STATIC === "true";

export const getSystems = IS_STATIC ? browser.getSystems : server.getSystems;
export const getExamples = IS_STATIC ? browser.getExamples : server.getExamples;
export const redact = IS_STATIC ? browser.redact : server.redact;
export const subscribeStatus: (fn: (s: string | null) => void) => () => void = IS_STATIC
  ? browser.subscribeStatus
  : () => () => undefined;
