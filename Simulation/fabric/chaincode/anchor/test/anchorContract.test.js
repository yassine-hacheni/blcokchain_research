'use strict';

/*
 * Offline unit tests for the anchor chaincode.
 *
 * Run with:  npm test   (or: node --test test/anchorContract.test.js)
 *
 * No Fabric runtime, Docker, or network access is required: the tests inject a
 * small in-memory ctx.stub mock that implements the subset of the ChaincodeStub
 * API used by the contract (state, events, iterator and history methods).
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const { AnchorContract, contracts } = require('../index.js');

const VALID_ROOT = 'a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90';
const VALID_ROOT_UPPER = VALID_ROOT.toUpperCase();
const SIG_HEX = 'deadbeef'.repeat(16);

class MockIterator {
  constructor(entries) {
    this.entries = entries;
    this.index = 0;
    this.closed = false;
  }

  async next() {
    if (this.index >= this.entries.length) {
      return { done: true };
    }
    const value = this.entries[this.index];
    this.index += 1;
    return { value, done: false };
  }

  async close() {
    this.closed = true;
  }
}

/**
 * Create an in-memory transaction context.
 * options: { txId, timestamp }
 */
function createMockContext(options = {}) {
  const state = new Map(); // key -> JSON string
  const history = new Map(); // key -> [{txId, timestamp, isDelete, value}]
  const events = [];
  const iterators = [];

  const stub = {
    txId: options.txId || 'tx-0001',
    timestamp: options.timestamp || { seconds: 1700000000, nanos: 500000000 },

    async getState(key) {
      if (!state.has(key)) return Buffer.alloc(0);
      return Buffer.from(state.get(key), 'utf8');
    },

    async putState(key, value) {
      assert.ok(Buffer.isBuffer(value), 'putState should receive a Buffer');
      const text = value.toString('utf8');
      state.set(key, text);
      if (!history.has(key)) history.set(key, []);
      history.get(key).push({
        txId: stub.txId,
        timestamp: stub.timestamp,
        isDelete: false,
        value: Buffer.from(text, 'utf8'),
      });
    },

    async delState(key) {
      state.delete(key);
      if (!history.has(key)) history.set(key, []);
      history.get(key).push({
        txId: stub.txId,
        timestamp: stub.timestamp,
        isDelete: true,
        value: Buffer.alloc(0),
      });
    },

    async setEvent(name, payload) {
      events.push({
        name,
        payload: Buffer.isBuffer(payload) ? payload.toString('utf8') : String(payload),
      });
    },

    getTxID() {
      return stub.txId;
    },

    getTxTimestamp() {
      return stub.timestamp;
    },

    async getStateByRange(startKey, endKey) {
      const keys = Array.from(state.keys())
        .filter((key) => key >= startKey && key < endKey)
        .sort();
      const entries = keys.map((key) => ({
        key,
        value: Buffer.from(state.get(key), 'utf8'),
      }));
      const iterator = new MockIterator(entries);
      iterators.push(iterator);
      return iterator;
    },

    async getHistoryForKey(key) {
      const rows = (history.get(key) || []).map((row) => ({
        txId: row.txId,
        timestamp: row.timestamp,
        isDelete: row.isDelete,
        value: Buffer.from(row.value || ''),
      }));
      const iterator = new MockIterator(rows);
      iterators.push(iterator);
      return iterator;
    },
  };

  return { ctx: { stub }, state, history, events, iterators };
}

function validArgs(overrides = {}) {
  return {
    seq: '1',
    rootHex: VALID_ROOT,
    nRecords: 10,
    sealedAt: '2026-01-15T10:00:00.000Z',
    gatewayId: 'gw-org1-001',
    gatewaySignatureHex: SIG_HEX,
    ...overrides,
  };
}

async function callAnchorBatch(contract, ctx, overrides = {}) {
  const a = validArgs(overrides);
  return contract.anchorBatch(
    ctx,
    a.seq,
    a.rootHex,
    a.nRecords,
    a.sealedAt,
    a.gatewayId,
    a.gatewaySignatureHex
  );
}

test('module exports AnchorContract and contracts array (Fabric contract API layout)', () => {
  assert.equal(typeof AnchorContract, 'function');
  assert.ok(Array.isArray(contracts));
  assert.equal(contracts.length, 1);
  assert.equal(contracts[0], AnchorContract);
  const contract = new AnchorContract();
  assert.equal(contract.name, 'AnchorContract');
});

