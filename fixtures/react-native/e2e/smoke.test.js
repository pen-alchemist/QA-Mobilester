describe('Fixture smoke flow', () => {
  beforeAll(async () => { await device.launchApp({ newInstance: true }); });
  it('enters credentials and displays welcome', async () => {
    await element(by.id('username_input')).replaceText('qa@example.test');
    await element(by.id('password_input')).replaceText('secret');
    await element(by.id('login_button')).tap();
    await element(by.text('OK')).tap();
    await expect(element(by.id('status_label'))).toHaveText('Welcome');
  });
});
