"""Run every test pair through the real site code in headless Chrome (browser OCR + browser engine)."""
import asyncio, json, sys, hashlib, time
from pathlib import Path
from playwright.async_api import async_playwright
ROOT = Path("/home/claude/src/Clawback-v3")
URL = sys.argv[1]
OUT = Path(sys.argv[2])
sets = []
for c in json.loads((ROOT/"heldout-eval/run_A_original_labels/manifest.json").read_text()):
    d = ROOT/"heldout-eval/run_A_original_labels"
    sets.append(dict(set="held-out (now regression)", id=c["id"], bill=d/c["files"]["bill"], eob=d/c["files"]["eob"],
                     expected=c["expected_amount"], any=c["amount_any"], reason=c["expected_reason"]))
for c in json.loads((ROOT/"original-project/validation/challenges/manifest.json").read_text()):
    d = ROOT/"original-project/validation/challenges"
    sets.append(dict(set="original 16 (regression)", id=c["id"], bill=d/c["files"][0]["name"], eob=d/c["files"][1]["name"],
                     expected=c["expected_amount"], any=False, reason=c["expected_reason"]))
INIT = """window.__reports=[];const W=window.Worker;window.Worker=class extends W{constructor(u,o){super(u,o);this.addEventListener('message',e=>{if(e.data&&e.data.report)window.__reports.push(e.data.report)})}};"""
async def run_case(browser, c, sem):
    async with sem:
        ctx = await browser.new_context(); page = await ctx.new_page(); await page.add_init_script(INIT)
        t = time.time(); rec = dict(set=c["set"], id=c["id"], expected=c["expected"], reason=c["reason"])
        try:
            await page.goto(URL, wait_until="load")
            await page.set_input_files("#file0", str(c["bill"])); await page.set_input_files("#file1", str(c["eob"]))
            await page.click("#review")
            await page.wait_for_function("!document.getElementById('result').hidden || /Review stopped/.test(document.getElementById('events').textContent)", timeout=240000)
            r = await page.evaluate("window.__reports.at(-1)||null")
            text = await page.evaluate("document.getElementById('result').innerText + ' ' + document.getElementById('events').innerText")
            rec.update(status=r and r["status"], title=r and r["title"], actual=r and r["amount"],
                       questions=[q["key"] for q in (r or {}).get("questions", [])], stopped="Review stopped" in text,
                       events=await page.evaluate("document.getElementById('events').innerText"))
            blob = (text + " " + json.dumps(r or {})).lower()
            if c["any"]:
                ok = r is not None and (c["reason"] or "") in blob
            elif c["expected"] is None:
                ok = r is not None and r["amount"] is None and (c["reason"] is None or c["reason"].lower() in blob)
            else:
                ok = r is not None and r["amount"] == c["expected"]
            rec["passed"] = bool(ok)
        except Exception as e:
            rec.update(passed=False, error=str(e)[:300])
        rec["seconds"] = round(time.time()-t, 1)
        print(("PASS " if rec["passed"] else "FAIL ")+c["id"], rec.get("actual"), "exp", c["expected"], "|", rec.get("title"), rec.get("error",""), flush=True)
        await ctx.close(); return rec
async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        sem = asyncio.Semaphore(4)
        res = await asyncio.gather(*[run_case(browser, c, sem) for c in sets])
        await browser.close()
    OUT.write_text(json.dumps(res, indent=1))
asyncio.run(main())