test('anchorBatch stores only anchor metadata under anchor:<seq> and emits AnchorCommitted', async () => {
  const contract = new AnchorContract();
  const { ctx, state, events } = createMockContext({ txId: 'tx-abc-123' });

  const result = await callAnchorBatch(contract, ctx);
  const record = JSON.parse(result);

  assert.deepEqual(record, {
    docType: 'anchor',
    seq: '1',
    rootHex: VALID_ROOT.toLowerCase(),
    nRecords: 10,
    sealedAt: '2026-01-15T10:00:00.000Z',
    gatewayId: 'gw-org1-001',
    gatewaySignatureHex: SIG_HEX,
    txId: 'tx-abc-123',
    timestamp: '2023-11-14T22:13:20.500Z',
  });

  // Only the three allowed metadata fields (plus identifiers/timestamps) are stored.
  const keys = Object.keys(record).sort();
  assert.deepEqual(keys, [
    'docType',
    'gatewayId',
    'gatewaySignatureHex',
    'nRecords',
    'rootHex',
    'sealedAt',
    'seq',
    'timestamp',
    'txId',
  ]);

  // Stored under anchor:<seq> as JSON.
  assert.deepEqual(Array.from(state.keys()), ['anchor:1']);
  assert.equal(state.get('anchor:1'), result);

  // Event emitted with the same JSON payload.
  assert.equal(events.length, 1);
  assert.equal(events[0].name, 'AnchorCommitted');
  assert.deepEqual(JSON.parse(events[0].payload), record);
});

test('getAnchor returns the stored JSON and anchorExists returns true/false strings', async () => {
  const contract = new AnchorContract();
  const { ctx } = createMockContext();
  await callAnchorBatch(contract, ctx, { seq: '42' });

  const raw = await contract.getAnchor(ctx, '42');
  const parsed = JSON.parse(raw);
  assert.equal(parsed.seq, '42');
  assert.equal(parsed.rootHex, VALID_ROOT);

  assert.equal(await contract.anchorExists(ctx, '42'), 'true');
  assert.equal(await contract.anchorExists(ctx, '43'), 'false');
});

test('getAnchor throws for a missing anchor', async () => {
  const contract = new AnchorContract();
  const { ctx } = createMockContext();
  await assert.rejects(() => contract.getAnchor(ctx, '999'), /Anchor not found for seq 999/);
});

test('duplicate anchor for same seq is rejected and does not overwrite state', async () => {
  const contract = new AnchorContract();
  const { ctx, state, events } = createMockContext();
  const first = await callAnchorBatch(contract, ctx, { seq: '7', nRecords: 5 });
  const otherRoot = 'b'.repeat(64);

  await assert.rejects(
    () => callAnchorBatch(contract, ctx, { seq: '7', rootHex: otherRoot, nRecords: 99 }),
    /already exists for seq 7/i
  );

  assert.equal(state.get('anchor:7'), first);
  assert.equal(JSON.parse(state.get('anchor:7')).rootHex, VALID_ROOT);
  assert.equal(events.length, 1, 'rejected duplicate must not emit another event');
});

test('rejects invalid Merkle roots', async () => {
  const contract = new AnchorContract();
  const { ctx, state } = createMockContext();
  const invalid = [
    '',
    'abc',
    'a'.repeat(63),
    'a'.repeat(65),
    'g'.repeat(64),
    ` ${'a'.repeat(64)}`,
    `${'a'.repeat(64)} `,
    '0x' + 'a'.repeat(64),
    undefined,
    null,
    12345,
  ];
  for (const rootHex of invalid) {
    await assert.rejects(
      () => callAnchorBatch(contract, ctx, { rootHex }),
      /rootHex must be exactly 64 hexadecimal/i,
      `expected root ${JSON.stringify(rootHex)} to be rejected`
    );
  }
  assert.equal(state.size, 0);
});

test('rejects invalid sequence numbers', async () => {
  const contract = new AnchorContract();
  const { ctx } = createMockContext();
  const invalid = ['0', '-1', 'abc', '01', '007', '1.5', '1e3', '', ' 1', '1 ', 0, -3, 1.5, NaN];
  for (const seq of invalid) {
    await assert.rejects(
      () => callAnchorBatch(contract, ctx, { seq }),
      /seq must be a positive integer/i,
      `expected seq ${JSON.stringify(seq)} to be rejected`
    );
  }
});

test('rejects invalid nRecords values', async () => {
  const contract = new AnchorContract();
  const { ctx } = createMockContext();
  const invalid = [0, -1, 1.5, NaN, '', '0', '-5', '1.5', 'abc', ' 5', null, undefined, '99999999999999999999'];
  for (const nRecords of invalid) {
    await assert.rejects(
      () => callAnchorBatch(contract, ctx, { nRecords }),
      /nRecords must be an integer >= 1|nRecords is too large/i,
      `expected nRecords ${JSON.stringify(nRecords)} to be rejected`
    );
  }
});

