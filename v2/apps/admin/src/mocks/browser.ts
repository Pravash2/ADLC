import { setupWorker } from "msw/browser";
import { handlers } from "./handlers";
import { apiMode, selectHandlers } from "./mode";

export const worker =
  typeof window !== "undefined" ? setupWorker(...selectHandlers(handlers, apiMode())) : null;

