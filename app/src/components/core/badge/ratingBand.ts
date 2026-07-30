export type RatingBand = "ready" | "needs_tweaking" | "needs_rework";

export const RATING_VARIANT_BY_BAND: Record<
  RatingBand,
  "success" | "warning" | "danger"
> = {
  ready: "success",
  needs_tweaking: "warning",
  needs_rework: "danger",
};

export const RATING_LABEL_BY_BAND: Record<RatingBand, string> = {
  ready: "Ready",
  needs_tweaking: "Needs Tweaking",
  needs_rework: "Needs Rework",
};

/**
 * `band` comes from the GraphQL API as a plain string (see
 * Experiment.rating / ExperimentRun.rating), not a generated literal union,
 * so callers defensively fall back to a neutral treatment for any
 * unrecognized value instead of throwing.
 */
export function isRatingBand(value: string): value is RatingBand {
  return value === "ready" || value === "needs_tweaking" || value === "needs_rework";
}
