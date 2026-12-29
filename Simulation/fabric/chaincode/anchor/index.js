'use strict';

/*
 * TrustChain-IoT -- Hyperledger Fabric anchor chaincode.
 *
 * On-chain / off-chain split (see TrustChain_IoT_Improvement_Plan.md, sec. 5):
 *   ON-CHAIN  : batch sequence number, 32-byte SHA-256 Merkle root (hex),
 *               number of records in the batch, seal timestamp, gateway id,
 *               optional gateway signature, txId and commit timestamp.
 *   OFF-CHAIN : raw IoT payloads, Merkle proofs, per-record metadata.
 *
 * World state key: "anchor:<seq>"  ->  JSON document (see anchorBatch()).
 *
 * The chaincode intentionally does NOT verify the gateway signature. It is
 * stored as anchoring metadata so an auditor can verify it off-chain against
 * the gateway's public key. This keeps the prototype small and avoids baking a
 * particular signature scheme into the ledger.
 */

let Contract;
try {
  ({ Contract } = require('fabric-contract-api'));
} catch (err) {
  // Offline fallback so `npm test` can run without installing Fabric runtime
  // dependencies (no network / no Docker needed). Inside a real Fabric peer
  // fabric-contract-api is installed from package.json and this branch is
  // never taken. Only swallow MODULE_NOT_FOUND for fabric-contract-api itself.
  if (err && err.code === 'MODULE_NOT_FOUND' && /fabric-contract-api/.test(String(err.message))) {
    Contract = class Contract {
      constructor(name) {
        this.name = name;
      }
    };
  } else {
    throw err;
  }
}

const KEY_PREFIX = 'anchor:';
const RANGE_END = 'anchor;'; // ':' is 0x3a, ';' is 0x3b -> covers every "anchor:*" key
const EVENT_ANCHOR_COMMITTED = 'AnchorCommitted';
const MAX_INT_STRING = String(Number.MAX_SAFE_INTEGER);

/** Validate a batch sequence number and return its canonical decimal string. */
function normalizeSeq(seq) {
  if (typeof seq === 'number') {
    if (!Number.isSafeInteger(seq) || seq < 1) {
      throw new Error('seq must be a positive integer');
    }
    return String(seq);
  }
  if (typeof seq !== 'string' || !/^[1-9][0-9]*$/.test(seq)) {
    throw new Error(
      `seq must be a positive integer string without leading zeros (got ${JSON.stringify(seq)})`
    );
  }
  return seq;
}

/**
 * Validate a Merkle root: exactly 64 hex characters (32 bytes, SHA-256).
 * Accepts upper or lower case and normalizes to lower case.
 */
function normalizeRootHex(rootHex) {
  if (typeof rootHex !== 'string' || !/^[0-9a-fA-F]{64}$/.test(rootHex)) {
    throw new Error(
      'rootHex must be exactly 64 hexadecimal characters (a 32-byte SHA-256 Merkle root)'
    );
  }
  return rootHex.toLowerCase();
}

/** Validate the number of records covered by the anchor (integer >= 1). */
function normalizeNRecords(nRecords) {
  let value;
  if (typeof nRecords === 'number') {
    value = nRecords;
  } else if (typeof nRecords === 'string' && /^[0-9]+$/.test(nRecords)) {
    // Guard against integers that silently lose precision in Number().
    const stripped = nRecords.replace(/^0+(?=\d)/, '');
    if (stripped.length > MAX_INT_STRING.length) {
      throw new Error('nRecords is too large');
    }
    value = Number(stripped);
  } else {
    throw new Error(`nRecords must be an integer >= 1 (got ${JSON.stringify(nRecords)})`);
  }
  if (!Number.isSafeInteger(value) || value < 1) {
    throw new Error(`nRecords must be an integer >= 1 (got ${JSON.stringify(nRecords)})`);
  }
  return value;
}

/** Validate the seal timestamp string (ISO-8601 or epoch seconds; kept as-is). */
function normalizeSealedAt(sealedAt) {
  if (typeof sealedAt !== 'string') {
    throw new Error('sealedAt must be a non-empty string (ISO-8601 timestamp or epoch)');
  }
  const trimmed = sealedAt.trim();
  // Reject empty values and control characters; allow ISO strings, epoch
  // numbers as strings, and similar compact date representations.
  if (trimmed.length < 1 || trimmed.length > 64 || /[\u0000-\u001f\u007f]/.test(trimmed)) {
    throw new Error('sealedAt must be a non-empty string of at most 64 printable characters');
  }
  return trimmed;
}

