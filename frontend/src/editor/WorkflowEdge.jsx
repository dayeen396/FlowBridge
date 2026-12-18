import { memo } from "react";
import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  useReactFlow,
} from "@xyflow/react";
import { X } from "lucide-react";

function WorkflowEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  sourceHandleId,
  selected,
  markerEnd,
  data,
}) {
  const { deleteElements } = useReactFlow();
  const [edgePath, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
    curvature: 0.35,
  });

  const branchLabel =
    sourceHandleId === "true" || sourceHandleId === "false" ? sourceHandleId : null;
  const runState = data?.runState;

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        className={[
          "fb-edge-path",
          selected ? "is-selected" : "",
          branchLabel ? `branch-${branchLabel}` : "",
          runState ? `run-${runState}` : "",
        ]
          .filter(Boolean)
          .join(" ")}
      />
      {(branchLabel || selected) && (
        <EdgeLabelRenderer>
          <div
            className="fb-edge-midpoint nodrag nopan"
            style={{
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
            }}
          >
            {branchLabel && (
              <span className={`fb-edge-pill fb-edge-pill--${branchLabel}`}>
                {branchLabel}
              </span>
            )}
            {selected && (
              <button
                type="button"
                className="fb-edge-delete"
                aria-label="Delete connection"
                title="Delete connection"
                onClick={(event) => {
                  event.stopPropagation();
                  deleteElements({ edges: [{ id }] });
                }}
              >
                <X size={12} />
              </button>
            )}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

export default memo(WorkflowEdge);

export function WorkflowConnectionLine({
  fromX,
  fromY,
  toX,
  toY,
  fromPosition,
  toPosition,
  connectionStatus,
}) {
  const [edgePath, midX, midY] = getBezierPath({
    sourceX: fromX,
    sourceY: fromY,
    sourcePosition: fromPosition,
    targetX: toX,
    targetY: toY,
    targetPosition: toPosition,
    curvature: 0.35,
  });

  const isInvalid = connectionStatus === "invalid";

  return (
    <g className={`fb-connection-line ${isInvalid ? "is-invalid" : ""}`}>
      <path d={edgePath} fill="none" className="fb-connection-path" />
      <circle cx={toX} cy={toY} r={4.5} className="fb-connection-dot" />
      {isInvalid && (
        <g transform={`translate(${midX}, ${midY - 14})`}>
          <rect x="-56" y="-12" width="112" height="22" rx="11" className="fb-invalid-pill-bg" />
          <text textAnchor="middle" y="3" className="fb-invalid-pill-text">
            Invalid connection
          </text>
        </g>
      )}
    </g>
  );
}
