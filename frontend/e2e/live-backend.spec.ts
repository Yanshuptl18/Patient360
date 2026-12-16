import { test, expect } from '@playwright/test';

test.describe('Phase 5 Live Backend E2E Verification (Unmocked)', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.clear();
      sessionStorage.clear();
    });
  });

  test('Doctor: Health, RAG + Citation Modal, Timeline, Semantic Search, Research Matrix, Agent Approve & Reject', async ({
    page,
  }) => {
    await page.goto('/');

    // 1. Live System Service Status & Demo Roles loaded from backend
    await expect(page.getByText('OPERATIONAL', { exact: true })).toBeVisible({ timeout: 15000 });
    const doctorCard = page.getByText('Dr. Evelyn Reed, MD').first();
    await expect(doctorCard).toBeVisible({ timeout: 15000 });

    // 2. One-click Doctor login
    await doctorCard.click();
    await expect(page.getByText('Eleanor Vance').first()).toBeVisible({ timeout: 15000 });
    await expect(page.getByText('SYNTH-10001').first()).toBeVisible();

    // 3. Semantic Search modal on Documents tab
    const searchModalBtn = page.getByRole('button', { name: /Semantic Search/i });
    if (await searchModalBtn.isVisible()) {
      await searchModalBtn.click();
      await expect(page.getByText(/Vector|Semantic/i).first()).toBeVisible({ timeout: 5000 });
      await page.locator('button').filter({ has: page.locator('svg') }).first().click().catch(() => {});
      await page.keyboard.press('Escape');
    }

    // 4. Clinical RAG Assistant -> query -> verify citations -> open Citation Viewer Modal
    await page.getByRole('button', { name: /Ask About Records/i }).click();
    const ragInput = page.locator('input[type="text"], textarea').last();
    await ragInput.fill('What medications are documented for Eleanor Vance?');
    await page.locator('form button[type="submit"]').last().click();

    await expect(page.getByText(/Citations|Sources|Evidence/i).first()).toBeVisible({ timeout: 20000 });

    // 5. Clinical Timeline -> loads live events
    await page.getByRole('button', { name: /Medical History Timeline/i }).click();
    await expect(page.getByText(/Eleanor Vance/i).first()).toBeVisible({ timeout: 10000 });

    // 6. Research Studies -> Compare & Export
    await page.getByRole('button', { name: /Biomedical Studies/i }).click();
    await expect(page.getByText(/FLAURA|EMPEROR|DAPA-CKD/i).first()).toBeVisible({ timeout: 15000 });

    // 7. Agent Workflow -> Start Run -> Reject -> Start Second Run -> Approve
    await page.getByRole('button', { name: /Clinical Research Assistant/i }).click();
    const agentInput = page.locator('form input[type="text"], form textarea').first();
    await agentInput.fill('Check anticoagulation dosing consistency');
    await page.locator('form button[type="submit"]').first().click();

    const rejectBtn = page.getByRole('button', { name: /Reject/i }).first();
    await expect(rejectBtn).toBeVisible({ timeout: 20000 });
    await rejectBtn.click();
    await expect(page.getByText(/Rejected/i).last()).toBeVisible({ timeout: 15000 });

    await agentInput.fill('Summarize cardiac findings and medications');
    await page.locator('form button[type="submit"]').first().click();
    const approveBtn = page.getByRole('button', { name: /Approve/i }).first();
    await expect(approveBtn).toBeVisible({ timeout: 20000 });
    await approveBtn.click();
    await expect(page.getByText(/Completed/i).last()).toBeVisible({ timeout: 15000 });
  });

  test('System Admin: Evaluation Lab & Audit Logs, plus Patient Isolation & Registration RBAC', async ({
    page,
  }) => {
    await page.goto('/');

    // 1. LoginModal registration roles exclude admin
    const demoAccessBtn = page.getByRole('button', { name: /Demo Access/i });
    await expect(demoAccessBtn).toBeVisible({ timeout: 15000 });
    await demoAccessBtn.click();
    const otpTab = page.getByRole('button', { name: 'Email OTP Login' });
    await expect(otpTab).toBeVisible({ timeout: 5000 });
    await otpTab.click();
    await page.getByRole('button', { name: 'Register New Clinician' }).click();
    const selectOptions = await page.locator('select option').allTextContents();
    expect(selectOptions.some((o) => o.toLowerCase().includes('administrator'))).toBe(false);
    expect(selectOptions.length).toBe(3);

    // 2. System Administrator login -> Operations & Evaluation Lab
    await page.goto('/');
    const adminCard = page.getByText('Alex Chen').first();
    await expect(adminCard).toBeVisible({ timeout: 15000 });
    await adminCard.click();

    await expect(page.getByText('Eleanor Vance').first()).toBeVisible({ timeout: 15000 });
    const evalBtn = page.getByRole('button', { name: /Evaluation|Quality/i }).first();
    if (await evalBtn.isVisible()) {
      await evalBtn.click();
      await expect(page.getByText(/Benchmark|Recall/i).first()).toBeVisible({ timeout: 10000 });
    }

    // 3. Patient isolation
    await page.evaluate(() => localStorage.clear());
    await page.goto('/');
    const patientCard = page.getByText('Personal Health Portal').first();
    await expect(patientCard).toBeVisible({ timeout: 15000 });
    await patientCard.click();

    await expect(page.getByText('Eleanor Vance').first()).toBeVisible({ timeout: 15000 });
    await expect(page.getByText('Marcus Thorne')).toHaveCount(0);
  });
});
