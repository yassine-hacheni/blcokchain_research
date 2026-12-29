import { useEffect, useMemo, useState, type MutableRefObject } from 'react';
import ReactFlow, {
  Background,
  Controls,
  useEdgesState,
  useNodesState,
  type Edge,
  type Node,
} from 'reactflow';
import 'reactflow/dist/style.css';
import type { InspectorTarget, LiveBatch, LiveDevice, LiveEvent, LiveSnapshot } from '../types';
import { isTerminalStatus } from '../utils';
import {
  nodeTypes,
  type AttackNodeData,
  type AuditorNodeData,
  type BatchNodeData,
  type DeviceNodeData,
  type DevicesAggData,
  type LedgerNodeData,
  type PoolNodeData,
  type QueueNodeData,
  type VerifyNodeData,
} from './nodes';

interface Props {
  snapshot: LiveSnapshot;
  events: LiveEvent[];
  activityRef: MutableRefObject<Record<string, number>>;
  inspector: InspectorTarget | null;
  onInspect: (target: InspectorTarget) => void;
}

const PULSE_MS = 1700;
const MAX_BATCH_NODES = 8;
const MAX_DEVICE_NODES = 4;

const EDGE_IDLE = '#94a3b8';
const EDGE_FLOW = '#2563eb';
const EDGE_DANGER = '#dc2626';

function findLastEvent(
  events: LiveEvent[],
  type: string,
): LiveEvent | null {
  for (let i = events.length - 1; i >= 0; i -= 1) {
    if (events[i].type === type) return events[i];
  }
  return null;
}