test('rejects missing or malformed metadata', async () => {
  const contract = new AnchorContract();
  const { ctx } = createMockContext();

  for (const sealedAt of ['', '   ', 'x'.repeat(65), undefined, 12345]) {
    await assert.rejects(
      () => callAnchorBatch(contract, ctx, { sealedAt }),
      /sealedAt must be/i
    );
  }
  for (const gatewayId of ['', '   ', 'g'.repeat(129), undefined, 42]) {
    await assert.rejects(
      () => callAnchorBatch(contract, ctx, { gatewayId }),
      /gatewayId must be/i
    );
  }
  for (const gatewaySignatureHex of ['abc', 'zz', 'a'.repeat(4098), 123, {}]) {
    await assert.rejects(
      () => callAnchorBatch(contract, ctx, { gatewaySignatureHex }),
      /gatewaySignatureHex must be/i
    );
  }
});

test('accepts and normalizes numeric inputs and optional signature', async () => {
  const contract = new AnchorContract();
  const { ctx } = createMockContext();
  const raw = await callAnchorBatch(contract, ctx, {
    seq: 12,
    rootHex: VALID_ROOT_UPPER,
    nRecords: '25',
    gatewaySignatureHex: '',
  });
  const record = JSON.parse(raw);
  assert.equal(record.seq, '12');
  assert.equal(record.rootHex, VALID_ROOT);
  assert.equal(record.nRecords, 25);
  assert.equal(record.gatewaySignatureHex, '');

  // Completely omitted signature is also accepted.
  const raw2 = await contract.anchorBatch(
    ctx,
    '13',
    VALID_ROOT,
    '1',
    '1700000000',
    'gw-2'
  );
  assert.equal(JSON.parse(raw2).gatewaySignatureHex, '');
});

test('handles Long-like protobuf timestamps (seconds.toString())', async () => {
  const contract = new AnchorContract();
  const longLike = {
    seconds: { toString: () => '1700000000', low: 1700000000, high: 0 },
    nanos: 0,
  };
  const { ctx } = createMockContext({ timestamp: longLike });
  const record = JSON.parse(await callAnchorBatch(contract, ctx, { seq: '2' }));
  assert.equal(record.timestamp, '2023-11-14T22:13:20.000Z');
});

test('getAllAnchors returns all anchors ordered by key and closes iterators', async () => {
  const contract = new AnchorContract();
  const { ctx, iterators } = createMockContext();

  assert.equal(await contract.getAllAnchors(ctx), '[]');

  await callAnchorBatch(contract, ctx, { seq: '10', rootHex: '1'.repeat(64) });
  await callAnchorBatch(contract, ctx, { seq: '2', rootHex: '2'.repeat(64) });
  await callAnchorBatch(contract, ctx, { seq: '1', rootHex: '3'.repeat(64) });

  const all = JSON.parse(await contract.getAllAnchors(ctx));
  assert.equal(all.length, 3);
  // Lexicographic key order: anchor:1, anchor:10, anchor:2 (Fabric range order).
  assert.deepEqual(all.map((a) => a.seq), ['1', '10', '2']);
  assert.ok(iterators.every((it) => it.closed), 'all iterators must be closed');
});

test('getAnchorHistory returns commit history entries', async () => {
  const contract = new AnchorContract();
  const { ctx } = createMockContext({ txId: 'tx-hist-1' });
  await callAnchorBatch(contract, ctx, { seq: '5' });

  const history = JSON.parse(await contract.getAnchorHistory(ctx, '5'));
  assert.equal(history.length, 1);
  assert.equal(history[0].txId, 'tx-hist-1');
  assert.equal(history[0].isDelete, false);
  assert.equal(history[0].timestamp, '2023-11-14T22:13:20.500Z');
  assert.equal(history[0].value.seq, '5');
  assert.equal(history[0].value.rootHex, VALID_ROOT);

  assert.deepEqual(JSON.parse(await contract.getAnchorHistory(ctx, '404')), []);
});

test('separate sequences are stored independently', async () => {
  const contract = new AnchorContract();
  const { ctx } = createMockContext();
  const rootA = 'a'.repeat(64);
  const rootB = 'b'.repeat(64);
  await callAnchorBatch(contract, ctx, { seq: '100', rootHex: rootA });
  await callAnchorBatch(contract, ctx, { seq: '101', rootHex: rootB });

  assert.equal(JSON.parse(await contract.getAnchor(ctx, '100')).rootHex, rootA);
  assert.equal(JSON.parse(await contract.getAnchor(ctx, '101')).rootHex, rootB);
});
