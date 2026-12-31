const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();
  const pageErrors = [];
  const browserErrors = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  page.on('console', message => { if (message.type() === 'error') browserErrors.push(message.text()); });
  page.on('requestfailed', request => browserErrors.push('REQUEST_FAILED ' + request.url() + ' ' + (request.failure()?.errorText || '')));
  try {
    await page.goto('http://127.0.0.1:18260/', { waitUntil: 'domcontentloaded' });
    await page.locator('#loginBtn').waitFor({ state: 'visible', timeout: 30000 });
    await page.locator('#loginBtn').click();
    try {
      await page.waitForURL(/127\.0\.0\.1:18240\/realms\/statour\//, { timeout: 8000 });
    } catch (error) {
      throw new Error('Login click did not redirect to Keycloak. ' + JSON.stringify({
        currentUrl: page.url(),
        connectionText: await page.locator('#connectionText').innerText().catch(() => ''),
        browserErrors,
        pageErrors
      }));
    }
    await page.locator('#username').fill(process.env.ERP_TEST_USERNAME);
    await page.locator('#password').fill(process.env.ERP_TEST_PASSWORD);
    await page.locator('button[type="submit"]').click();
    try {
      await page.waitForURL('http://127.0.0.1:18260/', { timeout: 45000 });
    } catch (error) {
      throw new Error('OIDC callback did not complete. ' + JSON.stringify({
        currentUrl: page.url(),
        connectionText: await page.locator('#connectionText').innerText().catch(() => ''),
        browserErrors,
        pageErrors
      }));
    }
    await page.locator('#profileWrap').waitFor({ state: 'visible', timeout: 30000 });
    const firstName = (await page.locator('#profileName').innerText()).trim();
    if (!firstName) throw new Error('Profile name is empty after OIDC callback.');
    const firstCompanies = await page.locator('#tenantSelect option').allTextContents();
    if (!firstCompanies.some(value => value.includes('استاتور'))) {
      throw new Error('Statour is missing from the signed-in company selector: ' + JSON.stringify(firstCompanies));
    }
    const unassignedOption = page.locator('#tenantSelect option').filter({ hasText: 'شرکت آزمایش اتصال حساب · اتصال حساب به شرکت' });
    await unassignedOption.waitFor({ state: 'attached', timeout: 15000 });
    const unassignedId = await unassignedOption.getAttribute('value');
    await page.locator('#tenantSelect').selectOption(unassignedId);
    await page.waitForFunction(() => {
      const select = document.querySelector('#tenantSelect');
      const option = select?.selectedOptions?.[0];
      return option && option.textContent.includes('شرکت آزمایش اتصال حساب') && option.textContent.includes('owner');
    }, { timeout: 30000 });
    console.log('PASS: platform administrator can connect the current Keycloak subject to an unassigned company from the selector');
    const firstRefreshToken = await page.evaluate(() => sessionStorage.getItem('erp_refresh_token'));
    if (!firstRefreshToken) throw new Error('Refresh token was not persisted in sessionStorage.');
    console.log('PASS: real browser OIDC login, visible profile name and Statour membership');

    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('#profileWrap').waitFor({ state: 'visible', timeout: 45000 });
    await page.waitForFunction(() => {
      const select = document.querySelector('#tenantSelect');
      return select && Array.from(select.options).some(option => option.textContent.includes('استاتور'));
    }, { timeout: 45000 });
    const afterReloadName = (await page.locator('#profileName').innerText()).trim();
    const afterReloadCompany = await page.locator('#tenantSelect').inputValue();
    const afterReloadRefreshToken = await page.evaluate(() => sessionStorage.getItem('erp_refresh_token'));
    const loginVisible = await page.locator('#loginBtn').isVisible();
    if (!afterReloadName || !afterReloadCompany || !afterReloadRefreshToken || loginVisible) {
      throw new Error('Session did not survive browser reload: ' + JSON.stringify({
        profileNamePresent: !!afterReloadName,
        companySelected: !!afterReloadCompany,
        refreshTokenPresent: !!afterReloadRefreshToken,
        loginVisible
      }));
    }
    const restoredCompanyLabel = await page.locator('#tenantSelect').locator('option:checked').innerText();
    if (!restoredCompanyLabel.includes('شرکت آزمایش اتصال حساب') || !restoredCompanyLabel.includes('owner')) {
      throw new Error('Selected company membership was not restored after reload: ' + restoredCompanyLabel);
    }
    if (pageErrors.length) throw new Error('Browser JavaScript errors: ' + pageErrors.join(' | '));
    console.log('PASS: hard reload restores the authenticated session without logging out');
    console.log('PASS: profile name and selected Statour company survive hard reload');
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error('ERP_BROWSER_SESSION_TEST_FAILED:', error.stack || error.message);
  process.exit(1);
});
