import test from 'node:test';
import assert from 'node:assert/strict';
import { fmtNum, fmtUSD, filterExplorerRows, filterRadarRows } from '../src/util.js';

const row = (o) => ({ code: 'A', desc: 'desc', proc: 'Moulding', sup: 'S', parents: ['P1'], isRM: false, pm: 'L', status: 'COVERED', savedByParent: 0, ...o });

test('number formatting matches the original hub', () => {
  assert.equal(fmtNum(0.5, 'auto'), '0.50');
  assert.equal(fmtNum(0.00005), '0');
  assert.equal(fmtNum(12.3456, 'auto'), '12.35');
  assert.equal(fmtNum(12345.6, 'auto'), '12,346');
  assert.equal(fmtUSD(2_500_000), '$2.50M');
  assert.equal(fmtUSD(1500), '$1.5K');
});

test('explorer quick filters', () => {
  const rows = [row({ code: 'X', status: 'SHORTAGE' }), row({ code: 'Y', isRM: true, proc: 'Resin (RM)' }), row({ code: 'Z', savedByParent: 5, pm: 'P' })];
  assert.deepEqual(filterExplorerRows(rows, 'SHORT', '').map((r) => r.code), ['X']);
  assert.deepEqual(filterExplorerRows(rows, 'RM', '').map((r) => r.code), ['Y']);
  assert.deepEqual(filterExplorerRows(rows, 'NETTED', '').map((r) => r.code), ['Z']);
  assert.deepEqual(filterExplorerRows(rows, 'ALL', 'y').map((r) => r.code), ['Y']);
});

test('radar filters', () => {
  const rows = [row({ code: 'X', status: 'SHORTAGE', pm: 'P' }), row({ code: 'Y', status: 'PO_COVERED', pm: 'L' })];
  assert.deepEqual(filterRadarRows(rows, '', 'ALL', 'SHORT').map((r) => r.code), ['X']);
  assert.deepEqual(filterRadarRows(rows, '', 'L', 'ALL').map((r) => r.code), ['Y']);
  assert.deepEqual(filterRadarRows(rows, '', 'ALL', 'PO_COV').map((r) => r.code), ['Y']);
});
