import { chromium } from 'playwright-core';
import { createServer } from 'node:http';
import { readFile, mkdtemp, writeFile, rm, access } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const root=dirname(fileURLToPath(import.meta.url));
const args=process.argv.slice(2);
if (args.length!==2 || args[0]!=='--out') throw new Error('Usage: node demo.mjs --out runs/demo');
const out=resolve(args[1]);
try { await access(out); throw new Error('Output already exists; choose a new directory.'); }
catch(error) { if(error.code!=='ENOENT') throw error; }
const fixture=await readFile(join(root,'fixtures/index.html'));
const recipe=JSON.parse(await readFile(join(root,'recipe.example.json'),'utf8'));
const server=createServer((req,res)=>{ if(req.url==='/'){res.writeHead(200,{'content-type':'text/html; charset=utf-8'});res.end(fixture);}else{res.writeHead(404);res.end('Not found');} });
await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
const origin=`http://127.0.0.1:${server.address().port}`;
const scratch=await mkdtemp(join(tmpdir(),'dynamic-list-demo-'));
let browser;
try {
  browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined});
  const context=await browser.newContext();
  await context.route('**/*',async route=>{
    if(new URL(route.request().url()).origin===origin) await route.continue(); else await route.abort();
  });
  const page=await context.newPage();
  const response=await page.goto(origin+'/',{waitUntil:'domcontentloaded',timeout:10000});
  await page.locator(recipe.ready_selector).waitFor({state:'visible',timeout:5000});
  for(const step of recipe.steps){
    await page.locator(step.click).click({timeout:5000});
    await page.locator(step.wait_for).waitFor({state:'visible',timeout:5000});
  }
  const observation={mode:'local-browser-demo',source_url:origin+'/',captured_at:new Date().toISOString(),status:'completed',success:true,http_status:response.status(),truncated:false,
    configured_steps:recipe.steps.length,completed_steps:recipe.steps.length,stop_reason:'recipe_completed',button_disabled:await page.locator('#load-more').isDisabled(),completeness:'not_established'};
  await writeFile(join(scratch,'rendered.html'),await page.content());
  await writeFile(join(scratch,'observation.json'),JSON.stringify(observation,null,2)+'\n');
  const run=spawnSync(process.env.PYTHON || 'python3',[join(root,'export_items.py'),'--html',join(scratch,'rendered.html'),'--observation',join(scratch,'observation.json'),'--out',out],{encoding:'utf8'});
  process.stdout.write(run.stdout || ''); process.stderr.write(run.stderr || '');
  if(run.error) throw run.error;
  if(run.status!==0) throw new Error('Export exited '+run.status);
  console.log('Output: '+out);
}finally{
  if(browser) await browser.close();
  await new Promise(resolve=>server.close(resolve));
  await rm(scratch,{recursive:true,force:true});
}
