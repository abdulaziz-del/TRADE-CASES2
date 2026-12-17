/* Actual browser smoke test against a local-only preview. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
  const url=process.argv[2];
  if(!/^http:\/\/(127\.0\.0\.1|localhost):\d+\//.test(url))throw Error('Use a local preview URL only');
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
  try{
    const page=await browser.newPage({viewport:{width:1440,height:950},acceptDownloads:true});
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    // No external calls from the isolated test: fonts and unrelated third-party resources are optional.
    await page.route('**/*',r=>new URL(r.request().url()).hostname==='127.0.0.1'||new URL(r.request().url()).hostname==='localhost'?r.continue():r.abort());
    await page.goto(url,{waitUntil:'domcontentloaded'});
    await page.locator('#nb-services').click();
    const root=page.locator('#trade-services');
    await root.getByText(/131 صف مطابق/).waitFor();
    await root.getByRole('button',{name:'تصدير النتائج CSV'}).waitFor();
    await root.getByLabel('القطاع (W/120)').selectOption('1');
    await root.getByLabel('بحث التزامات الخدمات').fill('Foreign equity limited to 75%');
    await root.getByText(/Foreign equity limited to 75%/).first().waitFor({state:'attached'});
    await root.getByLabel('بحث التزامات الخدمات').fill('');
    await root.getByLabel('القطاع (W/120)').selectOption('');
    await root.getByLabel('نوع البيانات').selectOption('mfn');
    await root.getByText(/4 صف مطابق/).waitFor();
    const [download]=await Promise.all([page.waitForEvent('download'),root.getByRole('button',{name:'تصدير النتائج CSV'}).click()]);
    assert.equal(download.suggestedFilename(),'GATS-MFN-results.csv');
    await root.getByLabel('نوع البيانات').selectOption('commitments');
    await root.getByLabel('عضو / نطاق اقتصادي').selectOption('GBR');
    await root.getByText(/0 صف مطابق/).waitFor();
    await root.getByLabel('عضو / نطاق اقتصادي').selectOption('SAU');
    await root.getByRole('button',{name:'المقارنة',exact:true}).click();
    await root.getByLabel('الخدمة / رمز W/120').selectOption('1.A.a');
    await root.getByText('Foreign equity limited to 75%',{exact:true}).waitFor();
    if(process.env.SCREENSHOT)await page.screenshot({path:process.env.SCREENSHOT,fullPage:false});
    await root.getByRole('button',{name:'دعم المفاوضات',exact:true}).click();
    await root.getByText(/خط الأساس السعودي/).waitFor();
    await root.getByRole('button',{name:'ملف المملكة',exact:true}).click();
    await root.getByText(/131 صف التزامات GATS و4 صف استثناء MFN/).waitFor();
    await root.getByRole('button',{name:'منازعات GATS',exact:true}).click();
    await root.getByText('منازعات GATS ذات الصلة بالعضو',{exact:true}).waitFor();
    await page.locator('#nb-saudi').click();
    await page.locator('#services-saudi').getByRole('button',{name:'عرض سجل الخدمات'}).click();
    await root.getByText(/131 صف التزامات GATS و4 صف استثناء MFN/).waitFor();
    await page.setViewportSize({width:390,height:844});
    assert.equal(await root.evaluate(e=>e.scrollWidth<=e.clientWidth+2),true,'mobile service panel overflow');
    await root.getByRole('button',{name:'البحث الموحد',exact:true}).click();
    await root.getByLabel('البحث الموحد').fill('DS567');
    await root.getByRole('button',{name:'بحث',exact:true}).click();
    await root.getByRole('button',{name:/DS567/}).waitFor();
    assert.deepEqual(errors,[]);
    console.log('Chromium: Saudi 131/4, filter, CSV download, unavailable UK, comparative original text, negotiation, Saudi Watch, unified search, mobile width passed.');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
