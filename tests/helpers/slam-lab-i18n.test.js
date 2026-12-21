import assert from 'node:assert/strict';
import { test } from 'node:test';
import { messages, resolveLanguage } from '../../services/frontend/src/lib/slamLabI18n.js';

test('explicit language selection overrides the browser preference', () => {
  assert.equal(resolveLanguage('en', 'ko-KR'), 'en');
  assert.equal(resolveLanguage('ko', 'en-US'), 'ko');
});

test('initial language follows Korean browser locales and otherwise uses English', () => {
  assert.equal(resolveLanguage(null, 'ko-KR'), 'ko');
  assert.equal(resolveLanguage(null, 'ko'), 'ko');
  assert.equal(resolveLanguage('unsupported', 'KO-KR'), 'ko');
  assert.equal(resolveLanguage(null, 'es-ES'), 'en');
  assert.equal(resolveLanguage(null, undefined), 'en');
});

test('every Korean UI message and metric label has an English counterpart', () => {
  assert.deepEqual(Object.keys(messages.en), Object.keys(messages.ko));
  assert.deepEqual(Object.keys(messages.en.metricLabels), Object.keys(messages.ko.metricLabels));
  for (const [key, value] of Object.entries(messages.ko)) {
    if (typeof value !== 'string' || !/[가-힣]/.test(value)) continue;
    assert.ok(!/[가-힣]/.test(messages.en[key]), key);
    if (key !== 'connect') assert.ok(messages.en[key].length, key);
  }
});
