// Local preview server for the Elite Task landing (not used in production deploy).
// Serves index.html at / and maps /landing-assets/* the same way nginx does in production.
const http = require("http");
const fs = require("fs");
const path = require("path");

const root = __dirname;
const port = Number(process.argv[2] || process.env.PORT || 7100);

const mime = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".svg": "image/svg+xml",
  ".ico": "image/x-icon",
  ".json": "application/json; charset=utf-8",
};

function resolveFile(urlPath) {
  if (urlPath === "/" || urlPath === "/index.html") return path.join(root, "index.html");
  if (urlPath === "/landing-assets/styles.css") return path.join(root, "styles.css");
  if (urlPath === "/landing-assets/app.js") return path.join(root, "app.js");
  if (urlPath.startsWith("/landing-assets/")) {
    const rel = urlPath.slice("/landing-assets/".length);
    return path.join(root, "assets", rel);
  }
  return path.join(root, urlPath.replace(/^\/+/, ""));
}

const server = http.createServer((req, res) => {
  const urlPath = decodeURIComponent(req.url.split("?")[0]);

  // Mock the tester-application API so the form works in local preview.
  if (req.method === "POST" && urlPath === "/public/tester-applications") {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
      res.writeHead(201, { "Content-Type": "application/json; charset=utf-8" });
      res.end(JSON.stringify({ status: "ok", preview: true }));
    });
    return;
  }

  const file = resolveFile(urlPath);
  if (!file.startsWith(root)) { res.writeHead(403); res.end(); return; }
  fs.readFile(file, (err, data) => {
    if (err) { res.writeHead(404); res.end("Not found"); return; }
    res.writeHead(200, { "Content-Type": mime[path.extname(file)] || "application/octet-stream" });
    res.end(data);
  });
});

server.listen(port, () => console.log(`Landing preview: http://localhost:${port}/`));
