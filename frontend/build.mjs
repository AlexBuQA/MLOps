import { cp, mkdir, readFile, rm } from "node:fs/promises";

const html = await readFile("index.html", "utf8");
const js = await readFile("js/app.js", "utf8");
if (!html.includes('name="viewport"') || !html.includes('id="scoring-form"')) {
  throw new Error("Frontend contract check failed");
}
new Function(js.replace(/^\s*const API.*$/m, "const API = ''"));
await rm("dist", { recursive: true, force: true });
await mkdir("dist", { recursive: true });
for (const path of ["index.html", "styles.css", "config.js", "js", "assets"]) {
  await cp(path, `dist/${path}`, { recursive: true });
}
console.log("Static frontend validated and copied to dist/");
