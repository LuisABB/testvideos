import type { Segment } from "../types";
import { segmentLabel } from "../lib/format";

export default function Timeline({
  duration,
  segments,
  onSeek,
}: {
  duration: number;
  segments: Segment[];
  onSeek: (seconds: number) => void;
}) {
  if (!duration || segments.length === 0) return null;
  return (
    <div>
      <div
        className="timeline"
        onClick={(event) => {
          const rect = event.currentTarget.getBoundingClientRect();
          const ratio = (event.clientX - rect.left) / rect.width;
          onSeek(Math.max(0, Math.min(duration, ratio * duration)));
        }}
      >
        {segments.map((segment) => (
          <i
            key={`${segment.label}-${segment.start_s}`}
            className={segment.label}
            style={{
              left: `${(segment.start_s / duration) * 100}%`,
              width: `${Math.max(0.4, ((segment.end_s - segment.start_s) / duration) * 100)}%`,
            }}
            title={segmentLabel(segment.label)}
          />
        ))}
      </div>
      <p className="muted">Verde: movimiento interno. Rojo: plano quieto. Gris: corte de escena, que no cuenta como movimiento.</p>
    </div>
  );
}
