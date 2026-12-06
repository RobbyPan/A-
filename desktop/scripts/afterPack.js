/**
 * Embed custom icon into the Windows exe.
 * electron-builder's built-in rcedit (winCodeSign) often fails on Windows
 * without symlink privilege / GitHub access, so we patch after pack instead.
 */
const path = require("path");
const fs = require("fs");

exports.default = async function afterPack(context) {
  if (context.electronPlatformName !== "win32") return;

  const exeName = `${context.packager.appInfo.productFilename}.exe`;
  const exePath = path.join(context.appOutDir, exeName);
  const iconPath = path.join(__dirname, "..", "build", "icon.ico");

  if (!fs.existsSync(exePath)) {
    console.warn(`[afterPack] exe not found: ${exePath}`);
    return;
  }
  if (!fs.existsSync(iconPath)) {
    console.warn(`[afterPack] icon not found: ${iconPath}`);
    return;
  }

  const rcedit = require("rcedit");
  await rcedit(exePath, { icon: iconPath });
  console.log(`[afterPack] set icon on ${exeName}`);
};
