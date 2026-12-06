/**
 * Run electron-builder with a China-friendly binaries mirror.
 * Without winCodeSign (rcedit), Windows exe keeps the default Electron icon.
 */
const { spawnSync } = require("child_process");
const path = require("path");

const mirror =
  process.env.ELECTRON_BUILDER_BINARIES_MIRROR ||
  "https://npmmirror.com/mirrors/electron-builder-binaries/";

const env = {
  ...process.env,
  ELECTRON_BUILDER_BINARIES_MIRROR: mirror,
};

const args = process.argv.slice(2);
const builderCli = path.join(
  __dirname,
  "..",
  "node_modules",
  "electron-builder",
  "cli.js"
);

const result = spawnSync(process.execPath, [builderCli, ...args], {
  stdio: "inherit",
  env,
  windowsHide: true,
});

process.exit(result.status == null ? 1 : result.status);
