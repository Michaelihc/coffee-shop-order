// Vercel entry point for the public browser demo. Every request is rewritten
// here (see vercel.json) and handled by the same Express app as `npm start`.
import type { IncomingMessage, ServerResponse } from "http";
import type { Express } from "express";
import { createApp } from "../src/app";

let appPromise: Promise<Express> | null = null;

export default async function handler(req: IncomingMessage, res: ServerResponse) {
  appPromise ??= createApp();
  const app = await appPromise;
  app(req as Parameters<Express>[0], res as Parameters<Express>[1]);
}
