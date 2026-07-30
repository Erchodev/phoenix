import { Badge } from "@phoenix/components/core/badge/Badge";

import {
  isRatingBand,
  RATING_LABEL_BY_BAND,
  RATING_VARIANT_BY_BAND,
} from "./ratingBand";

export type { RatingBand } from "./ratingBand";

export function RatingBadge({
  score,
  band,
  showLabel = false,
}: {
  score: number;
  /** Plain string from the GraphQL API -- see ratingBand.ts. */
  band: string;
  showLabel?: boolean;
}) {
  const percent = Math.round(score * 100);
  const knownBand = isRatingBand(band) ? band : null;
  return (
    <Badge variant={knownBand ? RATING_VARIANT_BY_BAND[knownBand] : "default"}>
      {`${percent}%`}
      {showLabel && knownBand ? ` · ${RATING_LABEL_BY_BAND[knownBand]}` : null}
    </Badge>
  );
}