/** Validate the gateway identifier. */
function normalizeGatewayId(gatewayId) {
  if (typeof gatewayId !== 'string') {
    throw new Error('gatewayId must be a non-empty string');
  }
  const trimmed = gatewayId.trim();
  if (trimmed.length < 1 || trimmed.length > 128 || /[\u0000-\u001f\u007f]/.test(trimmed)) {
    throw new Error('gatewayId must be a non-empty string of at most 128 printable characters');
  }
  return trimmed;
}

/** Validate the optional gateway signature (hex string) and normalize it. */
function normalizeSignatureHex(signatureHex) {
  if (signatureHex === undefined || signatureHex === null || signatureHex === '') {
    return '';
  }
  if (typeof signatureHex !== 'string') {
    throw new Error('gatewaySignatureHex must be a hexadecimal string when provided');
  }
  if (
    signatureHex.length < 2 ||
    signatureHex.length > 4096 ||
    signatureHex.length % 2 !== 0 ||
    !/^[0-9a-fA-F]+$/.test(signatureHex)
  ) {
    throw new Error(
      'gatewaySignatureHex must be an even-length hexadecimal string (or omitted/empty)'
    );
  }
  return signatureHex.toLowerCase();
}

/** Convert a protobuf google.protobuf.Timestamp (Long seconds + nanos) to ISO-8601. */
function timestampToIso(ts) {
  if (!ts) {
    throw new Error('transaction timestamp is unavailable from the stub');
  }
  const seconds = toNumber(ts.seconds, 'timestamp.seconds');
  const nanos = ts.nanos === undefined || ts.nanos === null ? 0 : toNumber(ts.nanos, 'timestamp.nanos');
  return new Date(seconds * 1000 + Math.floor(nanos / 1e6)).toISOString();
}

function toNumber(value, label) {
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw new Error(`${label} is not a finite number`);
    return value;
  }
  if (value && typeof value.toString === 'function') {
    const parsed = Number(value.toString());
    if (!Number.isFinite(parsed)) throw new Error(`${label} is not numeric`);
    return parsed;
  }
  throw new Error(`${label} is not numeric`);
}

function anchorKey(seq) {
  return `${KEY_PREFIX}${seq}`;
}

/** Read all entries from a Fabric query/history iterator and always close it. */
async function readIterator(iterator, mapper) {
  const items = [];
  try {
    for (;;) {
      const res = await iterator.next();
      if (res && res.value) {
        const mapped = mapper(res.value);
        if (mapped !== undefined) items.push(mapped);
      }
      if (!res || res.done) break;
    }
  } finally {
    if (iterator && typeof iterator.close === 'function') {
      await iterator.close();
    }
  }
  return items;
}

function decodeStateValue(raw) {
  if (raw === undefined || raw === null) return '';
  if (typeof raw === 'string') return raw;
  if (Buffer.isBuffer(raw)) return raw.toString('utf8');
  if (raw instanceof Uint8Array) return Buffer.from(raw).toString('utf8');
  return String(raw);
}

class AnchorContract extends Contract {
  constructor() {
    super('AnchorContract');
  }

