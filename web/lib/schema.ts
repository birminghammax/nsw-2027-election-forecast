/**
 * Runtime schemas for data/verified/*.json, mirroring pipeline/schemas.py.
 * The pipeline is the source of truth; these guard the build against reading
 * a file that does not match what the UI expects.
 */
import { z } from "zod";

export const PARTIES = ["ALP", "LIB", "NAT", "COALITION", "GRN", "ONP", "SFF", "IND", "OTH"] as const;
export const Party = z.enum(PARTIES);
export type Party = z.infer<typeof Party>;

export const BLOCS = ["ALP", "COALITION", "OTHERS"] as const;
export const Bloc = z.enum(BLOCS);
export type Bloc = z.infer<typeof Bloc>;

const isoDate = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);
const isoDateTime = z.string().min(20);
const pct = z.number().min(0).max(100);
const url = z.string().url();

export const SourceRecord = z.object({
  source_id: z.string(),
  description: z.string(),
  publisher: z.string(),
  url,
  acquisition: z.enum(["http", "operator_file"]),
  retrieved_at: isoDateTime,
  sha256: z.string().regex(/^[0-9a-f]{64}$/),
  raw_path: z.string(),
  http_status: z.number().int().nullable(),
  revision_id: z.number().int().nullable(),
});
export type SourceRecord = z.infer<typeof SourceRecord>;

export const Provenance = z.object({
  generated_at: isoDateTime,
  generator: z.string(),
  pipeline_version: z.string(),
  git_commit: z.string().nullable(),
  sources: z.array(SourceRecord).min(1),
  inputs: z.array(z.object({ path: z.string(), sha256: z.string() })),
});
export type Provenance = z.infer<typeof Provenance>;

export const Poll = z.object({
  poll_id: z.string(),
  pollster: z.string(),
  fieldwork_start: isoDate,
  fieldwork_end: isoDate,
  publication_date: isoDate.nullable().optional(),
  sample_size: z.number().int().positive(),
  primary: z.partialRecord(Party, pct),
  coalition_primary_derived: z.boolean(),
  tpp_alp: pct,
  tpp_coalition: pct,
  source_url: url,
  additional_source_urls: z.array(url),
  aggregator: z.object({ source_id: z.string(), table_index: z.number(), row_index: z.number() }),
  first_seen_at: isoDateTime,
});
export type Poll = z.infer<typeof Poll>;

export const PollsFile = z.object({
  schema_version: z.literal("1.0.0"),
  polls: z.array(Poll).min(1),
  provenance: Provenance,
});
export type PollsFile = z.infer<typeof PollsFile>;

export const SeatProjection = z.object({
  district: z.string(),
  region: z.string().nullable(),
  contest_2023: z.enum(["ALP_v_COALITION", "OTHER"]),
  winner_2023_party: Party,
  winner_2023_name: z.string(),
  margin_2023_pct: z.number(),
  current_holder_party: Party,
  current_holder_name: z.string(),
  holder_role: z.string().nullable().optional(),
  holder_change_source: url.nullable(),
  alp_tcp_2023: pct.nullable(),
  swing_basis: z.enum(["statewide", "regional", "primary_2cp", "none"]),
  applied_swing_to_alp: z.number().nullable(),
  alp_tcp_projected: pct.nullable(),
  projected_tcp_pair: z.string(),
  projected_runner_up: Party,
  projected_winner: Party,
  projected_winner_tcp_pct: pct,
  projected_margin_pct: z.number(),
  projected_primaries: z.partialRecord(Party, pct).optional(),
  method: z.enum(["swing_applied", "primary_preference_flow", "retained_non_classic"]),
  projected_change: z.boolean(),
});
export type SeatProjection = z.infer<typeof SeatProjection>;

const BlocRange = z.object({ low: z.number().int(), central: z.number().int(), high: z.number().int() });

export const Predictions = z.object({
  schema_version: z.literal("1.0.0"),
  election_date: isoDate,
  total_seats: z.literal(93),
  majority_threshold: z.literal(47),
  aggregate: z.object({
    as_of: isoDate,
    alp_pct: pct,
    coalition_pct: pct,
    standard_error: z.number().nonnegative(),
    n_polls: z.number().int().positive(),
    effective_sample_size: z.number().positive(),
  }),
  primary_aggregate: z.object({
    as_of: isoDate,
    alp_pct: pct,
    coalition_pct: pct,
    grn_pct: pct,
    onp_pct: pct,
    oth_pct: pct,
    n_polls: z.number().int().positive(),
  }),
  swing: z.object({
    baseline_alp_tpp: pct,
    baseline_method: z.enum(["derived_classic_seats", "published_figure"]),
    statewide_swing_to_alp: z.number(),
    regional_swing_to_alp: z.record(z.string(), z.number()),
    primary_swing: z.partialRecord(Party, z.number()).optional(),
  }),
  seat_totals: z.partialRecord(Party, z.number().int().nonnegative()),
  bloc_totals: z.record(Bloc, z.number().int().nonnegative()),
  bloc_ranges: z.record(Bloc, BlocRange),
  majority: z.object({
    threshold: z.literal(47),
    outcome: z.enum(["ALP majority", "Coalition majority", "Hung parliament"]),
    largest_bloc: Bloc,
    largest_bloc_seats: z.number().int(),
  }),
  seats: z.array(SeatProjection).length(93),
  trend: z.array(z.object({ date: isoDate, alp_pct: pct, coalition_pct: pct, n_polls: z.number().int() })).min(1),
  poll_weights: z
    .array(
      z.object({
        poll_id: z.string(),
        pollster: z.string(),
        fieldwork_end: isoDate,
        weight: z.number().min(0).max(1),
        source_url: url,
      }),
    )
    .min(1),
  parameters: z.object({
    half_life_days: z.number(),
    lookback_days: z.number(),
    sample_size_reference: z.number(),
    sample_size_cap: z.number(),
    pollster_repeat_weighting: z.string(),
    swing_method: z.enum(["uniform", "regional", "primary_preference_flow"]),
    tie_rule: z.string(),
    preference_flows: z.record(z.string(), z.record(z.string(), z.number())).optional(),
  }),
  limitations: z.array(z.string()).min(1),
  provenance: Provenance,
});
export type Predictions = z.infer<typeof Predictions>;
