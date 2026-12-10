/* Drive the real console in Chromium on a new disk database and local HTTP server. */
const assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const readline = require("node:readline");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "..");
const temp = fs.mkdtempSync(path.join(os.tmpdir(), "ocean-ui-"));
const db = path.join(temp, "test.sqlite");
const python = process.env.PYTHON || "python3";
const server = spawn(python, ["-u", "-c", [
  "import sys", "from backend.app import app", "from backend.db import initialize",
  "from werkzeug.serving import make_server", "app.config['DATABASE']=sys.argv[1]",
  "initialize(sys.argv[1])", "s=make_server('127.0.0.1',0,app,threaded=True)",
  "print(s.server_port,flush=True)", "s.serve_forever()"].join("\n"), db],
  {cwd: root, stdio:["ignore","pipe","inherit"]});

function dbValue(sql) {
  return execFileSync(python, ["-c", "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute(sys.argv[2]).fetchone()[0])",
    db,sql], {encoding:"utf8"}).trim();
}
function gate() {
  let release;
  const wait = new Promise(resolve => {release = resolve;});
  return {wait,release};
}

async function main() {
  let browser;
  try {
    const output = readline.createInterface({input:server.stdout});
    const port = await new Promise((resolve,reject) => {
      output.once("line",resolve); server.once("error",reject);
      server.once("exit",code => reject(new Error("Test server exited with " + code)));
    });
    browser = await chromium.launch({executablePath:process.env.CHROME_BIN || undefined, headless:true});
    const page = await browser.newPage({viewport:{width:1280,height:900}});
    page.setDefaultTimeout(6500);
    const errors = [];
    page.on("pageerror",e => errors.push(e.message));
    const btn = (name, scope=page) => scope.getByRole("button",{name,exact:true});
    const visible = item => item.waitFor({state:"visible"});
    const search = page.getByRole("searchbox");
    const actor = page.getByLabel("Administrator");
    const table = page.getByRole("table");
    const row = serial => table.getByRole("button",{name:serial,exact:true});
    await page.goto("http://127.0.0.1:"+port, {waitUntil:"domcontentloaded"});
    await visible(row("EAST-0100"));
    if (process.env.UI_SCREENSHOT) await page.screenshot({path:process.env.UI_SCREENSHOT});
    await page.getByLabel("Per page").selectOption("1");
    await visible(row("EAST-0002"));
    await btn("Next").click(); await visible(row("EAST-0100"));
    const allPagesFile = page.waitForEvent("download");
    await btn("Export CSV").click();
    const allPagesCSV = fs.readFileSync(await (await allPagesFile).path(),"utf8");
    assert.deepEqual(allPagesCSV.trim().split("\r\n").slice(1).map(line => line.split(",")[2]),["EAST-0002","EAST-0100"]);
    await btn("Previous").click(); await visible(row("EAST-0002"));
    await page.getByLabel("Per page").selectOption("10");
    await btn("Learner ↕").click(); await visible(row("EAST-0100"));
    assert.equal(await table.locator("tbody tr").first().locator("td").first().textContent(),"Alex Lee");
    await btn("Learner ↑").click();
    await page.waitForFunction(() => document.querySelector("tbody tr td")?.textContent==="Morgan Chen");
    await search.fill("no matching learner");
    await visible(page.getByText("No certificates match your search."));
    await search.fill("0100");
    await visible(row("EAST-0100"));
    const filePromise = page.waitForEvent("download");
    await btn("Export CSV").click();
    const file = await filePromise;
    assert.equal(file.suggestedFilename(), "East-certificates.csv");
    assert.equal(fs.readFileSync(await file.path(),"utf8").trim(),
      "learner_name,course_title,serial_number,issue_date\r\nAlex Lee,Safety 101,EAST-0100,2026-01-11");
    console.log("UI PASS  Pagination, sort, empty state and current-filter CSV download");

    const listRoute = /\/api\/certificates\?/;
    const started = gate(), resume = gate();
    await page.route(listRoute,async route => {
      if (route.request().headers()["x-actor"]==="alice@east.test" && new URL(route.request().url()).searchParams.get("q")==="Alex") {
        const response = await route.fetch(); started.release(); await resume.wait;
        await route.fulfill({response}).catch(() => {});
      } else await route.continue();
    });
    await search.fill("Alex"); await started.wait;
    await visible(page.getByText("Loading certificates…"));
    await actor.selectOption("bob@west.test"); await visible(row("WEST-0100"));
    resume.release();
    await page.unrouteAll({behavior:"wait"});
    assert.doesNotMatch(await page.locator("main").innerText(),/EAST-/);
    await row("WEST-0100").click();
    await visible(page.getByRole("dialog").getByText("2026-01-10 21:30"));
    await btn("Close").click();
    console.log("UI PASS  Delayed East response discarded after switching to West; West local time checked");

    await actor.selectOption("alice@east.test"); await visible(row("EAST-0100"));
    await page.route(listRoute,route => route.fulfill({status:503,contentType:"application/json",
      body:JSON.stringify({error:"Verification service unavailable"})}), {times:1});
    await search.fill("EAST"); await visible(btn("Retry list")); await btn("Retry list").click();
    await visible(row("EAST-0100")); await search.fill(""); await visible(row("EAST-0002"));

    const keys = [];
    const submitted = gate(), loseResponse = gate();
    await page.route("**/api/issue", async route => {
      keys.push(route.request().headers()["idempotency-key"]);
      if (keys.length===1) {
        await route.fetch(); submitted.release(); await loseResponse.wait;
        await route.abort("failed");
      } else await route.continue();
    });
    await btn("Issue certificates").evaluate(el => {el.click();el.click();});
    await submitted.wait;
    assert.equal(await btn("Issuing…").isDisabled(),true);
    assert.equal(dbValue("SELECT count(*) FROM operations"),"1");
    loseResponse.release(); await visible(btn("Retry issuance")); await btn("Retry issuance").click();
    const outcomes = page.getByRole("region",{name:"Issuance results"});
    await visible(outcomes);
    assert.equal(keys.length,2); assert.equal(keys[0],keys[1]);
    assert.equal(await outcomes.getByText("issued",{exact:true}).count(),2);
    assert.equal(await outcomes.getByText("skipped",{exact:true}).count(),3);
    assert.equal(dbValue("SELECT count(*) FROM operations"),"1");
    console.log("UI PASS  List error and retry, double-click lock, committed response loss and same-key recovery");

    await row("EAST-0100").click();
    const dialog = page.getByRole("dialog");
    await visible(dialog.getByText("2026-01-11 00:30"));
    await btn("Revoke certificate").click(); await btn("Cancel").click();
    assert.equal(dbValue("SELECT count(*) FROM audit WHERE event='revoked'"),"0");
    await visible(dialog.getByText("valid",{exact:true}));
    await btn("Revoke certificate").click(); await btn("Confirm revocation").click();
    await visible(dialog.getByText("revoked",{exact:true}));
    await btn("Close").click();
    await page.reload(); await row("EAST-0100").click();
    await visible(dialog.getByText("revoked",{exact:true}));
    assert.equal(dbValue("SELECT count(*) FROM audit WHERE event='revoked'"),"1");
    await btn("Close").click();
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    assert.deepEqual(errors,[]);
    console.log("UI PASS  Cancel had no write, confirmed revocation persisted after reload; mobile page fits at 390px");
  } finally {
    if (browser) await browser.close();
    server.kill(); fs.rmSync(temp,{recursive:true,force:true});
  }
}
main().catch(error => {console.error(error);process.exitCode=1;});
