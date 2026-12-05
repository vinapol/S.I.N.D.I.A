import { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import editorWorker from "monaco-editor/editor/editor.worker.js?worker";
import cssWorker from "monaco-editor/language/css/css.worker.js?worker";
import htmlWorker from "monaco-editor/language/html/html.worker.js?worker";
import jsonWorker from "monaco-editor/language/json/json.worker.js?worker";
import tsWorker from "monaco-editor/language/typescript/ts.worker.js?worker";

type WorkerCtor = new () => Worker;

let ready = false;

/**
 * Monaco en ESM local. Le chargement par défaut (@monaco-editor/loader)
 * tire le script AMD depuis cdn.jsdelivr.net, qui a besoin de eval.
 * Ici le worker et l'éditeur viennent du bundle : la CSP peut rester
 * sans script distant et sans unsafe-eval.
 */
export function ensureMonaco(): void {
  if (ready || typeof window === "undefined") return;
  ready = true;

  globalThis.MonacoEnvironment = {
    getWorker(_workerId: string, label: string): Worker {
      const byLabel: Record<string, WorkerCtor> = {
        json: jsonWorker,
        css: cssWorker,
        scss: cssWorker,
        less: cssWorker,
        html: htmlWorker,
        handlebars: htmlWorker,
        razor: htmlWorker,
        typescript: tsWorker,
        javascript: tsWorker,
      };
      const Ctor = byLabel[label] ?? editorWorker;
      return new Ctor();
    },
  };

  loader.config({ monaco });
}
