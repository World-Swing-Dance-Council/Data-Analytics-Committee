// Extract the window.__NUXT__ payload from a saved danceconvention.net HTML page
// and print it as JSON. The payload is a minified IIFE, so we evaluate it in a
// bare sandbox instead of parsing it by hand.
//
// Usage: node dc_nuxt_extract.js <saved.html> [out.json]
const fs = require("fs");
const vm = require("vm");

const html = fs.readFileSync(process.argv[2], "utf8");
const start = html.indexOf("window.__NUXT__=");
if (start < 0) { console.error("no __NUXT__ found"); process.exit(2); }
// payload ends at the closing </script> of that inline script tag
const end = html.indexOf("</script>", start);
const code = html.slice(start, end);

const sandbox = { window: {} };
vm.createContext(sandbox);
vm.runInContext(code, sandbox, { timeout: 30000 });
const out = JSON.stringify(sandbox.window.__NUXT__);
if (process.argv[3]) {
  fs.writeFileSync(process.argv[3], out);
  console.error("wrote " + out.length + " bytes -> " + process.argv[3]);
} else {
  console.log(out);
}
