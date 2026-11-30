import {chromium} from 'playwright-core';
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
const page=await browser.newPage({viewport:{width:360,height:800}});
await page.goto('http://127.0.0.1:8088');
await page.locator('input').nth(0).fill('olesya@elite-task.ru');await page.locator('input').nth(1).fill('demo12345');await page.getByText('Войти',{exact:true}).click();
await page.getByText('Задачи',{exact:true}).click();await page.getByText('Дата создания',{exact:true}).waitFor();
for(const label of ['Срочность','Дата создания','Срок']){
 const response=page.waitForResponse(r=>r.url().includes('/tasks?view=')&&r.status()===200);
 await page.getByText(label,{exact:true}).click();
 if(label!=='Срочность') await response; else response.catch(()=>{});
 await page.waitForTimeout(500);
 console.log(label, (await page.locator('body').innerText()).includes('Добавлена:'));
}
await page.screenshot({path:'audit-output/manager-tasks.png'});
console.log((await page.locator('body').innerText()).slice(0,1600));await browser.close();