  /**
   * Anchor a batch Merkle root on the ledger.
   *
   * @param {Context} ctx transaction context
   * @param {string} seq positive integer batch sequence (world-state key anchor:<seq>)
   * @param {string} rootHex 64 hex chars = 32-byte SHA-256 Merkle root
   * @param {string|number} nRecords number of records in the batch (integer >= 1)
   * @param {string} sealedAt seal timestamp (ISO-8601 string or epoch)
   * @param {string} gatewayId identifier of the gateway that sealed the batch
   * @param {string} [gatewaySignatureHex] optional hex signature over the anchor
   * @returns {Promise<string>} JSON of the stored anchor record
   */
  async anchorBatch(ctx, seq, rootHex, nRecords, sealedAt, gatewayId, gatewaySignatureHex) {
    const normSeq = normalizeSeq(seq);
    const normRoot = normalizeRootHex(rootHex);
    const normN = normalizeNRecords(nRecords);
    const normSealedAt = normalizeSealedAt(sealedAt);
    const normGatewayId = normalizeGatewayId(gatewayId);
    const normSignature = normalizeSignatureHex(gatewaySignatureHex);

    const key = anchorKey(normSeq);
    const existing = decodeStateValue(await ctx.stub.getState(key));
    if (existing.length > 0) {
      // Anchors are append-only / immutable: never silently overwrite.
      throw new Error(`Anchor already exists for seq ${normSeq}; refusing to overwrite`);
    }

    const txId = ctx.stub.getTxID();
    if (!txId) {
      throw new Error('transaction ID is unavailable from the stub');
    }
    const timestamp = timestampToIso(ctx.stub.getTxTimestamp());

    const record = {
      docType: 'anchor',
      seq: normSeq,
      rootHex: normRoot,
      nRecords: normN,
      sealedAt: normSealedAt,
      gatewayId: normGatewayId,
      gatewaySignatureHex: normSignature,
      txId,
      timestamp,
    };

    const serialized = JSON.stringify(record);
    await ctx.stub.putState(key, Buffer.from(serialized, 'utf8'));
    await ctx.stub.setEvent(EVENT_ANCHOR_COMMITTED, Buffer.from(serialized, 'utf8'));

    return serialized;
  }

  /**
   * Return the stored anchor JSON for a batch sequence.
   * Throws if the anchor does not exist.
   *
   * @param {Context} ctx transaction context
   * @param {string} seq positive integer batch sequence
   * @returns {Promise<string>} JSON anchor record
   */
  async getAnchor(ctx, seq) {
    const normSeq = normalizeSeq(seq);
    const value = decodeStateValue(await ctx.stub.getState(anchorKey(normSeq)));
    if (value.length === 0) {
      throw new Error(`Anchor not found for seq ${normSeq}`);
    }
    return value;
  }

  /**
   * Return "true" if an anchor exists for seq, otherwise "false".
   *
   * @param {Context} ctx transaction context
   * @param {string} seq positive integer batch sequence
   * @returns {Promise<string>} "true" or "false"
   */
  async anchorExists(ctx, seq) {
    const normSeq = normalizeSeq(seq);
    const value = decodeStateValue(await ctx.stub.getState(anchorKey(normSeq)));
    return value.length > 0 ? 'true' : 'false';
  }

  /**
   * Return all anchors as a JSON array, ordered by world-state key.
   * Uses a range query over the "anchor:" prefix.
   *
   * @param {Context} ctx transaction context
   * @returns {Promise<string>} JSON array of anchor records
   */
  async getAllAnchors(ctx) {
    const iterator = await ctx.stub.getStateByRange(KEY_PREFIX, RANGE_END);
    const anchors = await readIterator(iterator, (entry) => {
      const text = decodeStateValue(entry.value);
      if (!text) return undefined;
      try {
        return JSON.parse(text);
      } catch (err) {
        // Should never happen for data written by this contract.
        return { parseError: String(err && err.message ? err.message : err), raw: text };
      }
    });
    return JSON.stringify(anchors);
  }

  /**
   * Return the history of a given anchor key as a JSON array of
   * { txId, timestamp, isDelete, value } entries.
   *
   * @param {Context} ctx transaction context
   * @param {string} seq positive integer batch sequence
   * @returns {Promise<string>} JSON array of history entries
   */
  async getAnchorHistory(ctx, seq) {
    const normSeq = normalizeSeq(seq);
    const iterator = await ctx.stub.getHistoryForKey(anchorKey(normSeq));
    const history = await readIterator(iterator, (mod) => {
      const text = decodeStateValue(mod.value);
      let parsed = null;
      if (!mod.isDelete && text) {
        try {
          parsed = JSON.parse(text);
        } catch (err) {
          parsed = text;
        }
      }
      return {
        txId: mod.txId,
        timestamp: timestampToIso(mod.timestamp),
        isDelete: Boolean(mod.isDelete),
        value: parsed,
      };
    });
    return JSON.stringify(history);
  }
}

module.exports = { AnchorContract, contracts: [AnchorContract] };
