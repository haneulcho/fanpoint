const { chromium }=require('playwright');
const path=require('path');
const assert=require('node:assert/strict');
const fs=require('fs');
(async()=>{
 fs.mkdirSync('.build',{recursive:true});
 const ext=path.resolve('extension');
 const ctx=await chromium.launchPersistentContext('',{
  channel:process.env.CHROME_FOR_TESTING?undefined:'chromium',executablePath:process.env.CHROME_FOR_TESTING,
  headless:true,viewport:{width:424,height:970},deviceScaleFactor:2,
  args:['--disable-extensions-except='+ext,'--load-extension='+ext,'--disable-background-networking','--no-first-run']
 });
 try {
 const worker=ctx.serviceWorkers()[0]||await ctx.waitForEvent('serviceworker',{timeout:8000});
 const origin=new URL(worker.url()).host;
 console.log(origin);
 const p=await ctx.newPage();
 p.setDefaultTimeout(6000);
 p.on('console',msg=>console.log(msg.text().slice(0,130)));
 p.on('pageerror',err=>console.log('error',err.message));
 await ctx.route('https://www.youtube.com/**',route=>route.fulfill({contentType:'text/html; charset=utf-8',body:'<html><body><video></video><ytd-comment-thread-renderer><div id="content-text">0:42 Amazing dance!</div></ytd-comment-thread-renderer><ytd-comment-thread-renderer><div id="content-text">좋아요</div></ytd-comment-thread-renderer><script>Object.defineProperty(document.querySelector("video"), "duration",{value:180})</script></body></html>'}));
 await p.goto('chrome-extension://'+origin+'/panel.html');
 await p.screenshot({path:'.build/empty.png'});
 for(const [name,count,question,ts] of [['bts',24,'0:42 반응은 어때요?',42],['ateez',23,'카메라가 아쉽다는 댓글은?',68],['rescene',24,'1:32 보컬 반응은?',92]]) {
  await p.selectOption('#source',name);
  await p.click('#analyze');
  await p.waitForSelector('#report:not([hidden])');
  console.log(name,await p.locator('#status').innerText(),await p.locator('#meta').innerText());
  assert.match(await p.locator('#meta').innerText(),new RegExp('외국어 '+count+'개'));
  await p.screenshot({path:'.build/'+name+'.png',fullPage:true});
  await p.locator('summary').first().click();
  await p.screenshot({path:'.build/'+name+'-detail.png',fullPage:true});
  await p.locator('summary').first().click();
  const [opened]=await Promise.all([ctx.waitForEvent('page',{timeout:5000}),p.locator('.time').first().click()]);
  await opened.waitForURL('https://www.youtube.com/watch*'); const url=opened.url(); await opened.close(); const video=await ctx.newPage(); await video.goto(url);
  console.log(video.url());assert.ok(video.url().endsWith('&t='+ts+'s'));
  const code=fs.readFileSync('extension/read.js','utf8').split('export async')[0].replace('export ','');
  video.setDefaultTimeout(3000);
  await video.waitForSelector("ytd-comment-thread-renderer #content-text",{state:"visible"});
  console.log(await video.evaluate(()=>Array.from(document.querySelectorAll("#content-text"),n=>[n.innerText,n.checkVisibility(),n.getClientRects().length])));
  const got=await video.evaluate(code+';readVisibleVideo()');
  assert.deepEqual(got.comments,['0:42 Amazing dance!','좋아요']);
  assert.equal(await video.evaluate(code+';readVisibleVideo("'+got.id+'",42);document.querySelector("video").currentTime'),42);
  await video.close();
  await p.fill('#question',question);
  await p.click('#ask button');
  await p.waitForSelector('#answer blockquote');
  console.log((await p.locator('#answer').innerText()).slice(0,75));
  await p.screenshot({path:'.build/'+name+'-ask.png',fullPage:true});
  await p.click('#reset');
  await p.waitForSelector('#empty');
 }
 } finally{await ctx.close();}
})().catch(e=>{console.error(e);process.exit(1)});
