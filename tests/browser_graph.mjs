// Optional headless browser checks; no dependency is installed at runtime by the toolkit.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const require=createRequire(import.meta.url);
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const artifact=path.resolve(process.argv[2]);
const html=await readFile(artifact,'utf8');
const dataset=JSON.parse(html.match(/<script id="graph-data" type="application\/json">(.*?)<\/script>/s)[1]);
const browser=await chromium.launch({headless:true,executablePath:process.env.BROWSER_EXECUTABLE||undefined});
try{
 const page=await browser.newPage({viewport:{width:1440,height:1000}});
 const errors=[],network=[];
 page.on('pageerror',error=>errors.push(String(error)));
 page.on('request',request=>{if(/^https?:/.test(request.url()))network.push(request.url());});
 await page.goto(pathToFileURL(artifact).href);
 await page.waitForSelector('[data-node]');
 assert.equal(await page.evaluate(()=>visibleRows.length),dataset.transactions.length);
 assert.equal(await page.evaluate(()=>window.__pwned),undefined);
 const first=dataset.nodes[0].address;
 await page.locator('#search').fill(first);
 await page.locator('#find').click();
 assert.ok((await page.locator('#detail-body').innerText()).includes(first));
 assert.equal((await page.locator('#detail-body a').count())>0,dataset.viewer.allow_explorer);
 const labelled=dataset.nodes.find(node=>node.label);
 if(labelled){await page.locator('#search').fill(labelled.label);await page.locator('#find').click();assert.ok((await page.locator('#detail-body').innerText()).includes(labelled.label));assert.equal(await page.evaluate(()=>window.__pwned),undefined);}
 const initialEdges=await page.locator('.edge').count();
 await page.locator('#mode').selectOption('aggregated');
 assert.ok(await page.locator('.edge').count()<=initialEdges);
 await page.locator('#fit').click();
 const point=await page.locator('.edge').first().evaluate(element=>{for(const fraction of [.5,.3,.7,.2,.8]){const p=element.getPointAtLength(element.getTotalLength()*fraction),screen=new DOMPoint(p.x,p.y).matrixTransform(element.getScreenCTM());if(document.elementFromPoint(screen.x,screen.y)?.closest('.edge'))return {x:screen.x,y:screen.y};}throw Error('No visible edge hit point');});
 await page.mouse.click(point.x,point.y);
 assert.equal(await page.locator('#detail-title').innerText(),'Aggregated address pair');
 const max=dataset.transactions.reduce((a,row)=>BigInt(row.value_atomic)>a?BigInt(row.value_atomic):a,0n)+1n;
 const digits=max.toString().padStart(19,'0');
 await page.locator('#minimum').fill(digits.slice(0,-18)+'.'+digits.slice(-18));
 assert.equal(await page.evaluate(()=>visibleRows.length),0);
 await page.locator('#reset').click();
 assert.equal(await page.evaluate(()=>visibleRows.length),dataset.transactions.length);
 const firstTime=dataset.transactions[0].timestamp_utc.slice(0,19);
 await page.locator('#to-time').fill(firstTime);
 assert.equal(await page.evaluate(()=>visibleRows.length),0);
 await page.locator('#reset').click();
 await page.locator('#weight').selectOption('value');
 await page.locator('#size').selectOption('value');
 const before=await page.evaluate(()=>camera.k);
 const box=await page.locator('#canvas').boundingBox();
 await page.mouse.move(box.x+box.width/2,box.y+box.height/2);
 await page.mouse.wheel(0,-250);
 await page.waitForTimeout(100);
 assert.ok(await page.evaluate(()=>camera.k)>before);
 const prior=await page.evaluate(()=>camera.x);
 await page.mouse.move(box.x+10,box.y+70);
 await page.mouse.down();
 await page.mouse.move(box.x+65,box.y+100);
 await page.mouse.up();
 assert.notEqual(await page.evaluate(()=>camera.x),prior);
 if(dataset.transactions.some(row=>row.status==='failed')){
   await page.locator('#status').selectOption('failed');
   assert.ok(await page.evaluate(()=>edges.every(edge=>edge.value===0n)));
 }
 await page.locator('#reset').click();
 await page.locator('#fit').click();
 const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#download').click()]);
 const saved=JSON.parse(await readFile(await download.path(),'utf8'));
 assert.deepEqual(saved.transactions,dataset.transactions);
 assert.deepEqual(errors,[]);
 assert.deepEqual(network,[]);
 if(process.argv[3])await page.screenshot({path:process.argv[3],fullPage:true});
 console.log('Browser checks passed: search, selection, aggregation, exact amounts, UTC filtering, pan/zoom, failed status, no external requests.');
}finally{await browser.close();}
