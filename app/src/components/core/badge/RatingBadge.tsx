import { Badge } from "@phoenix/components/core/badge/Badge";

export type RatingBand = "ready" | "needs_tweaking" | "needs_rework";

const VARIANT_BY_BAND: Record<RatingBand, "success" | "warning" | "danger"> = {
  ready: "success",
  needs_tweaking: "warning",
  needs_rework: "danger",
};

const LABEL_BY_BAND: Record<RatingBand, string> = {
  ready: "Ready",
  needs_tweaking: "Needs Tweaking",
  needs_rework: "Needs Rework",
};

function isRatingBand(value: string): value is RatingBand {
  return value === "ready" || value === "needs_tweaking" || value === "needs_rework";
}

/**
 * `band` comes from the GraphQL API as a plain string (see
 * Experiment.rating / ExperimentRun.rating), not a generated literal union,
 * so this defensively falls back to the "default" badge variant for any
 * unrecognized value instead of throwing.
 */
export function RatingBadge({
  score,
  band,
  showLabel = false,
}: {
  score: number;
  band: string;
  showLabel?: boolean;
}) {
  const percent = Math.round(score * 100);
  const knownBand = isRatingBand(band) ? band : null;
  return (
    <Badge variant={knownBand ? VARIANT_BY_BAND[knownBand] : "default"}>
      {`${percent}%`}
      {showLabel && knownBand ? ` · ${LABEL_BY_BAND[knownBand]}` : null}
    </Badge>
  );
}
