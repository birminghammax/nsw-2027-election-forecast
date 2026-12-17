import "server-only";

import fs from "node:fs";
import path from "node:path";
import { PollsFile, Predictions } from "./schema";

const VERIFIED_DIR = path.resolve(process.cwd(), "..", "data", "verified");
const PREDICTIONS_PATH = path.join(VERIFIED_DIR, "predictions.json");
const POLLS_PATH = path.join(VERIFIED_DIR, "polls.json");

export type VerifiedDataState =
  | {
      status: "ready";
      predictions: Predictions;
      polls: PollsFile;
    }
  | {
      status: "awaiting_data";
      missing: string[];
    }
  | {
      status: "invalid";
      errors: string[];
    };

export function loadVerifiedData(): VerifiedDataState {
  const missing: string[] = [];
  if (!fs.existsSync(PREDICTIONS_PATH)) missing.push("data/verified/predictions.json");
  if (!fs.existsSync(POLLS_PATH)) missing.push("data/verified/polls.json");

  if (missing.length > 0) {
    return { status: "awaiting_data", missing };
  }

  const errors: string[] = [];
  let predictions: Predictions | null = null;
  let polls: PollsFile | null = null;

  try {
    const raw = JSON.parse(fs.readFileSync(PREDICTIONS_PATH, "utf-8"));
    const parsed = Predictions.safeParse(raw);
    if (parsed.success) {
      predictions = parsed.data;
    } else {
      errors.push(`predictions.json: ${parsed.error.issues.map((i) => `${i.path.join(".")}: ${i.message}`).join("; ")}`);
    }
  } catch (err) {
    errors.push(`predictions.json: ${err instanceof Error ? err.message : String(err)}`);
  }

  try {
    const raw = JSON.parse(fs.readFileSync(POLLS_PATH, "utf-8"));
    const parsed = PollsFile.safeParse(raw);
    if (parsed.success) {
      polls = parsed.data;
    } else {
      errors.push(`polls.json: ${parsed.error.issues.map((i) => `${i.path.join(".")}: ${i.message}`).join("; ")}`);
    }
  } catch (err) {
    errors.push(`polls.json: ${err instanceof Error ? err.message : String(err)}`);
  }

  if (errors.length > 0 || !predictions || !polls) {
    return { status: "invalid", errors };
  }

  return { status: "ready", predictions, polls };
}
