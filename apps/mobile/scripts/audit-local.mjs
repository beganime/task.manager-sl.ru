import {chromium} from 'playwright-core';
import {mkdir,writeFile} from 'node:fs/promises';
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
await mkdir('audit-output',{recursive:true});
const results=[];
for(const email of ['leader@elite-task.ru','olesya@elite-task.ru']){
 const page=await browser.newPage({viewport:{width:360,height:800}});const errors=[];page.on('pageerror',e=>errors.push(String(e)));
 await page.goto('http://127.0.0.1:8088');
 await page.locator('input').nth(0).fill(email);await page.locator('input').nth(1).fill('demo12345');await page.getByText('Войти',{exact:true}).click();
 await page.getByText('Календарь',{exact:true}).waitFor();
 await page.getByText('Календарь',{exact:true}).click();
 await page.getByText('Добавить мероприятие',{exact:true}).waitFor();
 for(const width of [280,320,360,768,1440]){
  await page.setViewportSize({width,height:900});await page.waitForTimeout(400);
  const button=page.getByText('Добавить мероприятие',{exact:true});await button.scrollIntoViewIfNeeded();
  const bounds=await button.boundingBox();
  const layout=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth}));
  results.push({email,width,bounds,layout,errors});
  await page.screenshot({path:`audit-output/${email.split('@')[0]}-calendar-${width}.png`});
 }
 await page.setViewportSize({width:360,height:800});await page.getByText('Добавить мероприятие',{exact:true}).click();await page.waitForTimeout(300);
 console.log(email,'EVENT FORM', (await page.locator('body').innerText()).slice(-1600));
 await page.screenshot({path:`audit-output/${email.split('@')[0]}-event-form.png`});await page.close();
}
console.log(JSON.stringify(results));await writeFile('audit-output/results.json',JSON.stringify(results,null,2));await browser.close();
