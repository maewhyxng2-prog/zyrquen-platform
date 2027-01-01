import test from 'node:test';
import assert from 'node:assert/strict';
import { routeParam } from './routeParams.ts';

test('routeParam passes a single string through', () => {
  assert.equal(routeParam('abc-123'), 'abc-123');
});

test('routeParam fails closed on array values', () => {
  assert.equal(routeParam(['a', 'b']), '');
});

test('routeParam fails closed on missing values', () => {
  assert.equal(routeParam(undefined), '');
});
