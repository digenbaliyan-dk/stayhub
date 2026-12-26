/**
 * Starts the StayHub dashboard on http://localhost:3000 (start-frontend.bat runs this file).
 *
 * It installs the dashboard's packages when they are missing or belong to another version, waits
 * until the dashboard answers before it opens the browser, and says in plain words what is wrong.
 * Only Node's own modules are used here, because nothing else may be installed yet.
 */
import { execSync, spawn } from "node:child_process";
import { existsSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const PORT = 3000;
const URL_ = `http://localhost:${PORT}`;
const frontend = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "frontend");
const next = path.join(frontend, "node_modules", "next", "dist", "bin", "next");
const stamp = path.join(frontend, "node_modules", ".stayhub-installed");

const say = (...lines) => console.log(["", ...lines, ""].join("\n"));
const stop = (...lines) => {
  say("StayHub could not start:", ...lines);
  process.exit(1);
};

/** True when a program already listens on the port. */
const listening = (port) => Promise.any(["127.0.0.1", "::1"].map((host) => new Promise((yes, no) => {
  const s = net.connect({ port, host });
  s.setTimeout(1500, () => { s.destroy(); no(); });
  s.once("connect", () => { s.destroy(); yes(true); });
  s.once("error", no);
}))).catch(() => false);

const [major, minor] = process.versions.node.split(".").map(Number);
if (major < 20 || (major === 20 && minor < 9)) {
  stop(`Node.js ${process.versions.node} is too old.`, "Install the LTS version from https://nodejs.org, then start this file again.");
}

if (await listening(PORT)) {
  stop(`Something is already running on ${URL_}, most likely an earlier StayHub window.`,
    "Close every black StayHub window (or restart the computer), then start this file again.");
}

// The mark is written after a complete install, so a half-finished one is done again.
// It names the computer type too: packages copied from another kind of computer do not work.
const wanted = `${process.platform}-${process.arch}\n${readFileSync(path.join(frontend, "package-lock.json"), "utf8")}`;
if (!existsSync(next) || !existsSync(stamp) || readFileSync(stamp, "utf8") !== wanted) {
  say("Getting the dashboard ready. The first time takes a few minutes and needs internet ...");
  rmSync(path.join(frontend, ".next"), { recursive: true, force: true }); // only the old version's cache
  try {
    execSync("npm install --no-audit --no-fund --loglevel=error", { cwd: frontend, stdio: "inherit" });
    writeFileSync(stamp, wanted);
  } catch {
    if (!existsSync(next)) {
      stop("The dashboard's packages could not be installed.", "Check the internet connection and start this file again.",
        "If it fails again, send a photo of this window.");
    }
    say("The packages could not be checked (no internet?). Trying with the ones already here.");
  }
}

if (!(await listening(8000))) {
  say("Note: the backend is not running yet. Also start scripts\\start-backend.bat, or you cannot sign in.");
}

const server = spawn(process.execPath, [next, "dev", "-p", String(PORT)], { cwd: frontend, stdio: "inherit" });
let ended = false;
server.on("exit", (code) => {
  ended = true;
  if (code) say("The dashboard stopped. Send a photo of this window if you do not know why.");
  process.exit(code ?? 0);
});
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => server.kill(signal));

while (!ended && !(await listening(PORT))) await new Promise((r) => setTimeout(r, 500));
if (!ended) {
  say(`StayHub is running: ${URL_}`, "Keep this window open. Close it to stop StayHub.");
  const open = { win32: `start "" ${URL_}`, darwin: `open ${URL_}` }[process.platform];
  if (open && !process.env.STAYHUB_NO_BROWSER) try { execSync(open); } catch { /* the address is on the screen */ }
}
