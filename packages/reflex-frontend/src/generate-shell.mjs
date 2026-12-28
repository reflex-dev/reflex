/**
 * Post-build script: writes the static SPA shell (build/client/__spa-fallback.html)
 * that ssr-serve.js sends to regular users for every URL.
 *
 * `react-router build` writes this file only with ssr:false, so this sends the
 * request the build sends then. React Router renders the root route alone, with
 * its HydrateFallback in place of a page, and marks the document as isSpaMode:
 * the client hydrates it at any URL and then loads the page of that URL.
 *
 * The X-Reflex-Shell-Gen header tells the root loader to short-circuit and
 * return { state: null } without contacting the Python backend.
 */
import { createRequestHandler } from "react-router";
import { writeFileSync } from "node:fs";

// React Router reads the SPA mode header only while this is set.
process.env.IS_RR_BUILD_REQUEST = "yes";

const build = await import("./build/server/index.js");
const handler = createRequestHandler(build, "production");

const response = await handler(
  new Request(new URL(build.basename, "http://localhost"), {
    headers: {
      "X-React-Router-SPA-Mode": "yes",
      "X-Reflex-Shell-Gen": "1",
    },
  }),
);
const html = await response.text();
if (response.status !== 200) {
  throw new Error(
    `Rendering the SPA shell failed (${response.status}): ${html}`,
  );
}

writeFileSync(
  new URL("./build/client/__spa-fallback.html", import.meta.url),
  html,
);
console.log("Generated build/client/__spa-fallback.html");
