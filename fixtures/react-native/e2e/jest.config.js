module.exports = {
  testTimeout: 120000,
  reporters: ['detox/runners/jest/reporter'],
  testEnvironment: 'detox/runners/jest/testEnvironment',
  setupFilesAfterEnv: ['detox/runners/jest/adapter'],
};