export function ArchitectureDiagram({ snapshot, events, activityRef, inspector, onInspect }: Props) {
  const sessionActive = !isTerminalStatus(snapshot.status);
  const [, setTick] = useState(0);

  // Local ticker so activity pulses fade out even when no new snapshot arrives.
  useEffect(() => {
    if (!sessionActive) return undefined;
    const timer = window.setInterval(() => setTick((t) => (t + 1) % 100000), 400);
    return () => window.clearInterval(timer);
  }, [sessionActive]);

  const computed = useMemo(() => {
    const nowMs = Date.now();
    const isActive = (key: string) => nowMs - (activityRef.current[key] ?? 0) < PULSE_MS;
    const now = snapshot.time;
    const gw = snapshot.gateway;
    const stats = snapshot.stats;

    // ---------------------------------------------------------- devices ---
    const devices = snapshot.devices || [];
    const revokedDevices = devices.filter((d) => d.status === 'Revoked');
    const compromisedDevices = devices.filter(
      (d) => d.status !== 'Revoked' && d.compromised_at !== null && d.compromised_at !== undefined && d.compromised_at <= now,
    );
    const total = devices.length;
    const numRevoked = revokedDevices.length;
    const numActive = Math.max(0, total - numRevoked);

    const selectedIds: string[] = [];
    const selectedDevice = inspector?.kind === 'device' ? inspector.device?.device_id : undefined;
    if (selectedDevice) selectedIds.push(selectedDevice);
    const candidates: LiveDevice[] = [
      ...[...revokedDevices].sort((a, b) => (a.revoked_at ?? 0) - (b.revoked_at ?? 0)),
      ...[...compromisedDevices].sort((a, b) => (a.compromised_at ?? 0) - (b.compromised_at ?? 0)),
    ];
    for (const d of candidates) {
      if (selectedIds.length >= MAX_DEVICE_NODES) break;
      if (!selectedIds.includes(d.device_id)) selectedIds.push(d.device_id);
    }
    const deviceById = new Map(devices.map((d) => [d.device_id, d]));

    // ---------------------------------------------------------- batches ---
    const allBatches: LiveBatch[] = snapshot.batches || [];
    const batchCounts = { pending: 0, anchored: 0, detected: 0, tampered: 0, failed: 0 };
    for (const b of allBatches) {
      if (b.status === 'Pending') batchCounts.pending += 1;
      else if (b.status === 'Anchored') batchCounts.anchored += 1;
      else if (b.status === 'Detected') batchCounts.detected += 1;
      else if (b.status === 'Tampered') batchCounts.tampered += 1;
      else if (b.status === 'Failed') batchCounts.failed += 1;
    }
    const shownBatches = [...allBatches]
      .sort((a, b) => a.seq - b.seq)
      .slice(-MAX_BATCH_NODES);

    let lastCommitLatency: number | null = null;
    for (let i = allBatches.length - 1; i >= 0; i -= 1) {
      const b = allBatches[i];
      if (b.committed_at !== null && b.committed_at !== undefined && b.sealed_at !== undefined) {
        lastCommitLatency = Math.max(0, b.committed_at - b.sealed_at);
        break;
      }
    }

    // ----------------------------------------------------------- events ---
    const lastAuditEv = findLastEvent(events, 'audit_completed');
    const lastTamperEv = findLastEvent(events, 'tamper_injected');
    let auditCount = 0;
    for (let i = events.length - 1; i >= 0; i -= 1) {
      if (events[i].type === 'audit_completed') auditCount += 1;
    }

    const ledgerProfile =
      snapshot.scenario === 's3' ? 'slow (simulated, from default config)' : 'simulated (Fabric-like)';

    const nodes: Node[] = [];
    const edges: Edge[] = [];

    // Column X positions and deterministic grid layout.
    const X = { devices: 0, queue: 280, verify: 550, pool: 820, ledger: 1110 };
    const TOP_Y = 40;
    const LOWER_Y = 400;
    const BATCH_TOP = 240;
    const BATCH_ROW = 86;
    const BATCH_COL = 262;

    nodes.push({
      id: 'devices',
      type: 'devices',
      position: { x: X.devices, y: TOP_Y },
      draggable: false,
      data: {
        total,
        active: numActive,
        compromised: compromisedDevices.length,
        revoked: numRevoked,
        pulse: isActive('enqueue') || isActive('compromise') || isActive('revoke'),
        onInspect: (deviceId: string) => {
          const dev = deviceById.get(deviceId);
          if (dev) onInspect({ kind: 'device', device: dev });
        },
        topDeviceIds: selectedIds,
      } satisfies DevicesAggData,
    });

    selectedIds.forEach((id, i) => {
      const dev = deviceById.get(id);
      if (!dev) return;
      nodes.push({
        id: `device:${id}`,
        type: 'device',
        position: { x: X.devices, y: 205 + i * 102 },
        draggable: false,
        data: {
          device: dev,
          now,
          pulse: isActive('compromise') || isActive('revoke'),
        } satisfies DeviceNodeData,
      });
      edges.push({
        id: `e-device-${id}-queue`,
        source: `device:${id}`,
        sourceHandle: 'out',
        target: 'queue',
        targetHandle: 'in',
        style: { stroke: isActive('enqueue') ? EDGE_FLOW : EDGE_IDLE, strokeWidth: 1.5 },
        animated: isActive('enqueue'),
      });
    });

    nodes.push({
      id: 'queue',
      type: 'queue',
      position: { x: X.queue, y: TOP_Y },
      draggable: false,
      data: {
        queueLen: snapshot.queue_len ?? gw.queue_len ?? 0,
        capacity: gw.queue_capacity ?? null,
        serviceRate: gw.service_rate_rec_s ?? null,
        queueMax: gw.queue_max_len ?? 0,
        overflows: stats.queue_overflows ?? 0,
        dropped: stats.dropped ?? 0,
        queueingEnabled: !!gw.queueing_enabled,
        pulse: isActive('enqueue') || isActive('dequeue') || isActive('overflow'),
      } satisfies QueueNodeData,
    });

    nodes.push({
      id: 'verify',
      type: 'verify',
      position: { x: X.verify, y: TOP_Y },
      draggable: false,
      data: {
        batchSize: gw.batch_size ?? null,
        intervalS: gw.interval_s ?? null,
        accepted: stats.accepted ?? 0,
        rejected: stats.rejected ?? 0,
        violations: stats.violations ?? 0,
        retries: gw.queue_retries ?? 0,
        batchCount: allBatches.length,
        pulse: isActive('dequeue') || isActive('decision') || isActive('seal') || isActive('overflow'),
      } satisfies VerifyNodeData,
    });

    nodes.push({
      id: 'pool',
      type: 'pool',
      position: { x: X.pool, y: TOP_Y },
      draggable: false,
      data: {
        total: allBatches.length,
        ...batchCounts,
        pulse: isActive('seal') || isActive('commit'),
      } satisfies PoolNodeData,
    });

    nodes.push({
      id: 'ledger',
      type: 'ledger',
      position: { x: X.ledger, y: TOP_Y },
      draggable: false,
      data: {
        anchoredBatches: stats.anchored_batches ?? batchCounts.anchored + batchCounts.detected + batchCounts.tampered,
        anchoredRecords: stats.anchored_records ?? 0,
        totalBatches: allBatches.length,
        lastCommitLatency,
        ledgerProfile,
        pulse: isActive('commit') || isActive('audit'),
      } satisfies LedgerNodeData,
    });

    nodes.push({
      id: 'auditor',
      type: 'auditor',
      position: { x: X.ledger, y: LOWER_Y },
      draggable: false,
      data: {
        detections: stats.detections ?? 0,
        tamperedRecords: stats.tampered_records ?? 0,
        audits: auditCount,
        lastAudit: lastAuditEv ? (lastAuditEv.data as AuditorNodeData['lastAudit']) : null,
        pulse: isActive('audit') || isActive('detect'),
      } satisfies AuditorNodeData,
    });

    nodes.push({
      id: 'attack',
      type: 'attack',
      position: { x: X.queue, y: LOWER_Y },
      draggable: false,
      data: {
        compromised: compromisedDevices.length + numRevoked,
        revoked: numRevoked,
        tamperedRecords: stats.tampered_records ?? 0,
        detections: stats.detections ?? 0,
        lastTamper: lastTamperEv
          ? {
              field: lastTamperEv.data.field,
              scenario: lastTamperEv.data.scenario,
              device_id: lastTamperEv.data.device_id,
              time: lastTamperEv.time,
            }
          : null,
        pulse: isActive('tamper') || isActive('compromise') || isActive('overflow') || isActive('revoke'),
      } satisfies AttackNodeData,
    });

    shownBatches.forEach((b, i) => {
      const col = i % 2;
      const row = Math.floor(i / 2);
      const selected = inspector?.kind === 'batch' && inspector.batch?.seq === b.seq;
      const sealedRecently =
        sessionActive && b.sealed_at !== undefined && now - b.sealed_at <= Math.max(1.5, (gw.interval_s ?? 5) * 0.6);
      nodes.push({
        id: `batch:${b.seq}`,
        type: 'batch',
        position: { x: X.pool + col * BATCH_COL, y: BATCH_TOP + row * BATCH_ROW },
        draggable: false,
        data: { batch: b, selected, pulse: sealedRecently } satisfies BatchNodeData,
      });
      edges.push({
        id: `e-pool-batch-${b.seq}`,
        source: 'pool',
        sourceHandle: 'out',
        target: `batch:${b.seq}`,
        targetHandle: 'in',
        style: {
          stroke: b.status === 'Pending' ? '#60a5fa' : b.status === 'Failed' ? '#ef4444' : '#94a3b8',
          strokeWidth: 1.2,
        },
        animated: false,
      });
    });

    // Main flow edges
    edges.push(
      {
        id: 'e-devices-queue',
        source: 'devices',
        sourceHandle: 'out',
        target: 'queue',
        targetHandle: 'in',
        label: 'records',
        style: { stroke: isActive('enqueue') ? EDGE_FLOW : EDGE_IDLE, strokeWidth: isActive('enqueue') ? 2.5 : 1.5 },
        animated: isActive('enqueue'),
      },
      {
        id: 'e-queue-verify',
        source: 'queue',
        sourceHandle: 'out',
        target: 'verify',
        targetHandle: 'in',
        label: 'dequeue',
        style: { stroke: isActive('dequeue') ? EDGE_FLOW : EDGE_IDLE, strokeWidth: isActive('dequeue') ? 2.5 : 1.5 },
        animated: isActive('dequeue'),
      },
      {
        id: 'e-verify-pool',
        source: 'verify',
        sourceHandle: 'out',
        target: 'pool',
        targetHandle: 'in',
        label: 'seal batch',
        style: { stroke: isActive('seal') ? EDGE_FLOW : EDGE_IDLE, strokeWidth: isActive('seal') ? 2.5 : 1.5 },
        animated: isActive('seal'),
      },
      {
        id: 'e-pool-ledger',
        source: 'pool',
        sourceHandle: 'out',
        target: 'ledger',
        targetHandle: 'in',
        label: 'anchor tx',
        style: { stroke: isActive('commit') ? EDGE_FLOW : EDGE_IDLE, strokeWidth: isActive('commit') ? 2.5 : 1.5 },
        animated: isActive('commit'),
      },
      {
        id: 'e-ledger-auditor',
        source: 'ledger',
        sourceHandle: 'out',
        target: 'auditor',
        targetHandle: 'in',
        label: 'audit',
        style: { stroke: isActive('audit') ? '#0891b2' : EDGE_IDLE, strokeWidth: isActive('audit') ? 2.5 : 1.5 },
        animated: isActive('audit'),
      },
      {
        id: 'e-attack-verify',
        source: 'attack',
        sourceHandle: 'toVerify',
        target: 'verify',
        targetHandle: 'in',
        label: 'tamper / compromise',
        style: {
          stroke: EDGE_DANGER,
          strokeWidth: isActive('tamper') || isActive('compromise') ? 2.5 : 1.3,
          strokeDasharray: '6 4',
          opacity: isActive('tamper') || isActive('compromise') || stats.tampered_records > 0 ? 1 : 0.45,
        },
        animated: isActive('tamper') || isActive('compromise'),
        labelStyle: { fill: '#b91c1c', fontSize: 10, fontWeight: 600 },
        labelBgStyle: { fill: '#fef2f2', fillOpacity: 0.9 },
      },
      {
        id: 'e-attack-auditor',
        source: 'attack',
        sourceHandle: 'toVerify',
        target: 'auditor',
        targetHandle: 'in',
        label: 'detection',
        style: {
          stroke: EDGE_DANGER,
          strokeWidth: isActive('detect') ? 2.5 : 1.2,
          strokeDasharray: '2 4',
          opacity: isActive('detect') || (stats.detections ?? 0) > 0 ? 0.95 : 0.3,
        },
        animated: isActive('detect'),
        labelStyle: { fill: '#b91c1c', fontSize: 10, fontWeight: 600 },
        labelBgStyle: { fill: '#fef2f2', fillOpacity: 0.9 },
      },
    );

    return { nodes, edges };
  }, [snapshot, events, activityRef, inspector, onInspect, sessionActive]);

  const [nodes, setNodes, onNodesChange] = useNodesState(computed.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(computed.edges);

  useEffect(() => {
    setNodes(computed.nodes);
    setEdges(computed.edges);
  }, [computed, setNodes, setEdges]);

  const handleNodeClick = (_evt: unknown, node: Node) => {
    if (node.type === 'device') {
      const data = node.data as DeviceNodeData;
      onInspect({ kind: 'device', device: data.device });
    } else if (node.type === 'batch') {
      const data = node.data as BatchNodeData;
      onInspect({ kind: 'batch', batch: data.batch });
    }
  };

  return (
    <div className="diagram-wrap" data-testid="architecture-diagram">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={handleNodeClick}
        nodesDraggable={false}
        nodesConnectable={false}
        fitView
        fitViewOptions={{ padding: 0.12, maxZoom: 1.05 }}
        minZoom={0.3}
        maxZoom={1.8}
        defaultEdgeOptions={{ type: 'smoothstep' }}
        proOptions={{ hideAttribution: false }}
      >
        <Background gap={18} size={1} color="#d7e0ec" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
