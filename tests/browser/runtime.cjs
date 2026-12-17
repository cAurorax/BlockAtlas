// Shared by the isolated suites and the optional browser diagnostics.
const {existsSync} = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');

function browserPath() {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  if (process.platform !== 'win32') return undefined;
  const roots = [process.env['ProgramFiles(x86)'], process.env.ProgramFiles, process.env.LOCALAPPDATA];
  for (const app of ['Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe']) {
    for (const root of roots.filter(Boolean)) {
      const file = path.join(root, app);
      if (existsSync(file)) return file;
    }
  }
  // Let Playwright select its installed Chromium on any platform.
  return undefined;
}

function launchBrowser() {
  return chromium.launch({
    executablePath: browserPath(),
    headless: true,
    args: ['--mute-audio', '--disable-background-networking'],
  });
}

module.exports = {launchBrowser};
