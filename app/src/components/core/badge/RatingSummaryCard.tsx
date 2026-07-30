import { css } from "@emotion/react";

import { Text } from "@phoenix/components/core/content";
import { Flex } from "@phoenix/components/core/layout";
import { useTheme } from "@phoenix/contexts/ThemeContext";

import {
  isRatingBand,
  RATING_LABEL_BY_BAND,
  RATING_VARIANT_BY_BAND,
} from "./ratingBand";

const cardCSS = css`
  --rating-summary-base-color: var(--global-color-warning);
  --rating-summary-bg-color: lch(from var(--rating-summary-base-color) 96 calc(c * 0.35) h);
  --rating-summary-border-color: lch(
    from var(--rating-summary-base-color) 70 calc(c * 0.65) h
  );
  --rating-summary-text-color: lch(from var(--rating-summary-base-color) 40 c h);

  display: flex;
  align-items: baseline;
  gap: var(--global-dimension-size-200);
  padding: var(--global-dimension-size-150) var(--global-dimension-size-250);
  border-radius: var(--global-rounding-medium);
  border: 1px solid var(--rating-summary-border-color);
  background-color: var(--rating-summary-bg-color);
  flex-wrap: wrap;

  &[data-variant="success"] {
    --rating-summary-base-color: var(--global-color-success);
  }
  &[data-variant="warning"] {
    --rating-summary-base-color: var(--global-color-warning);
  }
  &[data-variant="danger"] {
    --rating-summary-base-color: var(--global-color-danger);
  }
  &[data-variant="default"] {
    --rating-summary-base-color: var(--global-color-gray-600);
  }

  &[data-theme="light"] {
    --rating-summary-bg-color: lch(from var(--rating-summary-base-color) 96 calc(c * 0.35) h);
    --rating-summary-border-color: lch(
      from var(--rating-summary-base-color) 70 calc(c * 0.65) h
    );
    --rating-summary-text-color: lch(from var(--rating-summary-base-color) 40 c h);
  }
  &[data-theme="dark"] {
    --rating-summary-bg-color: lch(from var(--rating-summary-base-color) 18 calc(c * 0.25) h);
    --rating-summary-border-color: lch(
      from var(--rating-summary-base-color) 40 calc(c * 0.55) h
    );
    --rating-summary-text-color: lch(from var(--rating-summary-base-color) 88 calc(c * 0.85) h);
  }

  .rating-summary-card__score {
    font-size: 32px;
    font-weight: 700;
    font-family: ui-monospace, monospace;
    line-height: 1;
    color: var(--rating-summary-text-color);
  }

  .rating-summary-card__band {
    font-size: 15px;
    font-weight: 650;
    color: var(--rating-summary-text-color);
  }
`;

export function RatingSummaryCard({
  score,
  band,
  nExamplesRated,
  nExamplesTotal,
  label = "Rating",
}: {
  score: number;
  /** Plain string from the GraphQL API -- see ratingBand.ts. */
  band: string;
  nExamplesRated: number;
  nExamplesTotal: number;
  label?: string;
}) {
  const { theme } = useTheme();
  const knownBand = isRatingBand(band) ? band : null;
  const variant = knownBand ? RATING_VARIANT_BY_BAND[knownBand] : "default";
  const percent = Math.round(score * 100);

  return (
    <div css={cardCSS} data-variant={variant} data-theme={theme}>
      <span className="rating-summary-card__score">{`${percent}%`}</span>
      <Flex direction="column" gap="size-25">
        <span className="rating-summary-card__band">
          {knownBand ? RATING_LABEL_BY_BAND[knownBand] : band}
        </span>
        <Text size="XS" color="text-700">
          {`${label} · ${nExamplesRated} of ${nExamplesTotal} example(s) rated`}
        </Text>
      </Flex>
    </div>
  );
}
